"""Find individual test cases, and the source functions they use.

This is what makes ``path::function`` precise: instead of running whole test
files that mention a function, testweave runs only the test cases whose body
uses it. The parsing is deliberately lightweight (no Node or JVM needed):
Python uses :mod:`ast`; JavaScript/TypeScript and Java use a small scanner that
understands strings, comments and brace nesting.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass(frozen=True)
class TestBlock:
    __test__ = False

    name: str  # JS: title path joined by " "; Java: method; Python: node id part
    body: str
    line: int
    owner: Optional[str] = None  # Java/Python class
    start: int = 0  # character span of the whole test, decorators included
    end: int = 0


def uses(text: str, identifier: str) -> bool:
    return re.search(rf"(?<![\w$]){re.escape(identifier)}(?![\w$])", text) is not None


# -- shared scanner -----------------------------------------------------------


def _skip_string(text: str, i: int) -> int:
    """Index after the string literal starting at ``i``."""
    quote = text[i]
    i += 1
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if quote == "`" and text.startswith("${", i):
            i = _match_brace(text, i + 1) + 1
            continue
        if c == quote:
            return i + 1
        if c == "\n" and quote != "`" and quote != '"""':
            return i + 1
        i += 1
    return i


def _match_brace(text: str, i: int, open_c: str = "{", close_c: str = "}") -> int:
    """Index of the bracket closing the one at ``i`` (or end of text)."""
    depth = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c in "'\"`":
            i = _skip_string(text, i)
            continue
        if text.startswith("//", i):
            end = text.find("\n", i)
            i = n if end < 0 else end
            continue
        if text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end < 0 else end + 2
            continue
        if c == open_c:
            depth += 1
        elif c == close_c:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return n - 1


