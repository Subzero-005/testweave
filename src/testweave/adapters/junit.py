"""Parse JUnit XML reports (Maven Surefire, Gradle, pytest --junitxml)."""

from __future__ import annotations

import time
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from pathlib import Path
from typing import Optional

from ..models import Status, TestCase
from .locate import locate


def parse_junit_xml(path: Path, project_root: Optional[Path] = None) -> list[TestCase]:
    """Test cases from one JUnit XML file (``<testsuite>`` or ``<testsuites>`` root)."""
    try:
        tree = ET.parse(path)
    except (ET.ParseError, OSError):
        return []
    cases: list[TestCase] = []
    for element in tree.getroot().iter("testcase"):
        status: Status = "passed"
        message = details = ""
        for child in element:
            tag = child.tag
            if tag in ("failure", "error"):
                status = "failed" if tag == "failure" else "error"
                message = (child.get("message") or "").strip()
                details = (child.text or "").strip()
                if not message:
                    message = details.splitlines()[0] if details else tag
                break
            if tag == "skipped":
                status = "skipped"
                message = (child.get("message") or "").strip()
        try:
            duration = float(element.get("time") or 0)
        except ValueError:
            duration = 0.0
        suite = element.get("classname") or ""
        file, line = locate(f"{details}\n{message}", project_root, suite)
        cases.append(
            TestCase(
                name=element.get("name") or "?",
                suite=suite,
                status=status,
                duration=duration,
                message=message[:2000],
                details=details[:8000],
                file=file or element.get("file"),
                line=line if line is not None else _int(element.get("line")),
            )
        )
    return cases


def _int(value: Optional[str]) -> Optional[int]:
    try:
        return int(value) if value else None
    except ValueError:
        return None


Snapshot = dict[Path, tuple[int, int]]


def snapshot(roots: Iterable[Path], patterns: Iterable[str]) -> Snapshot:
    """(mtime_ns, size) of every report file that exists now."""
    state: Snapshot = {}
    for path in _matching(roots, patterns):
        try:
            info = path.stat()
        except OSError:
            continue
        state[path] = (info.st_mtime_ns, info.st_size)
    return state


def collect_reports(roots: Iterable[Path], patterns: Iterable[str], before: Snapshot) -> list[Path]:
    """Report files written since ``before`` was taken: new files or changed ones.

    Comparing against a snapshot (not a timestamp) keeps reports from an earlier
    build out, even when that build finished a moment ago.
    """
    found = []
    for path in _matching(roots, patterns):
        try:
            info = path.stat()
        except OSError:
            continue
        if before.get(path) != (info.st_mtime_ns, info.st_size):
            found.append(path)
    return sorted(set(found))


def _matching(roots: Iterable[Path], patterns: Iterable[str]) -> list[Path]:
    paths: list[Path] = []
    for root in roots:
        for pattern in patterns:
            paths += [p for p in root.glob(pattern) if "node_modules" not in p.parts]
    return paths


def now() -> float:
    return time.time()
