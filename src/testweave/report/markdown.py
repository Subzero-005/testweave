"""Markdown summary for pull request comments and GitHub job summaries."""

from __future__ import annotations

from ..models import RunReport
from .common import failures, fmt_duration, location, summary_counts

_ICON = {"passed": "✅", "failed": "❌", "error": "⚠️", "skipped": "⏭️"}

HOMEPAGE = "https://github.com/Subzero-005/testweave"


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def render(report: RunReport, max_failures: int = 30) -> str:
    counts = summary_counts(report)
    headline = "All tests passed" if report.ok else "Tests failed"
    lines = [
        f"### {_ICON['passed' if report.ok else 'failed']} testweave: {headline}",
        "",
        f"{counts['passed']} passed, {counts['failed']} failed, {counts['skipped']} skipped "
        f"across {counts['projects']} project(s) in {fmt_duration(report.duration)}.",
        "",
        "| Project | Runner | Result | Passed | Failed | Skipped | Time |",
        "|---|---|---|---:|---:|---:|---:|",
    ]
    for r in report.results:
        lines.append(
            f"| {_cell(r.project.name)} | {r.project.runner} | {_ICON[r.status]} {r.status} "
            f"| {r.passed} | {r.failed} | {r.skipped} | {fmt_duration(r.duration)} |"
        )
    shown = 0
    problem_lines = [
        f"- **{_cell(r.project.name)}**: {_cell(r.problem)}" for r in report.results if r.problem
    ]
    if problem_lines:
        lines += ["", "**Could not run**", "", *problem_lines]
    failed = [(r, c) for r in report.results for c in failures(r)]
    if failed:
        lines += ["", "<details open><summary><b>Failures</b></summary>", ""]
        for r, case in failed:
            if shown == max_failures:
                lines.append(f"- … and {len(failed) - shown} more")
                break
            shown += 1
            message = f": {_cell(case.message[:200])}" if case.message else ""
            lines.append(f"- `{location(case, r)}` **{_cell(case.full_name)}**{message}")
        lines += ["", "</details>"]
    lines += ["", f"<sub>Report by [testweave]({HOMEPAGE})</sub>"]
    return "\n".join(lines) + "\n"
