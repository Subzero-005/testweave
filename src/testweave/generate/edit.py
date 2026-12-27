"""Remove or disable individual test cases in a generated file."""

from __future__ import annotations

import re
from pathlib import Path

from ..symbols import TestBlock, tests_in_text

REASON = "testweave: fails against the current code - possible bug, review"


def _match(block: TestBlock, failing: set[str], suffix: str) -> bool:
    return block.name in failing


def failing_names(case_names: list[str], suffix: str) -> set[str]:
    """Runner test names -> block names (JS "describe › title" -> "describe title")."""
    if suffix in (".java", ".kt", ".groovy", ".scala"):
        return {re.sub(r"\(.*\)$", "", name).strip() for name in case_names}
    if suffix == ".py":
        return {re.sub(r"\[.*\]$", "", name) for name in case_names}
    return {name.replace(" › ", " ") for name in case_names}


def remove_tests(path: Path, names: set[str]) -> int:
    text = path.read_text(encoding="utf-8")
    blocks = [b for b in tests_in_text(text, path.suffix) if _match(b, names, path.suffix)]
    for block in sorted(blocks, key=lambda b: b.start, reverse=True):
        start, end = _line_span(text, block.start, block.end, path.suffix)
        text = text[:start] + text[end:]
    path.write_text(text, encoding="utf-8")
    return len(blocks)


def disable_tests(path: Path, names: set[str]) -> int:
    """Mark tests skipped with a reason, so they document a suspected bug."""
    text = path.read_text(encoding="utf-8")
    suffix = path.suffix
    blocks = [b for b in tests_in_text(text, suffix) if _match(b, names, suffix)]
    for block in sorted(blocks, key=lambda b: b.start, reverse=True):
        indent = _indent(text, block.start)
        if suffix == ".py":
            indent = re.match(r"[ \t]*", text[block.start :]).group(0)  # type: ignore[union-attr]
            text = (
                text[: block.start] + f'{indent}@pytest.mark.skip(reason="{REASON}")\n' + text[block.start :]
            )
        elif suffix in (".java", ".kt", ".groovy", ".scala"):
            text = text[: block.start] + f'@Disabled("{REASON}")\n{indent}' + text[block.start :]
        else:
            head = text[block.start : block.start + 40]
            replaced = re.sub(r"^(it|test)\b(\.only)?", r"\1.skip", head, count=1)
            text = text[: block.start] + replaced + text[block.start + 40 :]
            text = text[: block.start] + f"// {REASON}\n{indent}" + text[block.start :]
    if blocks and suffix == ".py" and not re.search(r"^import pytest\b", text, re.MULTILINE):
        text = "import pytest\n" + text
    if blocks and suffix == ".java" and "org.junit.jupiter.api.Disabled" not in text:
        text = re.sub(
            r"^(package [\w.]+;\n)",
            r"\1\nimport org.junit.jupiter.api.Disabled;\n",
            text,
            count=1,
            flags=re.MULTILINE,
        )
        if "org.junit.jupiter.api.Disabled" not in text:
            text = "import org.junit.jupiter.api.Disabled;\n" + text
    path.write_text(text, encoding="utf-8")
    return len(blocks)


def _line_span(text: str, start: int, end: int, suffix: str) -> tuple[int, int]:
    """Widen a test's span to whole lines, its leading comments and one blank line after."""
    comment = "#" if suffix == ".py" else "//"
    line_start = text.rfind("\n", 0, start) + 1
    if not text[line_start:start].strip():
        start = line_start
        while start > 0:
            previous = text.rfind("\n", 0, start - 1) + 1
            line = text[previous : start - 1].strip()
            if line.startswith(comment) or (line.startswith("/*") and line.endswith("*/")):
                start = previous
            else:
                break
    line_end = text.find("\n", end)
    if line_end >= 0 and not text[end:line_end].strip():
        end = line_end + 1
        blank_before = start >= 2 and text[start - 2 : start] == "\n\n"
        if blank_before:
            # Drop the blank lines after it, so the gap it leaves stays the same size.
            while text[end : end + 1] == "\n":
                end += 1
    return start, end


def _indent(text: str, index: int) -> str:
    line_start = text.rfind("\n", 0, index) + 1
    prefix = text[line_start:index]
    return prefix if not prefix.strip() else ""


def count_tests(path: Path) -> int:
    return len(tests_in_text(path.read_text(encoding="utf-8"), path.suffix))
