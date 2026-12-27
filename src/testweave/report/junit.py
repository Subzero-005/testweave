"""One merged JUnit XML file for every project: CI systems understand it."""

from __future__ import annotations

import re
from xml.etree import ElementTree as ET

from ..models import RunReport

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _clean(text: str) -> str:
    return _CONTROL.sub("", text)


def render(report: RunReport) -> str:
    root = ET.Element("testsuites", name="testweave", time=f"{report.duration:.3f}")
    totals = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    for result in report.results:
        suite = ET.SubElement(root, "testsuite", name=result.project.name)
        counts = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
        for case in result.cases:
            counts["tests"] += 1
            element = ET.SubElement(
                suite,
                "testcase",
                classname=f"{result.project.name}.{case.suite}",
                name=_clean(case.name),
                time=f"{case.duration:.3f}",
            )
            if case.file:
                element.set("file", case.file)
            if case.line:
                element.set("line", str(case.line))
            if case.status in ("failed", "error"):
                key = "failures" if case.status == "failed" else "errors"
                counts[key] += 1
                child = ET.SubElement(
                    element, "failure" if key == "failures" else "error", message=_clean(case.message[:500])
                )
                child.text = _clean(case.details or case.message)
            elif case.status == "skipped":
                counts["skipped"] += 1
                ET.SubElement(element, "skipped")
        if result.problem:
            counts["tests"] += 1
            counts["errors"] += 1
            element = ET.SubElement(suite, "testcase", classname=result.project.name, name="(runner)")
            error = ET.SubElement(element, "error", message=_clean(result.problem))
            error.text = _clean(result.output_tail)
        suite.set("time", f"{result.duration:.3f}")
        for key, value in counts.items():
            suite.set(key, str(value))
            totals[key] += value
    for key, value in totals.items():
        root.set(key, str(value))
    ET.indent(root) if hasattr(ET, "indent") else None
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"
