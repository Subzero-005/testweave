from __future__ import annotations

import os

from ..models import ProjectResult, RunReport, TestCase


def relative(path: object) -> str:
    try:
        return os.path.relpath(str(path))
    except ValueError:  # different drive on Windows
        return str(path)


def location(case: TestCase, result: ProjectResult) -> str:
    if not case.file:
        return case.suite
    path = case.file
    if not os.path.isabs(path):
        path = str(result.project.root / path)
    text = relative(path).replace("\\", "/")
    return f"{text}:{case.line}" if case.line else text


def failures(result: ProjectResult) -> list[TestCase]:
    return [c for c in result.cases if c.status in ("failed", "error")]


def summary_counts(report: RunReport) -> dict[str, int]:
    return {
        "projects": len(report.results),
        "passed": report.total("passed"),
        "failed": report.total("failed"),
        "skipped": report.total("skipped"),
        "errors": sum(1 for r in report.results if r.problem),
    }


def fmt_duration(seconds: float) -> str:
    if seconds < 1:
        return f"{seconds * 1000:.0f}ms"
    if seconds < 60:
        return f"{seconds:.1f}s"
    return f"{int(seconds // 60)}m{int(seconds % 60):02d}s"
