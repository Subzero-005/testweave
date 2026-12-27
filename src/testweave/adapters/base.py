"""Common adapter interface and process handling."""

from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import IO, ClassVar, Optional

from ..detect import IGNORED_DIRS
from ..models import Project, ProjectResult, Selection, TestCase
from ..symbols import TestBlock, defines, tests_using, uses

_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def strip_ansi(text: str) -> str:
    return _ANSI.sub("", text)


class Adapter(ABC):
    """Runs one kind of project and normalizes its results."""

    runner: str = ""
    #: Environment for every run: no watch mode, no colour codes in reports.
    base_env: ClassVar[dict[str, str]] = {"CI": "true", "FORCE_COLOR": "0", "NO_COLOR": "1"}

    def __init__(self, project: Project) -> None:
        self.project = project
        self.root = project.root

    @classmethod
    def detect(cls, directory: Path, files: set[str], root: Path) -> Optional[Project]:
        """Plugin hook: return a Project if ``directory`` is one this adapter runs.

        Built-in runners are detected by :func:`testweave.detect.detect_projects`;
        plugin adapters override this to add new project kinds.
        """
        return None

    # -- discovery -------------------------------------------------------
    @abstractmethod
    def is_test_file(self, path: Path) -> bool: ...

    def test_files(self) -> list[Path]:
        """Every test file of the project."""
        found = []
        for current, dirs, files in os.walk(self.root):
            dirs[:] = [d for d in dirs if d not in IGNORED_DIRS and not d.startswith(".")]
            for name in files:
                path = Path(current) / name
                if self.is_test_file(path):
                    found.append(path)
        return sorted(found)

    def tests_referencing(self, identifier: str) -> list[Path]:
        """Test files that mention ``identifier`` as a whole word."""
        word = re.compile(rf"(?<![\w$]){re.escape(identifier)}(?![\w$])")
        hits = []
        for path in self.test_files():
            try:
                if word.search(path.read_text(encoding="utf-8", errors="replace")):
                    hits.append(path)
            except OSError:
                continue
        return hits

    def select_for_source(self, source: Path) -> Selection:
        """Tests related to a source file. Default: test files that mention its name."""
        stem = source.stem
        files = self.tests_referencing(stem)
        return Selection("files", files, reason=f"{len(files)} test file(s) reference {stem}")

    def select_for_function(self, source: Optional[Path], function: str) -> Selection:
        """Test cases whose body uses ``function``.

        Test files that mention the function but no single test body does (it
        is reached through a helper or fixture) are run whole.
        """
        files = self.tests_referencing(function)
        if not files and source is not None and not self.is_test_file(source) and defines(source, function):
            # An internal helper no test calls by name: the tests of its file reach it.
            selection = self.select_for_source(source)
            selection.reason = f"no test names {function}; {selection.reason}"
            return selection
        if source is not None and not self.is_test_file(source):
            # Same-named functions in other modules: prefer tests that also
            # mention the source module.
            same_module = [f for f in files if uses_text(f, source.stem)]
            files = same_module or files
        whole: list[Path] = []
        cases: list[tuple[Path, TestBlock]] = []
        for path in files:
            blocks = tests_using(path, function)
            if blocks:
                cases += [(path, block) for block in blocks]
            else:
                whole.append(path)
        selection = self.selection_for_cases(cases, whole)
        if whole or not cases:
            selection.reason = f"{len(files)} test file(s) use {function}"
        else:
            selection.reason = f"{len(cases)} test(s) use {function}"
        return selection

    def selection_for_cases(self, cases: list[tuple[Path, TestBlock]], whole: list[Path]) -> Selection:
        """Selection for individual test cases (``cases``) plus whole files."""
        paths = list(dict.fromkeys([p for p, _ in cases] + whole))
        tests = [] if whole else list(dict.fromkeys(block.name for _, block in cases))
        return Selection("files", paths, tests=tests)

    # -- running -----------------------------------------------------------
    def problem(self) -> Optional[str]:
        """Why the runner can't run here (e.g. dependencies not installed), or None."""
        return None

    @abstractmethod
    def command(self, selection: Selection, report: Path) -> list[str]: ...

    @abstractmethod
    def parse(self, report: Path, started: float) -> list[TestCase]: ...

    def install_command(self) -> Optional[list[str]]:
        """Command that installs the project's dependencies, if testweave may run it."""
        return None

    def run(
        self,
        selection: Selection,
        *,
        timeout: Optional[float] = None,
        stream: Optional[IO[str]] = None,
    ) -> ProjectResult:
        started_clock = time.perf_counter()
        if selection.empty:
            return ProjectResult(
                self.project,
                selection,
                [],
                None,
                0.0,
                skipped_reason=selection.reason or "no matching tests",
            )
        problem = self.problem()
        if problem:
            return ProjectResult(self.project, selection, [], None, 0.0, problem=problem)
        with tempfile.TemporaryDirectory(prefix="testweave-") as tmp:
            report = Path(tmp) / f"report-{self.runner}"
            cmd = self.command(selection, report)
            started = time.time()
            exit_code, output = execute(cmd, self.root, {**self.base_env}, timeout, stream)
            duration = time.perf_counter() - started_clock
            result = ProjectResult(
                self.project,
                selection,
                cmd,
                exit_code,
                duration,
                output_tail=tail(strip_ansi(output)),
            )
            if exit_code is None:
                result.problem = f"timed out after {timeout:.0f}s"
                return result
            try:
                result.cases = self.parse(report, started)
            except Exception as exc:  # malformed report
                result.problem = f"could not read the {self.runner} report: {exc}"
                return result
        if exit_code != 0 and not result.cases:
            result.problem = self.explain_failure(output)
        elif exit_code != 0 and result.failed == 0:
            # Tests passed but the run still failed: a module that did not build,
            # a coverage threshold, a crashed worker... Keep the counts, say why.
            result.problem = self.explain_failure(output)
        return result

    def explain_failure(self, output: str) -> str:
        """Message for a non-zero exit that produced no test results (build error...)."""
        return f"{self.runner} exited with an error before reporting any tests"


