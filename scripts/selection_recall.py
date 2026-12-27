"""Selection recall: does `testweave test path::function` catch what the full suite catches?

For each project, plant small bugs (operator flips) inside real functions, one at
a time. A bug counts when the full suite catches it; recall is the share of those
that the function-scoped run also catches. Also reports how many tests the scoped
run executed compared with the full suite.

    python scripts/selection_recall.py REPO_ROOT PROJECT_DIR [--mutants 12] [--seed 1]
"""

from __future__ import annotations

import argparse
import ast
import json
import random
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from testweave.symbols import _match_brace, functions_in

FLIPS = [
    (r"(?<![=!<>])==(?!=)", "!="),
    (r"===", "!=="),
    (r"!==", "==="),
    (r"(?<![=!])!=(?!=)", "=="),
    (r" < ", " <= "),
    (r" > ", " >= "),
    (r" <= ", " < "),
    (r" >= ", " > "),
    (r" \+ ", " - "),
    (r" - ", " + "),
    (r"\btrue\b", "false"),
    (r"\bTrue\b", "False"),
    (r" && ", " || "),
    (r" \|\| ", " && "),
    (r"\band\b", "or"),
]
SOURCE_EXT = {".py", ".ts", ".tsx", ".js", ".java"}


def body_span(text: str, suffix: str, name: str) -> tuple[int, int] | None:
    if suffix == ".py":
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
                lines = text.splitlines(keepends=True)
                start = sum(len(x) for x in lines[: node.body[0].lineno - 1])
                end = sum(len(x) for x in lines[: node.end_lineno])
                return start, end
        return None
    match = re.search(
        rf"(?<![\w$.]){re.escape(name)}\s*(?:=\s*(?:async\s*)?\([^)]*\)\s*=>|\([^;{{]*\)[^;{{]*)\{{", text
    )
    if not match:
        return None
    brace = match.end() - 1
    return brace, _match_brace(text, brace)


def mutants(project: Path, rng: random.Random) -> list[tuple[Path, str, int, str, str]]:
    found = []
    for path in sorted(project.rglob("*")):
        rel = path.relative_to(project).as_posix()
        if path.suffix not in SOURCE_EXT or any(
            p in rel
            for p in ("test", "node_modules", "build/", "target/", ".venv", "dist/", "docs/", "example")
        ):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for name in functions_in(path):
            span = body_span(text, path.suffix, name)
            if not span:
                continue
            body = text[span[0] : span[1]]
            for pattern, replacement in FLIPS:
                for m in re.finditer(pattern, body):
                    line = body[: m.start()].count("\n")
                    if body.splitlines()[line].strip().startswith(("//", "#", "*", "/*")):
                        continue
                    found.append((path, name, span[0] + m.start(), m.group(0), replacement))
    rng.shuffle(found)
    return found


def run(repo: Path, *args: str) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "r.json"
        subprocess.run(
            [sys.executable, "-m", "testweave", "test", *args, "--json", str(report), "--timeout", "600"],
            cwd=repo,
            capture_output=True,
            text=True,
            check=False,
        )
        return json.loads(report.read_text()) if report.exists() else {}


def failed(report: dict) -> bool:
    return any(p["failed"] for p in report.get("projects", []))


def ran(report: dict) -> int:
    return sum(p["passed"] + p["failed"] for p in report.get("projects", []))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("repo", type=Path)
    parser.add_argument("project", type=Path)
    parser.add_argument("--mutants", type=int, default=12)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    repo, project = args.repo.resolve(), (args.repo / args.project).resolve()
    rel_project = project.relative_to(repo).as_posix()
    baseline = run(repo, rel_project)
    if failed(baseline) or not ran(baseline):
        sys.exit(f"baseline is not green for {rel_project}")
    full_count = ran(baseline)
    caught = scoped_caught = tried = 0
    scoped_sizes = []
    for path, name, offset, old, new in mutants(project, random.Random(args.seed)):
        if caught >= args.mutants or tried >= args.mutants * 6:
            break
        tried += 1
        original = path.read_text(encoding="utf-8")
        path.write_text(original[:offset] + new + original[offset + len(old) :], encoding="utf-8")
        try:
            target = f"{path.relative_to(repo).as_posix()}::{name}"
            full = run(repo, rel_project)
            if not failed(full):
                continue
            caught += 1
            scoped = run(repo, target)
            hit = failed(scoped)
            scoped_caught += hit
            scoped_sizes.append(ran(scoped))
            change = f"{old.strip()} -> {new.strip()}"
            print(f"{'hit ' if hit else 'MISS'} {target}  {change}  ({ran(scoped)} tests)", flush=True)
        finally:
            path.write_text(original, encoding="utf-8")
    if caught:
        average = sum(scoped_sizes) / len(scoped_sizes)
        print(
            f"\n{rel_project}: {scoped_caught}/{caught} caught by the function run "
            f"({100 * scoped_caught / caught:.0f}% recall); it ran {average:.0f} tests on average "
            f"vs {full_count} for the full suite ({tried - caught} mutants survived the full suite)"
        )
    shutil.rmtree(project / ".pytest_cache", ignore_errors=True)


if __name__ == "__main__":
    main()