def _line(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def _strip_comments(text: str) -> str:
    """Blank out comments (keeping offsets) so commented-out calls don't count."""
    out = list(text)
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in "'\"`":
            i = _skip_string(text, i)
            continue
        if text.startswith("//", i):
            end = text.find("\n", i)
            end = n if end < 0 else end
            out[i:end] = " " * (end - i)
            i = end
            continue
        if text.startswith("/*", i):
            end = text.find("*/", i + 2)
            end = n if end < 0 else end + 2
            out[i:end] = [ch if ch == "\n" else " " for ch in text[i:end]]
            i = end
            continue
        i += 1
    return "".join(out)


# -- JavaScript / TypeScript --------------------------------------------------

_JS_BLOCK = re.compile(
    r"(?<![\w$.])(describe|context|suite|it|test|specify)"
    r"((?:\.(?:only|skip|concurrent|sequential|todo|fails|each|skipIf|runIf))*)\s*"
)


def _js_title(text: str, i: int) -> tuple[Optional[str], int]:
    """Title string literal at ``i`` (after optional whitespace)."""
    while i < len(text) and text[i].isspace():
        i += 1
    if i >= len(text) or text[i] not in "'\"`":
        return None, i
    end = _skip_string(text, i)
    raw = text[i + 1 : end - 1]
    return raw.replace("\\'", "'").replace('\\"', '"'), end


def js_tests(text: str) -> list[TestBlock]:
    """``it``/``test`` blocks with their ``describe`` ancestry."""
    code = _strip_comments(text)
    blocks: list[TestBlock] = []
    # (title, end index) of enclosing describe blocks
    stack: list[tuple[str, int]] = []
    for match in _JS_BLOCK.finditer(code):
        start = match.start()
        while stack and stack[-1][1] < start:
            stack.pop()
        kind, modifiers = match.group(1), match.group(2)
        i = match.end()
        if ".each" in modifiers:
            # test.each(table)("title", fn): skip the table
            if i < len(code) and code[i] in "([":
                i = _match_brace(code, i, code[i], ")" if code[i] == "(" else "]") + 1
            elif i < len(code) and code[i] == "`":
                i = _skip_string(code, i)
            while i < len(code) and code[i].isspace():
                i += 1
        if i >= len(code) or code[i] != "(":
            continue
        title, after = _js_title(code, i + 1)
        if title is None:
            continue
        end = _match_brace(code, i, "(", ")")
        if kind in ("describe", "context", "suite"):
            stack.append((title, end))
            continue
        path = [t for t, _ in stack] + [title]
        stop = end + 1
        while stop < len(code) and code[stop] in " \t":
            stop += 1
        if stop < len(code) and code[stop] == ";":
            stop += 1
        blocks.append(TestBlock(" ".join(path), code[after:end], _line(code, start), None, start, stop))
    return blocks


# -- Java / Kotlin ------------------------------------------------------------

_JAVA_TEST = re.compile(
    r"@(?:Test|ParameterizedTest|RepeatedTest|TestFactory|TestTemplate)\b(?:\([^)]*\))?"
    r"(?:\s*@[\w.]+(?:\([^)]*\))?)*\s*"  # more annotations, with arguments
    r"(?:(?:public|protected|private|static|final|suspend|internal|open|override)\s+)*"
    r"(?:fun\s+`?([^`(]+)`?|(?:void|[\w<>\[\],.?]+)\s+(\w+))\s*\(",
)


def java_tests(text: str) -> list[TestBlock]:
    code = _strip_comments(text)
    blocks = []
    for match in _JAVA_TEST.finditer(code):
        name = (match.group(1) or match.group(2) or "").strip()
        brace = code.find("{", match.end())
        if not name or brace < 0:
            continue
        end = _match_brace(code, brace)
        blocks.append(
            TestBlock(name, code[brace:end], _line(code, match.start()), None, match.start(), end + 1)
        )
    return blocks


# -- Python -------------------------------------------------------------------


def python_tests(text: str) -> list[TestBlock]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    lines = text.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    blocks = []

    def block(node: ast.FunctionDef | ast.AsyncFunctionDef, owner: Optional[str]) -> TestBlock:
        first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
        last = getattr(node, "end_lineno", None) or node.lineno
        start, end = offsets[first - 1], offsets[min(last, len(lines))]
        body = "".join(lines[node.lineno - 1 : last])
        return TestBlock(node.name, body, node.lineno, owner, start, end)

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
            blocks.append(block(node, None))
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name.startswith("test"):
                    blocks.append(block(item, node.name))
    return blocks


def tests_in(path: Path) -> list[TestBlock]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return tests_in_text(text, path.suffix)


def tests_in_text(text: str, suffix: str) -> list[TestBlock]:
    if suffix == ".py":
        return python_tests(text)
    if suffix in (".java", ".kt", ".groovy", ".scala"):
        return java_tests(text)
    return js_tests(text)


def tests_using(path: Path, identifier: str) -> list[TestBlock]:
    return [block for block in tests_in(path) if uses(block.body, identifier)]


# -- source functions ---------------------------------------------------------

_JS_FUNC = (
    r"(?:function\s*\*?\s*{n}\s*\(|(?:const|let|var)\s+{n}\s*=|(?<![\w$.]){n}\s*\([^)]*\)\s*\{{|"
    r"(?<![\w$.]){n}\s*[:=]\s*(?:async\s*)?(?:function|\())"
)
_JAVA_METHOD = r"(?<![\w$.]){n}\s*\([^;{{)]*\)\s*(?:throws[\w\s,.]+)?\{{"


def defines(path: Path, name: str) -> bool:
    """Whether ``path`` defines a function/method called ``name``."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    escaped = re.escape(name)
    if path.suffix == ".py":
        return re.search(rf"^\s*(?:async\s+)?def\s+{escaped}\s*\(", text, re.MULTILINE) is not None
    if path.suffix in (".java", ".kt", ".groovy", ".scala"):
        return (
            re.search(_JAVA_METHOD.format(n=escaped), text) is not None
            or re.search(rf"\bfun\s+{escaped}\s*\(", text) is not None
        )
    return re.search(_JS_FUNC.format(n=escaped), text) is not None


_JAVA_DECLARATION = re.compile(
    r"^[ \t]*(?:(?:public|protected|private|static|final|synchronized|abstract|native|default)[ \t]+)*"
    r"(?:<[^>\n]+>[ \t]+)?[\w.$]+(?:<[^>\n]*>)?(?:\[\])*[ \t]+(\w+)[ \t]*\(",
    re.MULTILINE,
)


def functions_in(path: Path) -> list[str]:
    """Names of top-level functions / public methods in a source file."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    if path.suffix == ".py":
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return []
        names = []
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
                names.append(node.name)
            elif isinstance(node, ast.ClassDef):
                names += [
                    item.name
                    for item in node.body
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and (not item.name.startswith("_") or item.name == "__init__")
                ]
        return names
    if path.suffix in (".java", ".kt"):
        # One declaration per line, anchored at the line start: linear time even on
        # very large files (a free-floating pattern backtracks catastrophically).
        found = _JAVA_DECLARATION.findall(_strip_comments(text))
        found += re.findall(r"\bfun\s+(\w+)\s*\(", text)
        return [n for n in dict.fromkeys(found) if n not in ("if", "for", "while", "switch", "catch")]
    code = _strip_comments(text)
    found = re.findall(r"export\s+(?:default\s+)?(?:async\s+)?function\s*\*?\s*(\w+)", code)
    found += re.findall(r"export\s+(?:const|let|var)\s+(\w+)\s*=", code)
    found += re.findall(r"^(?:async\s+)?function\s*\*?\s*(\w+)", code, re.MULTILINE)
    found += re.findall(
        r"^(?:const|let)\s+(\w+)\s*=\s*(?:async\s*)?(?:\([^)]*\)|\w+)\s*=>", code, re.MULTILINE
    )
    return list(dict.fromkeys(found))
