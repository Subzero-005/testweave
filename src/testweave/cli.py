"""Command line: ``testweave detect | test | generate``."""

from __future__ import annotations

import argparse
import contextlib
import os
import sys
from pathlib import Path
from typing import Optional

from . import __version__
from .config import Config, ConfigError, load_config
from .detect import discover
from .models import Project

EXIT_OK, EXIT_FAILED, EXIT_USAGE, EXIT_NO_TESTS = 0, 1, 2, 5


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="testweave",
        description="Run and generate tests across React, TypeScript, Node, Java and Python projects.",
    )
    parser.add_argument("--version", action="version", version=f"testweave {__version__}")
    parser.add_argument("--root", type=Path, help="repository root (default: current directory)")
    sub = parser.add_subparsers(dest="command", metavar="command")

    detect = sub.add_parser("detect", help="list the test projects testweave found")
    detect.add_argument("--json", action="store_true", help="print JSON")

    test = sub.add_parser(
        "test",
        help="run tests: everything, a file, a folder, or one function",
        description=(
            "Run tests. With no target, runs every project. A target can be a folder, "
            "a source file (runs the tests that cover it), a test file, or "
            "path::function (runs the tests that use that function)."
        ),
    )
    test.add_argument("targets", nargs="*", help="paths, or path::function")
    test.add_argument("-f", "--function", help="only tests that use this function or method")
    test.add_argument("-k", "--match", dest="pattern", help="only tests whose name matches")
    test.add_argument("--changed", action="store_true", help="only tests affected by this branch's changes")
    test.add_argument("--base", help="branch to compare with for --changed (default: origin/main or main)")
    test.add_argument(
        "-p", "--project", action="append", help="only this project (name or runner); repeatable"
    )
    test.add_argument(
        "--install", action="store_true", help="install missing dependencies first (npm ci, ...)"
    )
    test.add_argument("-j", "--jobs", type=int, help="projects to run in parallel (default 1)")
    test.add_argument("--timeout", type=float, help="seconds per project before it is stopped")
    test.add_argument("-v", "--verbose", action="store_true", help="stream runner output and list every test")
    test.add_argument(
        "--localize",
        action="store_true",
        help="Python: rank likely bug locations with pytest-suspect when tests fail",
    )
    test.add_argument("--json", metavar="FILE", help="write a JSON report ('-' for stdout)")
    test.add_argument("--junit", metavar="FILE", help="write one merged JUnit XML report")
    test.add_argument("--markdown", metavar="FILE", help="write a Markdown summary")
    test.add_argument(
        "--report",
        action="append",
        metavar="FORMAT=FILE",
        help="write a report from an installed reporter plugin",
    )

    gen = sub.add_parser(
        "generate",
        help="write new unit tests with an AI model; keeps only tests that compile and pass",
    )
    gen.add_argument("target", help="source file, or path::function")
    gen.add_argument("--provider", help="model provider (default: anthropic)")
    gen.add_argument("--model", help="model name for the provider")
    gen.add_argument("--attempts", type=int, default=3, help="fix-and-retry rounds (default 3)")
    gen.add_argument("--dry-run", action="store_true", help="print the tests instead of writing them")
    gen.add_argument("--force", action="store_true", help="overwrite an existing generated test file")
    gen.add_argument(
        "--keep-failing",
        action="store_true",
        help="keep tests that fail against the current code (possible bugs), marked as skipped",
    )
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return EXIT_USAGE
    _utf8_output()
    cwd = Path.cwd()
    root = (args.root or cwd).resolve()
    try:
        config = load_config(root)
    except ConfigError as exc:
        print(f"testweave: {exc}", file=sys.stderr)
        return EXIT_USAGE
    projects = _projects(root, config)
    if args.command == "detect":
        return _detect(projects, args.json)
    if not projects:
        print(f"testweave: no test projects found under {root}", file=sys.stderr)
        print(
            "  (looked for package.json, pom.xml, build.gradle, pyproject.toml/setup.py with tests)",
            file=sys.stderr,
        )
        return EXIT_USAGE
    if args.command == "test":
        return _test(args, projects, config, cwd)
    from .generate.cli import run_generate

    return run_generate(args, projects, config, cwd)


def _utf8_output() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure and (getattr(stream, "encoding", "") or "").lower() not in ("utf-8", "utf8"):
            with contextlib.suppress(ValueError, OSError):
                reconfigure(errors="replace")


