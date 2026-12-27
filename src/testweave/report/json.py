from __future__ import annotations

import json
from typing import Any

from .. import __version__
from ..models import RunReport
from .common import failures, location, relative, summary_counts


def to_dict(report: RunReport) -> dict[str, Any]:
    return {
        "tool": "testweave",
        "version": __version__,
        "ok": report.ok,
        "duration": round(report.duration, 3),
        "summary": summary_counts(report),
        "projects": [
            {
                "name": r.project.name,
                "root": relative(r.project.root).replace("\\", "/"),
                "runner": r.project.runner,
                "language": r.project.language,
                "status": r.status,
                "selection": {
                    "kind": r.selection.kind,
                    "reason": r.selection.reason,
                    "pattern": r.selection.pattern,
                },
                "command": r.command,
                "exit_code": r.exit_code,
                "duration": round(r.duration, 3),
                "passed": r.passed,
                "failed": r.failed,
                "skipped": r.skipped,
                "problem": r.problem,
                "skipped_reason": r.skipped_reason,
                "failures": [{**case.to_dict(), "location": location(case, r)} for case in failures(r)],
                "tests": [case.to_dict() for case in r.cases],
            }
            for r in report.results
        ],
    }


def render(report: RunReport) -> str:
    return json.dumps(to_dict(report), indent=2) + "\n"
