"""Shared data types: projects, selections and results."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Optional

Status = Literal["passed", "failed", "error", "skipped"]


@dataclass(frozen=True)
class Project:
    """One testable unit found in the repository (a package.json, pom.xml, ...)."""

    root: Path
    runner: str  # jest | vitest | npm | maven | gradle | pytest
    language: str  # typescript | javascript | java | kotlin | python
    name: str
    framework: Optional[str] = None  # react, spring, node, ...

    @property
    def label(self) -> str:
        return f"{self.name} ({self.runner})"


@dataclass
class Selection:
    """Which tests of one project to run.

    * ``all``: every test
    * ``files``: these test files
    * ``related``: tests related to these source files (runner decides, e.g. Jest)
    * ``classes``: these test classes (Java), optionally ``Class#method``
    * ``tests``: narrows files/classes to individual test cases
    * ``pattern``: tests whose name matches ``pattern`` (combinable with the above)
    """

    kind: Literal["all", "files", "related", "classes"] = "all"
    paths: list[Path] = field(default_factory=list)
    classes: list[str] = field(default_factory=list)
    #: individual test cases, when the selection is narrower than whole files:
    #: JS titles ("describe it"), Java "Class#method", pytest node ids.
    tests: list[str] = field(default_factory=list)
    pattern: Optional[str] = None
    reason: str = ""  # human explanation, e.g. "3 test files reference applyDiscount"

    @property
    def empty(self) -> bool:
        return self.kind != "all" and not self.paths and not self.classes


@dataclass
class TestCase:
    """One test result in a runner-independent form."""

    __test__ = False  # not a pytest test class

    name: str
    suite: str  # file or class
    status: Status
    duration: float = 0.0
    message: str = ""
    details: str = ""
    file: Optional[str] = None
    line: Optional[int] = None

    @property
    def full_name(self) -> str:
        return f"{self.suite} › {self.name}" if self.suite else self.name

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "suite": self.suite,
            "status": self.status,
            "duration": round(self.duration, 4),
            "message": self.message,
            "file": self.file,
            "line": self.line,
        }


@dataclass
class ProjectResult:
    """Outcome of running one project."""

    project: Project
    selection: Selection
    command: list[str]
    exit_code: Optional[int]
    duration: float
    cases: list[TestCase] = field(default_factory=list)
    problem: Optional[str] = None  # set when the runner could not run or report
    output_tail: str = ""
    skipped_reason: Optional[str] = None  # set when nothing was selected

    def count(self, status: Status) -> int:
        return sum(1 for case in self.cases if case.status == status)

    @property
    def passed(self) -> int:
        return self.count("passed")

    @property
    def failed(self) -> int:
        return self.count("failed") + self.count("error")

    @property
    def skipped(self) -> int:
        return self.count("skipped")

    @property
    def ok(self) -> bool:
        if self.skipped_reason:
            return True
        return self.problem is None and self.failed == 0 and self.exit_code in (0, None)

    @property
    def status(self) -> str:
        if self.skipped_reason:
            return "skipped"
        if self.problem:
            return "error"
        if not self.ok:
            return "failed"
        return "passed" if self.cases else "skipped"


@dataclass
class RunReport:
    results: list[ProjectResult]
    duration: float

    @property
    def ok(self) -> bool:
        return all(result.ok for result in self.results)

    def total(self, attribute: str) -> int:
        return sum(int(getattr(result, attribute)) for result in self.results)