def _projects(root: Path, config: Config) -> list[Project]:
    projects = discover(root, config)
    if projects:
        return projects
    # Run from inside a project (e.g. its src/ folder): use the enclosing project.
    for parent in root.parents:
        found = [p for p in discover(parent) if p.root == parent]
        if found:
            return found
        if (parent / ".git").exists():
            break
    return []


def _detect(projects: list[Project], as_json: bool) -> int:
    if as_json:
        import json

        print(
            json.dumps(
                [
                    {
                        "name": p.name,
                        "root": str(p.root),
                        "runner": p.runner,
                        "language": p.language,
                        "framework": p.framework,
                    }
                    for p in projects
                ],
                indent=2,
            )
        )
        return EXIT_OK
    from .report.terminal import render_projects

    render_projects(projects)
    return EXIT_OK


def _test(args: argparse.Namespace, projects: list[Project], config: Config, cwd: Path) -> int:
    from .report import reporters
    from .report.terminal import render_run
    from .runner import run_plan
    from .scope import build_plan

    outputs: list[tuple[str, str]] = []
    for name, value in (("json", args.json), ("junit", args.junit), ("markdown", args.markdown)):
        if value:
            outputs.append((name, value))
    available = reporters()
    for item in args.report or []:
        name, _, path = item.partition("=")
        if name not in available or not path:
            print(
                f"testweave: unknown report {item!r}; available: {', '.join(sorted(available))}",
                file=sys.stderr,
            )
            return EXIT_USAGE
        outputs.append((name, path))

    targets = list(args.targets)
    quiet_notes = False
    if args.changed:
        from .changes import BUILD_FILES, GitError, changed_files
        from .detect import find_project as owner_of

        try:
            changed = changed_files(cwd, args.base)
        except GitError as exc:
            print(f"testweave: --changed needs a git repository: {exc}", file=sys.stderr)
            return EXIT_USAGE
        changed_projects: set[Path] = set()
        for path in changed:
            owner = owner_of(projects, path)
            if owner is not None:
                changed_projects.add(owner.root)
                targets.append(str(owner.root if path.name in BUILD_FILES else path))
        if not targets:
            if not args.targets and not args.project:
                skipped = sorted(project.name for project in projects)
                if skipped:
                    print(f"testweave: skipped (no changes): {', '.join(skipped)}", file=sys.stderr)
            print("testweave: no changes inside a test project; nothing to run", file=sys.stderr)
            return EXIT_NO_TESTS
        print(f"testweave: {len(changed)} changed file(s)", file=sys.stderr)
        if not args.targets and not args.project:
            skipped = sorted(project.name for project in projects if project.root not in changed_projects)
            if skipped:
                print(f"testweave: skipped (no changes): {', '.join(skipped)}", file=sys.stderr)
        quiet_notes = True

    plan = build_plan(
        projects,
        targets,
        cwd=cwd,
        function=args.function,
        pattern=args.pattern,
        only=args.project,
        localize=args.localize,
    )
    for note in plan.notes:
        if not (quiet_notes and "no tests found" in note):
            print(f"testweave: {note}", file=sys.stderr)
    if not plan.items:
        return EXIT_USAGE

    json_to_stdout = any(path == "-" for _, path in outputs)
    console = sys.stderr if json_to_stdout else sys.stdout
    stream = sys.stderr if args.verbose else None
    selected = ", ".join(runner.project.label for runner, _ in plan.items)
    print(f"testweave: running {selected}", file=sys.stderr)

    def progress(message: str, result: object) -> None:
        if message != "done" and not args.verbose:
            print(f"testweave: {message}", file=sys.stderr)

    report = run_plan(
        plan,
        jobs=args.jobs or config.jobs or 1,
        timeout=args.timeout or config.timeout,
        install=args.install,
        stream=stream,
        progress=progress,
    )
    render_run(report, console, verbose=args.verbose)
    for name, path in outputs:
        text = available[name](report)
        if path == "-":
            sys.stdout.write(text)
        else:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_text(text, encoding="utf-8")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary and os.environ.get("TESTWEAVE_NO_SUMMARY") is None:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(available["markdown"](report))
    if not report.ok:
        return EXIT_FAILED
    return EXIT_OK if any(r.cases for r in report.results) else EXIT_NO_TESTS


def entry() -> None:
    sys.exit(main())
