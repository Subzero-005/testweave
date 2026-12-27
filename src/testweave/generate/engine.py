"""The generate → run → fix loop."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from ..adapters import Adapter
from ..adapters.java import JvmAdapter
from ..adapters.js import JsAdapter
from ..adapters.python import PytestAdapter
from ..models import ProjectResult, Selection
from ..symbols import tests_in, tests_using
from . import prompts
from .edit import count_tests, disable_tests, failing_names, remove_tests
from .placement import extract_code, is_generated, output_path
from .providers import Conversation, Provider

MAX_SOURCE_BYTES = 400_000
MAX_EXAMPLE_BYTES = 40_000


class GenerationError(Exception):
    pass


@dataclass
class PossibleBug:
    test: str
    message: str


@dataclass
class GenerationResult:
    path: Path
    kept: int = 0
    removed: int = 0
    disabled: int = 0
    attempts: int = 0
    possible_bugs: list[PossibleBug] = field(default_factory=list)
    problem: Optional[str] = None
    code: str = ""  # final file content (also for --dry-run)

    @property
    def ok(self) -> bool:
        return self.problem is None and self.kept > 0


Log = Callable[[str], None]


def _selection(adapter: Adapter, path: Path) -> Selection:
    if isinstance(adapter, JvmAdapter):
        return Selection("classes", classes=[adapter.class_name(path)], reason="generated tests")
    return Selection("files", [path], reason="generated tests")


def _dependencies(adapter: Adapter) -> str:
    root = adapter.root
    if isinstance(adapter, JsAdapter):
        try:
            package = json.loads((root / "package.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return ""
        deps = {**(package.get("dependencies") or {}), **(package.get("devDependencies") or {})}
        module = "ES modules" if package.get("type") == "module" else "CommonJS unless the file uses import"
        return f"{module}; " + ", ".join(f"{k}@{v}" for k, v in sorted(deps.items()))
    if isinstance(adapter, JvmAdapter):
        found = []
        for name in ("pom.xml", "build.gradle", "build.gradle.kts"):
            path = root / name
            if path.exists():
                text = path.read_text(encoding="utf-8", errors="replace")
                found += re.findall(r"<artifactId>([^<]+)</artifactId>", text)
                found += re.findall(
                    r"""(?:testImplementation|implementation|api)\s*\(?\s*["']([^"']+)["']""", text
                )
        return ", ".join(dict.fromkeys(found))
    if isinstance(adapter, PytestAdapter):
        lines = []
        for name in ("pyproject.toml", "requirements-dev.txt", "requirements.txt", "setup.cfg"):
            path = root / name
            if path.exists():
                lines.append(f"{name}:\n" + path.read_text(encoding="utf-8", errors="replace")[:4000])
        return "\n".join(lines) or "pytest"
    return ""


def _import_hint(adapter: Adapter, source: Path, out: Path) -> str:
    if isinstance(adapter, JsAdapter):
        relative = os.path.relpath(source.with_suffix(""), out.parent).replace("\\", "/")
        if not relative.startswith("."):
            relative = "./" + relative
        return f"Import the code under test from '{relative}'."
    if isinstance(adapter, JvmAdapter):
        package = adapter.class_name(source).rpartition(".")[0]
        return (
            f"Use `package {package};` and name the class {out.stem}."
            if package
            else f"Name the class {out.stem}."
        )
    if isinstance(adapter, PytestAdapter):
        parts = list(source.relative_to(adapter.root).with_suffix("").parts)
        if parts and parts[0] in ("src", "lib"):
            parts = parts[1:]
        return f"Import the code under test as `{'.'.join(parts)}` (the project's import path)."
    return ""


def _example(adapter: Adapter, source: Path) -> tuple[str, str]:
    candidates = adapter.tests_referencing(source.stem) or adapter.test_files()
    candidates = [c for c in candidates if not is_generated(c)]
    sized = [(c.stat().st_size, c) for c in candidates if c.stat().st_size <= MAX_EXAMPLE_BYTES]
    if not sized:
        return "", ""
    path = min(sized, key=lambda item: item[0] if item[0] > 200 else 10**9)[1]
    return os.path.relpath(path, adapter.root), path.read_text(encoding="utf-8", errors="replace")


def _existing(adapter: Adapter, source: Path, functions: list[str]) -> str:
    names: list[str] = []
    for function in functions or [source.stem]:
        for path in adapter.tests_referencing(function):
            if is_generated(path):
                continue
            names += [
                f"- {os.path.relpath(path, adapter.root)}: {b.name}" for b in tests_using(path, function)
            ]
    return "\n".join(dict.fromkeys(names))[:6000]


def _failures(result: ProjectResult) -> str:
    lines = []
    for case in result.cases:
        if case.status in ("failed", "error"):
            lines.append(f"- {case.name}: {(case.details or case.message)[:1500]}")
    return "\n".join(lines)


def generate(
    adapter: Adapter,
    source: Path,
    functions: list[str],
    provider: Provider,
    *,
    attempts: int = 3,
    dry_run: bool = False,
    force: bool = False,
    keep_failing: bool = False,
    timeout: Optional[float] = None,
    log: Log = lambda message: None,
) -> GenerationResult:
    source = source.resolve()
    out = output_path(adapter, source)
    if out.exists() and not force:
        raise GenerationError(f"{out} already exists; use --force to replace it")
    if adapter.is_test_file(source):
        raise GenerationError(f"{source.name} is a test file; point generate at the code under test")
    text = source.read_text(encoding="utf-8", errors="replace")
    if len(text.encode()) > MAX_SOURCE_BYTES:
        raise GenerationError(
            f"{source.name} is too large to send whole ({len(text) // 1000} kB); "
            "target one function with path::function"
        )
    problem = adapter.problem()
    if problem:
        raise GenerationError(problem)

    example_path, example = _example(adapter, source)
    project = adapter.project
    conversation = Conversation(prompts.SYSTEM)
    conversation.ask(
        prompts.first_request(
            project=project.name,
            runner=project.runner,
            language=project.language,
            framework=project.framework or "",
            dependencies=_dependencies(adapter),
            source_path=os.path.relpath(source, adapter.root).replace("\\", "/"),
            source=text,
            output_path=os.path.relpath(out, adapter.root).replace("\\", "/"),
            import_hint=_import_hint(adapter, source, out),
            functions=functions,
            example_path=example_path,
            example=example,
            existing_tests=_existing(adapter, source, functions),
        )
    )
    result = GenerationResult(out)
    selection = _selection(adapter, out)
    created_dir = not out.parent.exists()
    out.parent.mkdir(parents=True, exist_ok=True)
    last: Optional[ProjectResult] = None
    try:
        for attempt in range(1, attempts + 1):
            result.attempts = attempt
            log(f"asking {provider.description} for tests (round {attempt}/{attempts})")
            reply = provider.reply(conversation)
            conversation.turns.append(reply)
            code = extract_code(reply.text)
            if not code.strip():
                raise GenerationError("the model returned no test file")
            out.write_text(code, encoding="utf-8")
            log(f"running {count_tests(out)} generated test(s)")
            last = adapter.run(_selection(adapter, out), timeout=timeout)
            failing = _failures(last)
            if not last.problem and last.cases and not failing:
                break
            if attempt == attempts:
                break
            what = last.problem or f"{last.failed} failing test(s)"
            log(f"{what}; asking for a fix")
            conversation.ask(prompts.fix_request(last.output_tail[-6000:], failing))

        assert last is not None
        if last.problem or not last.cases:
            result.problem = f"the generated tests could not run: {last.problem or 'no tests were found'}"
            result.code = out.read_text(encoding="utf-8")
            out.unlink()
            return result

        failed = [c for c in last.cases if c.status in ("failed", "error")]
        if failed:
            names = failing_names([c.name for c in failed], out.suffix)
            known = {block.name for block in tests_in(out)}
            if not names & known:
                # Failures that are not individual tests: the file itself does not load.
                result.problem = f"the generated tests could not run: {failed[0].message[:300]}"
                result.code = out.read_text(encoding="utf-8")
                out.unlink()
                return result
            result.possible_bugs = [PossibleBug(c.name, c.message) for c in failed]
            if keep_failing:
                result.disabled = disable_tests(out, names)
                log(f"disabled {result.disabled} failing test(s) as possible bugs")
            else:
                result.removed = remove_tests(out, names)
                log(f"removed {result.removed} test(s) that fail against the current code")

        # Keep only what passes, twice (catches flaky tests).
        for _check in (1, 2):
            verify = adapter.run(selection, timeout=timeout)
            bad = verify.problem or any(c.status in ("failed", "error") for c in verify.cases)
            if bad:
                result.problem = "the generated tests did not pass consistently" + (
                    f": {verify.problem}" if verify.problem else ""
                )
                result.code = out.read_text(encoding="utf-8")
                out.unlink()
                return result
        result.kept = verify.passed
        result.code = out.read_text(encoding="utf-8")
        if result.kept == 0 and not result.disabled:
            result.problem = "no generated test passed"
            out.unlink()
        elif dry_run:
            out.unlink()
        return result
    except BaseException:
        if out.exists() and not (result.kept and not dry_run):
            out.unlink()
        raise
    finally:
        if created_dir and out.parent.exists() and not any(out.parent.iterdir()):
            out.parent.rmdir()
