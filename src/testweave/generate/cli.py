"""``testweave generate`` command."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ..adapters import adapter_for
from ..config import Config
from ..detect import find_project
from ..models import Project
from ..scope import parse_target
from ..symbols import defines, functions_in
from .engine import GenerationError, generate
from .providers import ProviderError, get_provider


def run_generate(args: argparse.Namespace, projects: list[Project], config: Config, cwd: Path) -> int:
    def log(message: str) -> None:
        print(f"testweave: {message}", file=sys.stderr)

    target = parse_target(args.target, cwd)
    if target.path is None or not target.path.is_file():
        log(f"{args.target}: not a file (give a source file, or path::function)")
        return 2
    project = find_project(projects, target.path)
    if project is None:
        log(f"{args.target}: not inside any detected project")
        return 2
    adapter = adapter_for(project)
    functions = [target.function] if target.function else []
    if target.function and not defines(target.path, target.function):
        known = ", ".join(functions_in(target.path)[:12]) or "none found"
        log(f"{target.function!r} is not defined in {target.path.name} (functions: {known})")
        return 2
    try:
        provider = get_provider(args.provider, args.model, dict(config.generate))
        log(f"{project.label}: generating tests for {args.target} with {provider.description}")
        log("the source file and an example test are sent to the model provider")
        result = generate(
            adapter,
            target.path,
            functions,
            provider,
            attempts=max(1, args.attempts),
            dry_run=args.dry_run,
            force=args.force,
            keep_failing=args.keep_failing,
            timeout=config.timeout,
            log=log,
        )
    except (ProviderError, GenerationError) as exc:
        log(str(exc))
        return 1
    if args.dry_run and result.code:
        sys.stdout.write(result.code)
    if result.problem:
        log(result.problem)
        return 1
    where = "(dry run, not written)" if args.dry_run else str(result.path.relative_to(project.root))
    print(
        f"✓ kept {result.kept} passing test(s) in {where}"
        + (f", {result.disabled} disabled" if result.disabled else "")
    )
    if result.possible_bugs:
        print(
            f"\n{len(result.possible_bugs)} generated test(s) fail against the current code. "
            "Either the test guessed wrong or the code has a bug - worth a look:"
        )
        for bug in result.possible_bugs:
            print(f"  ? {bug.test}: {bug.message[:200]}")
        if not args.keep_failing:
            print("  (removed from the file; rerun with --keep-failing to keep them as skipped tests)")
    return 0
