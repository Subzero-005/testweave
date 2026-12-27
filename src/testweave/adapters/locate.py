"""Find the most relevant ``file:line`` in a failure message or stack trace."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Optional

# "at Object.<anonymous> (/abs/src/cart.test.js:12:5)"  or  "at /abs/x.test.ts:3:9"
_JS_FRAME = re.compile(r"\(?((?:[A-Za-z]:)?[^\s():]+\.(?:[cm]?[jt]sx?|vue|svelte)):(\d+):\d+\)?")
# "at com.example.InventoryTest.reserve(InventoryTest.java:22)"
_JAVA_FRAME = re.compile(r"at ([\w$.]+)\.[\w$<>]+\(([\w$]+\.(?:java|kt|groovy|scala)):(\d+)\)")
# "tests/test_x.py:10: AssertionError"  or  'File "x.py", line 10'
_PY_FRAME = re.compile(r"^([^\s:]+\.py):(\d+):", re.MULTILINE)
_PY_TRACE = re.compile(r'File "([^"]+\.py)", line (\d+)')


def _relative(path: str, root: Optional[Path]) -> str:
    if root is not None and os.path.isabs(path):
        try:
            return Path(path).resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            pass
    return path.replace("\\", "/")


def locate(text: str, root: Optional[Path] = None, suite: str = "") -> tuple[Optional[str], Optional[int]]:
    """Best guess at where a failure happened, preferring frames inside the project.

    Frames in ``node_modules`` or site-packages are skipped; for Java, frames of
    the test class (``suite``) are preferred over JDK/JUnit frames.
    """
    if not text:
        return None, None
    for match in _JAVA_FRAME.finditer(text):
        owner, file, line = match.group(1), match.group(2), int(match.group(3))
        if suite and (owner == suite or owner.startswith(suite + "$")):
            package = suite.rsplit(".", 1)[0].replace(".", "/") if "." in suite else ""
            return (f"{package}/{file}" if package else file), line
    outside: Optional[tuple[str, int]] = None
    for regex in (_JS_FRAME, _PY_FRAME, _PY_TRACE):
        for match in regex.finditer(text):
            path, line = match.group(1), int(match.group(2))
            if "node_modules" in path or "site-packages" in path or path.startswith("node:"):
                continue
            relative = _relative(path, root)
            if root is not None and os.path.isabs(relative):
                outside = outside or (relative, line)  # e.g. the standard library
                continue
            return relative, line
    if outside:
        return outside
    java = _JAVA_FRAME.search(text)
    if java and not java.group(1).startswith(("java.", "org.junit", "jdk.", "sun.")):
        return java.group(2), int(java.group(3))
    return None, None
