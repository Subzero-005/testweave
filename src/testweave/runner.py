"""Run a plan: install dependencies if asked, run each project, collect results."""

from __future__ import annotations

import sys
import time
from concurrent.futures import ThreadPoolExecutor
from typing import IO, Callable, Optional

from .adapters import Adapter
from .adapters.base import execute
from .models import ProjectResult, RunReport, Selection
from .scope import Plan


def run_plan(
    plan: Plan,
    *,
    jobs: int = 1,
    timeout: Optional[float] = None,
    install: bool = False,
    stream: Optional[IO[str]] = None,
    progress: Optional[Callable[[str, Optional[ProjectResult]], None]] = None,
) -> RunReport:
    started = time.perf_counter()

    def one(item: tuple[Adapter, Selection]) -> ProjectResult:
        runner, selection = item
        if install and runner.problem() and runner.install_command():
            command = runner.install_command()
            assert command is not None
            if progress:
                progress(f"installing dependencies for {runner.project.name}", None)
            code, output = execute(command, runner.root, {}, timeout, stream)
            if code != 0:
                return ProjectResult(
                    runner.project,
                    selection,
                    command,
                    code,
                    0.0,
                    problem=f"`{' '.join(command)}` failed",
                    output_tail=output[-4000:],
                )
        result = runner.run(selection, timeout=timeout, stream=stream if jobs == 1 else None)
        if progress:
            progress("done", result)
        return result

    if jobs > 1 and len(plan.items) > 1:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            results = list(pool.map(one, plan.items))
    else:
        results = [one(item) for item in plan.items]
    return RunReport(results, time.perf_counter() - started)


def default_stream() -> IO[str]:
    return sys.stderr
