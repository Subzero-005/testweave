from __future__ import annotations

import io
from pathlib import Path
from typing import Any, Optional

import pytest

from testweave import plugins
from testweave.adapters import Adapter, adapters
from testweave.detect import detect_projects
from testweave.models import Project, RunReport, Selection, TestCase
from testweave.report import reporters


class GoAdapter(Adapter):
    runner = "go"

    @classmethod
    def detect(cls, directory: Path, files: set[str], root: Path) -> Optional[Project]:
        return Project(directory, "go", "go", directory.name) if "go.mod" in files else None

    def is_test_file(self, path: Path) -> bool:
        return path.name.endswith("_test.go")

    def command(self, selection: Selection, report: Path) -> list[str]:
        return ["go", "test"]

    def parse(self, report: Path, started: float) -> list[TestCase]:
        return []


class EntryPoint:
    def __init__(self, name: str, value: Any) -> None:
        self.name, self.value = name, value

    def load(self) -> Any:
        if isinstance(self.value, Exception):
            raise self.value
        return self.value


@pytest.fixture
def installed(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    registry: dict[str, list[EntryPoint]] = {}
    monkeypatch.setattr(plugins, "_entry_points", lambda group: registry.get(group, []))
    return registry


def test_plugin_adapter_detects_projects(installed, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    installed["testweave.adapters"] = [EntryPoint("go", GoAdapter)]
    (tmp_path / "svc").mkdir()
    (tmp_path / "svc" / "go.mod").write_text("module svc\n")
    assert [(p.runner, p.name) for p in detect_projects(tmp_path)] == [("go", "svc")]
    assert adapters()["go"] is GoAdapter


def test_plugin_reporter(installed) -> None:  # type: ignore[no-untyped-def]
    installed["testweave.reporters"] = [EntryPoint("short", lambda report: "ok\n")]
    assert reporters()["short"](RunReport([], 0.0)) == "ok\n"


def test_broken_plugin_is_skipped(installed, capsys: pytest.CaptureFixture[str]) -> None:  # type: ignore[no-untyped-def]
    installed["testweave.reporters"] = [EntryPoint("bad", ImportError("no module x"))]
    assert "bad" not in reporters()
    assert "skipping plugin 'bad'" in capsys.readouterr().err


def test_changed_mode(projects: Path, capsys, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import subprocess

    from testweave.cli import main

    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=projects, check=True, capture_output=True)

    git("init", "-q", "-b", "main")
    git("add", "-A")
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init")
    git("checkout", "-qb", "feature")
    source = projects / "python-pytest/src/shop/pricing.py"
    source.write_text(source.read_text() + "\n# touched\n")
    monkeypatch.chdir(projects)
    assert main(["test", "--changed"]) == 0
    captured = capsys.readouterr()
    out = captured.out
    assert "skipped (no changes): java-maven, node-jest, react-vitest" in captured.err
    assert "python-pytest (pytest)" in out and "node-jest" not in out
    git("stash", "-q")
    assert main(["test", "--changed"]) == 5
    assert (
        "skipped (no changes): java-maven, node-jest, react-vitest" in capsys.readouterr().err
    )
    _ = io
