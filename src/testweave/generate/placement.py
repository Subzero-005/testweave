"""Where a generated test file goes, following each ecosystem's conventions."""

from __future__ import annotations

import re
from pathlib import Path

from ..adapters import Adapter
from ..adapters.java import JvmAdapter
from ..adapters.js import JsAdapter
from ..adapters.python import PytestAdapter

MARKER = "testweave"


def output_path(adapter: Adapter, source: Path) -> Path:
    root = adapter.root
    if isinstance(adapter, JsAdapter):
        # Next to the source: src/cart.ts -> src/cart.testweave.test.ts
        suffix = source.suffix
        if suffix in (".jsx", ".tsx") or not suffix:
            suffix = suffix or ".js"
        return source.with_name(f"{source.stem}.{MARKER}.test{suffix}")
    if isinstance(adapter, JvmAdapter):
        # src/main/java/com/x/Foo.java -> src/test/java/com/x/FooGeneratedTest.java
        parts = list(source.relative_to(root).parts)
        if "main" in parts:
            index = len(parts) - 1 - parts[::-1].index("main")
            parts[index] = "test"
        else:
            parts = ["src", "test", source.suffix.lstrip(".") or "java", source.name]
        target = root.joinpath(*parts)
        return target.with_name(f"{source.stem}GeneratedTest{source.suffix}")
    if isinstance(adapter, PytestAdapter):
        tests = next((root / d for d in ("tests", "test") if (root / d).is_dir()), root / "tests")
        return tests / f"test_{source.stem}_{MARKER}.py"
    # Unknown adapter (plugin): next to the source with a test-like name.
    return source.with_name(f"{source.stem}_{MARKER}_test{source.suffix}")


def java_class_name(path: Path) -> str:
    return path.stem


def is_generated(path: Path) -> bool:
    return MARKER in path.name or path.stem.endswith("GeneratedTest")


_FENCE = re.compile(r"```[\w+-]*\n(.*?)```", re.DOTALL)
_TAGGED = re.compile(r"<test_file>\s*(.*?)\s*</test_file>", re.DOTALL)


def extract_code(reply: str) -> str:
    """The test file from a model reply: <test_file> tags, else the largest code fence."""
    tagged = _TAGGED.search(reply)
    text = tagged.group(1) if tagged else reply
    fences = _FENCE.findall(text)
    if fences:
        text = max(fences, key=len)
    elif not tagged:
        text = reply
    return text.strip("\n") + "\n"