def uses_text(path: Path, identifier: str) -> bool:
    try:
        return uses(path.read_text(encoding="utf-8", errors="replace"), identifier)
    except OSError:
        return False


def tail(text: str, lines: int = 60) -> str:
    return "\n".join(text.rstrip().splitlines()[-lines:])


def which(name: str, root: Path) -> Optional[str]:
    """Executable from ``root/node_modules/.bin`` (walking up), else from PATH."""
    for directory in (root, *root.parents):
        # On Windows the extensionless file is a shell script; run the .cmd shim.
        for suffix in (".cmd", ".exe") if os.name == "nt" else ("",):
            candidate = directory / "node_modules" / ".bin" / f"{name}{suffix}"
            if candidate.exists():
                return str(candidate)
    return shutil.which(name)


def execute(
    cmd: list[str],
    cwd: Path,
    env: dict[str, str],
    timeout: Optional[float],
    stream: Optional[IO[str]],
) -> tuple[Optional[int], str]:
    """Run ``cmd``; returns (exit code or None on timeout, combined output)."""
    full_env = {**os.environ, **env}
    if os.sep not in cmd[0] and "/" not in cmd[0]:
        # npm, mvn, pnpm ... are .cmd files on Windows: resolve them through PATHEXT.
        cmd = [shutil.which(cmd[0]) or cmd[0], *cmd[1:]]
    try:
        process = subprocess.Popen(
            cmd,
            cwd=cwd,
            env=full_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            start_new_session=os.name != "nt",
        )
    except OSError as exc:
        return 127, f"could not start {cmd[0]}: {exc}"
    chunks: list[str] = []
    assert process.stdout is not None
    reader = threading.Thread(target=_pump, args=(process.stdout, chunks, stream), daemon=True)
    reader.start()
    try:
        code: Optional[int] = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill(process)
        code = None
    reader.join(timeout=5)
    return code, "".join(chunks)


def _pump(handle: IO[str], chunks: list[str], stream: Optional[IO[str]]) -> None:
    for line in iter(handle.readline, ""):
        chunks.append(line)
        if stream is not None:
            stream.write(line)
            stream.flush()


def _kill(process: subprocess.Popen[str]) -> None:
    """Stop the runner and, on POSIX, the processes it started (JVMs, workers)."""
    try:
        if os.name != "nt":
            os.killpg(process.pid, signal.SIGKILL)
        else:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                capture_output=True,
                check=False,
            )
    except (OSError, ProcessLookupError):
        process.kill()
    process.wait()


def python_for(root: Path) -> str:
    """The project's own virtualenv interpreter if it has one, else this interpreter."""
    for name in (".venv", "venv", "env"):
        for candidate in (root / name / "bin" / "python", root / name / "Scripts" / "python.exe"):
            if candidate.exists():
                return str(candidate)
    return sys.executable
