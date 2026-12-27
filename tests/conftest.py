from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures" / "projects"
FAKE_MODEL = Path(__file__).parent / "support" / "fake_model.py"


@pytest.fixture
def projects(tmp_path: Path) -> Path:
    """A writable copy of the sample repository (node_modules excluded)."""
    target = tmp_path / "repo"
    shutil.copytree(
        FIXTURES,
        target,
        ignore=shutil.ignore_patterns("node_modules", "target", "build", "__pycache__", ".pytest_cache"),
    )
    return target


@pytest.fixture
def fake_model(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    """Returns a function that sets the canned replies of the stand-in model."""
    directory = tmp_path / "model"
    directory.mkdir()
    monkeypatch.setenv("TESTWEAVE_GENERATE_COMMAND", f'"{sys.executable}" "{FAKE_MODEL}" "{directory}"')

    def replies(*texts: str) -> Path:
        for index, text in enumerate(texts, 1):
            (directory / f"reply{index}.txt").write_text(text, encoding="utf-8")
        return directory

    return replies


def have(*tools: str) -> bool:
    return all(shutil.which(tool) for tool in tools)
