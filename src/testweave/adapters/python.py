"""pytest projects (also runs unittest-style tests)."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Optional

from ..models import Selection, TestCase
from ..symbols import TestBlock
from .base import Adapter, python_for
from .junit import parse_junit_xml


class PytestAdapter(Adapter):
    runner = "pytest"

    def __init__(self, project, localize: bool = False) -> None:  # type: ignore[no-untyped-def]
        super().__init__(project)
        self.python = python_for(self.root)
        self.localize = localize

    def is_test_file(self, path: Path) -> bool:
        name = path.name
        return path.suffix == ".py" and (name.startswith("test_") or name.endswith("_test.py"))

    def problem(self) -> Optional[str]:
        check = subprocess.run([self.python, "-c", "import pytest"], capture_output=True, check=False)
        if check.returncode != 0:
            return f"pytest is not installed for {self.python}"
        return None

    def select_for_source(self, source: Path) -> Selection:
        if self.is_test_file(source):
            return Selection("files", [source], reason=f"test file {source.name}")
        return self._with_doctests(super().select_for_source(source), source)

    def select_for_function(self, source: Optional[Path], function: str) -> Selection:
        return self._with_doctests(super().select_for_function(source, function), source)

    def runs_doctests(self) -> bool:
        for name in ("pyproject.toml", "pytest.ini", "setup.cfg", "tox.ini"):
            path = self.root / name
            try:
                if "--doctest-modules" in path.read_text(encoding="utf-8", errors="replace"):
                    return True
            except OSError:
                continue
        return False

    def _with_doctests(self, selection: Selection, source: Optional[Path]) -> Selection:
        """Projects that run doctests: the module's own examples are tests of it too."""
        if source is None or self.is_test_file(source) or not self.runs_doctests():
            return selection
        if source not in selection.paths:
            selection.paths.append(source)
            if selection.tests:
                selection.tests.append(str(source))
            selection.reason += " + its doctests"
        return selection

    def command(self, selection: Selection, report: Path) -> list[str]:
        cmd = [self.python, "-m", "pytest", f"--junitxml={report}", "-o", "junit_family=xunit2", "-q"]
        if self.localize:
            cmd.append("--suspect")
        if selection.kind == "files":
            cmd += self.node_ids(selection)
        if selection.pattern:
            cmd += ["-k", selection.pattern]
        return cmd

    def node_ids(self, selection: Selection) -> list[str]:
        if not selection.tests:
            return [str(p) for p in selection.paths]
        return list(selection.tests)

    def selection_for_cases(self, cases: list[tuple[Path, TestBlock]], whole: list[Path]) -> Selection:
        ids = [str(p) for p in whole]
        for path, block in cases:
            if path in whole:
                continue
            parts = [str(path), *([block.owner] if block.owner else []), block.name]
            ids.append("::".join(parts))
        paths = list(dict.fromkeys([*whole, *(p for p, _ in cases)]))
        return Selection("files", paths, tests=list(dict.fromkeys(ids)))

    def parse(self, report: Path, started: float) -> list[TestCase]:
        cases = parse_junit_xml(report, self.root) if report.exists() else []
        for case in cases:
            if case.status == "error" and "ModuleNotFoundError" in case.details:
                missing = re.search(r"No module named '([^']+)'", case.details)
                case.message = (
                    f"cannot import {missing.group(1) if missing else 'a module'}: install the "
                    f"project's test dependencies for {self.python}, or create a .venv in the project"
                )
        return cases
