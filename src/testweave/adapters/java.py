"""Maven and Gradle projects (JUnit 4/5, TestNG via JUnit XML reports)."""

from __future__ import annotations

import contextlib
import os
import re
import shutil
from pathlib import Path
from typing import Any, Optional

from ..models import ProjectResult, Selection, TestCase
from ..symbols import TestBlock
from .base import Adapter, strip_ansi
from .junit import collect_reports, parse_junit_xml, snapshot

_JAVA_EXT = (".java", ".kt", ".groovy", ".scala")
_PACKAGE = re.compile(r"^\s*package\s+([\w.]+)", re.MULTILINE)


def _wrapper(root: Path, name: str) -> Optional[str]:
    script = f"{name}.cmd" if os.name == "nt" else name
    for directory in (root, *root.parents):
        candidate = directory / script
        if candidate.exists():
            return str(candidate)
    return None


class JvmAdapter(Adapter):
    report_globs: tuple[str, ...] = ()

    def is_test_file(self, path: Path) -> bool:
        if path.suffix not in _JAVA_EXT:
            return False
        parts = path.parts
        return "test" in parts and "src" in parts and not path.name.startswith("package-info")

    def class_name(self, path: Path) -> str:
        """Fully qualified class name of a test file."""
        try:
            match = _PACKAGE.search(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            match = None
        return f"{match.group(1)}.{path.stem}" if match else path.stem

    def select_for_source(self, source: Path) -> Selection:
        if self.is_test_file(source):
            return Selection(
                "classes", [source], classes=[self.class_name(source)], reason=f"test class {source.stem}"
            )
        files = self.tests_referencing(source.stem)
        return Selection(
            "classes",
            files,
            classes=[self.class_name(p) for p in files],
            reason=f"{len(files)} test class(es) reference {source.stem}",
        )

    def selection_for_cases(self, cases: list[tuple[Path, TestBlock]], whole: list[Path]) -> Selection:
        methods: dict[str, list[str]] = {}
        for path in whole:
            methods[self.class_name(path)] = []
        for path, block in cases:
            name = self.class_name(path)
            if name in methods and not methods[name] and path in whole:
                continue  # already running the whole class
            methods.setdefault(name, []).append(block.name)
        classes = [
            f"{name}#{'+'.join(dict.fromkeys(found))}" if found else name for name, found in methods.items()
        ]
        paths = list(dict.fromkeys([*whole, *(p for p, _ in cases)]))
        return Selection("classes", paths=paths, classes=classes)

    def run(self, selection: Selection, **kwargs: Any) -> ProjectResult:
        self._before = snapshot([self.root], self.report_globs)
        return super().run(selection, **kwargs)

    def parse(self, report: Path, started: float) -> list[TestCase]:
        cases: list[TestCase] = []
        before = getattr(self, "_before", {})
        for path in collect_reports([self.root], self.report_globs, before):
            cases.extend(parse_junit_xml(path, self.root))
        for case in cases:
            if case.file:
                case.file = self.resolve(case.file)
        return cases

    def resolve(self, file: str) -> str:
        """``com/example/FooTest.java`` (package path from a stack frame) to
        ``src/test/java/com/example/FooTest.java`` (path in the project)."""
        if (self.root / file).exists():
            return file
        if not hasattr(self, "_sources"):
            self._sources = [
                p.relative_to(self.root).as_posix()
                for p in self.root.glob("**/src/**/*")
                if p.suffix in _JAVA_EXT and "build" not in p.parts and "target" not in p.parts
            ]
        suffix = "/" + file.lstrip("/")
        matches = [s for s in self._sources if s.endswith(suffix) or s == file]
        test_matches = [m for m in matches if "/test/" in f"/{m}"]
        return (test_matches or matches or [file])[0]

    def explain_failure(self, output: str) -> str:
        text = strip_ansi(output)
        # javac via Maven: "[ERROR] /abs/Foo.java:[17,24] ';' expected"; Gradle: "Foo.java:17: error: ..."
        candidates = text.splitlines()
        candidates = [ln for ln in candidates if "[ERROR]" in ln] + [
            ln for ln in candidates if "[ERROR]" not in ln
        ]
        for line in candidates:
            if re.search(r"\.(java|kt):\[\d+,\d+\]|\.(java|kt):\d+: error:|^e: .*\.kt", line):
                cleaned = line.replace("[ERROR]", "").strip()
                with contextlib.suppress(ValueError):
                    cleaned = cleaned.replace(str(self.root) + os.sep, "")
                return f"compilation failed: {cleaned[:300]}"
        lines = text.splitlines()
        for index, line in enumerate(lines):
            if line.strip() == "* What went wrong:":
                reason = " ".join(
                    part.strip().lstrip("> ") for part in lines[index + 1 : index + 4] if part.strip()
                )
                return f"{self.runner} build failed: {reason[:300]}"
        for marker in ("COMPILATION ERROR", "Compilation failed", "error: ", "BUILD FAILURE", "FAILURE:"):
            for line in text.splitlines():
                if marker in line:
                    return f"{self.runner} build failed: {line.strip()[:300]}"
        return f"{self.runner} build failed before running tests"

    def modules(self, selection: Selection, marker: tuple[str, ...]) -> list[Path]:
        """Build modules (below the root) that hold the selected test files."""
        found: list[Path] = []
        for path in selection.paths:
            for directory in path.parents:
                if directory == self.root or self.root not in directory.parents:
                    break
                if any((directory / name).exists() for name in marker):
                    found.append(directory)
                    break
        return list(dict.fromkeys(found))


class MavenAdapter(JvmAdapter):
    runner = "maven"
    report_globs = ("**/target/surefire-reports/TEST-*.xml", "**/target/failsafe-reports/TEST-*.xml")

    def problem(self) -> Optional[str]:
        if not (_wrapper(self.root, "mvnw") or shutil.which("mvn")):
            return "Maven is not installed and the project has no ./mvnw wrapper"
        return None

    def command(self, selection: Selection, report: Path) -> list[str]:
        binary = _wrapper(self.root, "mvnw") or "mvn"
        cmd = [
            binary,
            "-B",
            "--fail-at-end",
            "test",
            "-DfailIfNoTests=false",
            "-Dsurefire.failIfNoSpecifiedTests=false",
        ]
        tests = list(selection.classes)
        if selection.pattern:
            tests = [f"{c.split('#')[0]}#*{selection.pattern}*" for c in tests] or [
                f"*#*{selection.pattern}*"
            ]
        if tests:
            cmd.append("-Dtest=" + ",".join(tests))
        modules = self.modules(selection, ("pom.xml",))
        if modules:
            # Only the modules with the selected tests, plus what they depend on.
            listed = ",".join(m.relative_to(self.root).as_posix() for m in modules)
            cmd[2:2] = ["-pl", listed, "-am"]
        return cmd


class GradleAdapter(JvmAdapter):
    runner = "gradle"
    report_globs = ("**/build/test-results/**/TEST-*.xml",)

    def problem(self) -> Optional[str]:
        if not (_wrapper(self.root, "gradlew") or shutil.which("gradle")):
            return "Gradle is not installed and the project has no ./gradlew wrapper"
        return None

    def command(self, selection: Selection, report: Path) -> list[str]:
        binary = _wrapper(self.root, "gradlew") or "gradle"
        # cleanTest makes Gradle re-run tests that are "up to date". With a filter,
        # run only the owning subprojects: elsewhere the filter matches nothing and
        # Gradle fails the task.
        modules = self.modules(selection, ("build.gradle", "build.gradle.kts"))
        prefixes = [":" + ":".join(m.relative_to(self.root).parts) + ":" for m in modules] or [""]
        tasks = [task for prefix in prefixes for task in (f"{prefix}cleanTest", f"{prefix}test")]
        cmd = [binary, *tasks, "--continue", "--console=plain"]
        filters: list[str] = []
        for item in selection.classes:
            name, _, methods = item.partition("#")
            filters += [f"{name}.{m}" for m in methods.split("+")] if methods else [name]
        if selection.pattern:
            classes = dict.fromkeys(item.partition("#")[0] for item in selection.classes)
            filters = [f"{name}.*{selection.pattern}*" for name in classes] or [f"*{selection.pattern}*"]
        for item in filters:
            cmd += ["--tests", item]
        return cmd
