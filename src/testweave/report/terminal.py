"""Human-readable output for the terminal."""

from __future__ import annotations

import os
import sys
from typing import IO, Optional

from ..models import Project, ProjectResult, RunReport
from .common import failures, fmt_duration, location, relative


class Style:
    def __init__(self, stream: IO[str], color: Optional[bool] = None) -> None:
        if color is None:
            color = (
                hasattr(stream, "isatty")
                and stream.isatty()
                and "NO_COLOR" not in os.environ
                and os.environ.get("TERM") != "dumb"
            )
        self.color = color
        encoding = (getattr(stream, "encoding", None) or "").lower()
        self.unicode = "utf" in encoding
        self.marks = {
            "passed": "✓" if self.unicode else "ok",
            "failed": "✗" if self.unicode else "FAIL",
            "error": "!" if self.unicode else "ERR",
            "skipped": "–" if self.unicode else "skip",
        }

    def paint(self, text: str, code: str) -> str:
        return f"\x1b[{code}m{text}\x1b[0m" if self.color else text

    def status(self, status: str) -> str:
        code = {"passed": "32", "failed": "31", "error": "33", "skipped": "2"}[status]
        return self.paint(self.marks[status], code + ";1")


def render_projects(projects: list[Project], stream: IO[str] = sys.stdout) -> None:
    style = Style(stream)
    if not projects:
        stream.write("No test projects found.\n")
        return
    width = max(len(p.name) for p in projects)
    kinds = [p.language + (f", {p.framework}" if p.framework else "") for p in projects]
    kind_width = max(len(k) for k in kinds)
    for project, kind in zip(projects, kinds):
        stream.write(
            f"  {style.paint(project.name.ljust(width), '1')}  "
            f"{project.runner:<7} {kind:<{kind_width}}  "
            f"{style.paint(relative(project.root), '2')}\n"
        )


_NOISE = (
    "node_modules",
    "node:internal",
    "(<anonymous>)",
    "at new Promise",
    "at org.junit.",
    "at java.base/",
    "at jdk.internal.",
    "at org.apache.maven.",
    "at sun.reflect.",
    "at java.lang.reflect.",
    "at org.gradle.",
    "at worker.org.gradle.",
)


def useful_lines(text: str) -> list[str]:
    """Failure text without framework stack frames, which are rarely useful."""
    lines = text.strip().splitlines()
    kept = [line for line in lines if not any(noise in line for noise in _NOISE)]
    while kept and not kept[-1].strip():
        kept.pop()
    return kept


def project_line(result: ProjectResult, style: Style) -> str:
    counts = []
    if result.passed:
        counts.append(style.paint(f"{result.passed} passed", "32"))
    if result.failed:
        counts.append(style.paint(f"{result.failed} failed", "31"))
    if result.skipped:
        counts.append(f"{result.skipped} skipped")
    detail = ", ".join(counts)
    if result.skipped_reason:
        detail = style.paint(f"nothing to run: {result.skipped_reason}", "2")
    elif result.problem:
        detail = (f"{detail}; " if detail else "") + style.paint(result.problem, "33")
    elif not result.cases:
        detail = "no tests ran"
    scope = ""
    if result.selection.kind != "all" and result.selection.reason and not result.skipped_reason:
        scope = style.paint(f"  [{result.selection.reason}]", "2")
    timing = f"  {fmt_duration(result.duration)}" if result.command else ""
    return f"{style.status(result.status)} {style.paint(result.project.label, '1')}  {detail}{timing}{scope}"


def render_run(report: RunReport, stream: IO[str] = sys.stdout, verbose: bool = False) -> None:
    style = Style(stream)
    write = stream.write
    write("\n")
    for result in report.results:
        write(project_line(result, style) + "\n")
        if verbose:
            for case in result.cases:
                timing = style.paint(fmt_duration(case.duration), "2")
                write(f"    {style.status(case.status)} {case.full_name}  {timing}\n")
    failed = [(r, c) for r in report.results for c in failures(r)]
    if failed:
        write("\n" + style.paint("Failures", "1;31") + "\n")
        for result, case in failed:
            write(f"\n  {style.status(case.status)} {case.full_name}\n")
            write(f"    {style.paint(location(case, result), '36')}  ({result.project.name})\n")
            body = useful_lines(case.details or case.message)
            for line in body[:12]:
                write(f"    {line}\n")
            if len(body) > 12:
                write(style.paint(f"    … {len(body) - 12} more lines\n", "2"))
    broken = [r for r in report.results if r.problem and r.output_tail]
    for result in broken:
        write("\n" + style.paint(f"{result.project.label}: {result.problem}", "1;33") + "\n")
        if result.command:
            write(style.paint(f"  $ {' '.join(result.command)}", "2") + "\n")
        for line in result.output_tail.splitlines()[-25:]:
            write(f"  {line}\n")
    passed, failed_n, skipped = report.total("passed"), report.total("failed"), report.total("skipped")
    errors = sum(1 for r in report.results if r.problem)
    parts = [style.paint(f"{passed} passed", "32")]
    if failed_n:
        parts.append(style.paint(f"{failed_n} failed", "31"))
    if skipped:
        parts.append(f"{skipped} skipped")
    if errors:
        parts.append(style.paint(f"{errors} project(s) could not run", "33"))
    verdict = style.paint("PASSED" if report.ok else "FAILED", "1;32" if report.ok else "1;31")
    scope = f"{len(report.results)} project(s), {fmt_duration(report.duration)}"
    write(f"\n{verdict}  {', '.join(parts)} in {scope}\n")
