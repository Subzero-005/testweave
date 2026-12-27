"""Jest, Vitest and plain ``npm test`` projects."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Callable, Optional

from ..models import ProjectResult, Selection, Status, TestCase
from .base import Adapter, strip_ansi, which
from .locate import locate

_TEST_FILE = re.compile(r"\.(test|spec)\.[cm]?[jt]sx?$")


def _uses_react_scripts(root: Path) -> bool:
    try:
        package = json.loads((root / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    deps = {**(package.get("dependencies") or {}), **(package.get("devDependencies") or {})}
    return "react-scripts" in deps


def _package_manager(name: str) -> list[str]:
    """``pnpm``/``yarn`` if installed, else through corepack, else fetched by npx."""
    import shutil

    if shutil.which(name):
        return [name]
    if shutil.which("corepack"):
        return ["corepack", name]
    return ["npx", "--yes", name]


class JsAdapter(Adapter):
    def is_test_file(self, path: Path) -> bool:
        if "node_modules" in path.parts:
            return False
        if _TEST_FILE.search(path.name):
            return True
        return "__tests__" in path.parts and path.suffix in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs")

    def problem(self) -> Optional[str]:
        if not any((d / "node_modules").is_dir() for d in (self.root, *self.root.parents)):
            return "dependencies are not installed (run `npm install`, or use `testweave test --install`)"
        return None

    def install_command(self) -> Optional[list[str]]:
        if (self.root / "pnpm-lock.yaml").exists():
            return [*_package_manager("pnpm"), "install", "--frozen-lockfile"]
        if (self.root / "yarn.lock").exists():
            return [*_package_manager("yarn"), "install"]
        if (self.root / "package-lock.json").exists():
            return ["npm", "ci", "--no-audit", "--no-fund"]
        return ["npm", "install", "--no-audit", "--no-fund"]

    def select_for_source(self, source: Path) -> Selection:
        if self.is_test_file(source):
            return Selection("files", [source], reason=f"test file {source.name}")
        return Selection("related", [source], reason=f"tests that import {source.name} (dependency graph)")

    def parse(self, report: Path, started: float) -> list[TestCase]:
        if not report.exists():
            return []
        data = json.loads(report.read_text(encoding="utf-8"))
        return parse_jest_json(data, self.root)

    def run(self, selection: Selection, **kwargs: Any) -> ProjectResult:
        result = super().run(selection, **kwargs)
        if selection.tests or selection.pattern:
            # Jest and Vitest report tests excluded by -t as skipped; leave them out.
            wanted = _title_matcher(selection)
            result.cases = [
                c for c in result.cases if c.status != "skipped" or wanted(c.name.replace(" › ", " "))
            ]
        return result

    def explain_failure(self, output: str) -> str:
        first = next((ln for ln in strip_ansi(output).splitlines() if "rror" in ln), "")
        return f"{self.runner} failed before reporting tests" + (f": {first.strip()}" if first else "")


def parse_jest_json(data: dict, root: Path) -> list[TestCase]:  # type: ignore[type-arg]
    """Jest's ``--json`` format, which Vitest's JSON reporter also follows."""
    cases: list[TestCase] = []
    for suite in data.get("testResults", []):
        file_path = suite.get("name", "")
        try:
            relative = Path(file_path).resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            relative = file_path
        assertions = suite.get("assertionResults", [])
        for item in assertions:
            raw_status = item.get("status")
            status = {
                "passed": "passed",
                "failed": "failed",
                "pending": "skipped",
                "skipped": "skipped",
                "todo": "skipped",
                "disabled": "skipped",
            }.get(raw_status, "error")
            messages = [strip_ansi(m) for m in item.get("failureMessages") or []]
            details = "\n".join(messages)
            file, line = locate(details, root)
            location = item.get("location") or {}
            title_path = [*(item.get("ancestorTitles") or []), item.get("title", "?")]
            cases.append(
                TestCase(
                    name=" › ".join(t for t in title_path if t),
                    suite=relative,
                    status=status,  # type: ignore[arg-type]
                    duration=(item.get("duration") or 0) / 1000,
                    message=details.strip().splitlines()[0] if details.strip() else "",
                    details=details[:8000],
                    file=file or relative,
                    line=line or (location.get("line") if isinstance(location, dict) else None),
                )
            )
        message = strip_ansi(suite.get("message") or "").strip()
        if not assertions and suite.get("status") == "failed" and message:
            # The file failed to load (syntax error, missing import, ...).
            file, line = locate(message, root)
            cases.append(
                TestCase(
                    name="(test file failed to load)",
                    suite=relative,
                    status="error",
                    message=next((ln for ln in message.splitlines() if ln.strip()), message)[:500],
                    details=message[:8000],
                    file=file or relative,
                    line=line,
                )
            )
    return cases


class JestAdapter(JsAdapter):
    runner = "jest"

    def command(self, selection: Selection, report: Path) -> list[str]:
        if _uses_react_scripts(self.root):
            base = [which("react-scripts", self.root) or "react-scripts", "test", "--watchAll=false"]
        else:
            base = [which("jest", self.root) or "jest"]
        cmd = [*base, "--ci", "--json", f"--outputFile={report}", "--passWithNoTests"]
        if selection.kind == "related":
            cmd += ["--findRelatedTests", *map(str, selection.paths)]
        elif selection.kind == "files":
            cmd += ["--runTestsByPath", *map(str, selection.paths)]
        return cmd + name_filter(selection)


def name_filter(selection: Selection) -> list[str]:
    """``-t`` for a user pattern, or an exact match on the selected test titles."""
    if selection.pattern:
        return ["-t", selection.pattern]
    if selection.tests:
        titles = "|".join(re.escape(t) for t in selection.tests)
        return ["-t", f"^(?:{titles})$"]
    return []


def _title_matcher(selection: Selection) -> Callable[[str], bool]:
    if selection.pattern:
        try:
            regex = re.compile(selection.pattern, re.IGNORECASE)
        except re.error:
            return lambda title: selection.pattern.lower() in title.lower()  # type: ignore[union-attr]
        return lambda title: regex.search(title) is not None
    names = set(selection.tests)
    return lambda title: title in names


class VitestAdapter(JsAdapter):
    runner = "vitest"

    def command(self, selection: Selection, report: Path) -> list[str]:
        binary = which("vitest", self.root) or "vitest"
        if selection.kind == "related":
            cmd = [binary, "related", "--run", *map(str, selection.paths)]
        else:
            cmd = [binary, "run"]
            if selection.kind == "files":
                cmd += [os.path.relpath(p, self.root) for p in selection.paths]
        cmd += ["--reporter=json", f"--outputFile={report}", "--passWithNoTests"]
        return cmd + name_filter(selection)


class NpmScriptAdapter(JsAdapter):
    """Projects whose only test entry point is ``npm test``: pass/fail only."""

    runner = "npm"

    def command(self, selection: Selection, report: Path) -> list[str]:
        return ["npm", "test", "--silent"]

    def parse(self, report: Path, started: float) -> list[TestCase]:
        return []

    def run(self, selection: Selection, **kwargs: Any) -> ProjectResult:
        result = super().run(Selection("all", reason="npm test runs everything"), **kwargs)
        ran = result.command and result.exit_code not in (None, 127) and not result.skipped_reason
        if ran and (result.problem is None or not result.cases):
            status: Status = "passed" if result.exit_code == 0 else "failed"
            message = "" if status == "passed" else "npm test exited with an error"
            details = "" if status == "passed" else result.output_tail
            result.cases = [TestCase("npm test", "package.json", status, result.duration, message, details)]
            result.problem = None
        return result
