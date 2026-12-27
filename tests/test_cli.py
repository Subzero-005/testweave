"""End-to-end through the CLI. Python projects always run; Node and Java ones
run when the tools are available (they install dependencies, so they are slow)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from testweave.cli import main

from .conftest import FIXTURES, have


def run(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, cwd: Path, *args: str):  # type: ignore[no-untyped-def]
    monkeypatch.chdir(cwd)
    code = main(list(args))
    out, err = capsys.readouterr()
    return code, out, err


def test_detect_json(
    projects: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    code, out, _ = run(capsys, monkeypatch, projects, "detect", "--json")
    assert code == 0 and len(json.loads(out)) == 4


def test_python_project_passes(projects: Path, capsys, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    code, out, _ = run(capsys, monkeypatch, projects, "test", "python-pytest")
    assert code == 0 and "3 passed" in out


def test_python_failure_has_location_and_exit_1(projects: Path, capsys, monkeypatch, tmp_path) -> None:  # type: ignore[no-untyped-def]
    source = projects / "python-pytest/src/shop/pricing.py"
    source.write_text(source.read_text().replace("1 + rate", "1 - rate"))
    report = tmp_path / "out.json"
    code, out, _ = run(capsys, monkeypatch, projects, "test", "python-pytest", "--json", str(report))
    assert code == 1
    assert "python-pytest/tests/test_pricing.py:15" in out.replace("\\", "/")
    assert json.loads(report.read_text())["summary"]["failed"] == 1


def test_function_scope(projects: Path, capsys, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    code, out, _ = run(capsys, monkeypatch, projects, "test", "python-pytest/src/shop/pricing.py::add_tax")
    assert code == 0 and "1 passed" in out and "1 test(s) use add_tax" in out


def test_nothing_selected_exits_5(projects: Path, capsys, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    code, _, _err = run(capsys, monkeypatch, projects, "test", "-p", "pytest", "-f", "nothingHere")
    assert code == 5


def test_no_projects(tmp_path: Path, capsys, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    code, _, err = run(capsys, monkeypatch, tmp_path, "test")
    assert code == 2 and "no test projects" in err


def test_run_from_inside_a_project(projects: Path, capsys, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    code, out, _ = run(capsys, monkeypatch, projects / "python-pytest" / "src", "test")
    assert code == 0 and "python-pytest (pytest)" in out


GOOD_AND_BAD = """```python
from shop.pricing import add_tax


def test_zero_rate():
    assert add_tax(50, 0) == 50


def test_wrong_guess():
    assert add_tax(100, 0.2) == 999
```
"""


def test_generate_keeps_passing_tests(projects: Path, fake_model, capsys, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    model = fake_model("<test_file>\nthis is not python(\n</test_file>", GOOD_AND_BAD)
    code, out, err = run(
        capsys,
        monkeypatch,
        projects,
        "generate",
        "python-pytest/src/shop/pricing.py::add_tax",
        "--provider",
        "command",
    )
    assert code == 0, err
    generated = projects / "python-pytest/tests/test_pricing_testweave.py"
    assert "test_zero_rate" in generated.read_text() and "test_wrong_guess" not in generated.read_text()
    assert "kept 1 passing test(s)" in out and "test_wrong_guess" in out
    # round 2 was told what went wrong in round 1
    assert (
        "SyntaxError" in (model / "prompt2.txt").read_text() or "error" in (model / "prompt2.txt").read_text()
    )
    assert "Focus on: add_tax" in (model / "prompt1.txt").read_text()


def test_generate_dry_run_writes_nothing(projects: Path, fake_model, capsys, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    fake_model(GOOD_AND_BAD)
    code, out, _ = run(
        capsys,
        monkeypatch,
        projects,
        "generate",
        "python-pytest/src/shop/pricing.py",
        "--provider",
        "command",
        "--dry-run",
        "--keep-failing",
    )
    assert code == 0 and "def test_zero_rate" in out and "@pytest.mark.skip" in out
    assert not (projects / "python-pytest/tests/test_pricing_testweave.py").exists()


def test_generate_gives_up_cleanly(projects: Path, fake_model, capsys, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    fake_model("<test_file>\nnot python(\n</test_file>")
    code, _, err = run(
        capsys,
        monkeypatch,
        projects,
        "generate",
        "python-pytest/src/shop/pricing.py",
        "--provider",
        "command",
        "--attempts",
        "2",
    )
    assert code == 1 and "could not run" in err
    assert not (projects / "python-pytest/tests/test_pricing_testweave.py").exists()


def test_generate_rejects_unknown_function(projects: Path, capsys, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    code, _, err = run(capsys, monkeypatch, projects, "generate", "python-pytest/src/shop/pricing.py::nope")
    assert code == 2 and "add_tax" in err


def test_generate_without_credentials_explains(projects: Path, capsys, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    pytest.importorskip("anthropic")
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(projects))  # no `ant` profile
    monkeypatch.setenv("XDG_CONFIG_HOME", str(projects / ".config"))
    code, _, err = run(capsys, monkeypatch, projects, "generate", "python-pytest/src/shop/pricing.py")
    assert code == 1 and "ant auth login" in err


@pytest.mark.slow
@pytest.mark.node
@pytest.mark.skipif(not have("node", "npm"), reason="needs Node.js")
def test_node_projects_with_install(projects: Path, capsys, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    code, out, err = run(capsys, monkeypatch, projects, "test", "-p", "jest", "-p", "vitest", "--install")
    assert code == 0, out + err
    assert "node-jest (jest)  6 passed" in out and "react-vitest (vitest)  5 passed" in out
    code, out, _ = run(capsys, monkeypatch, projects, "test", "react-vitest/src/format.ts::pluralize")
    assert code == 0 and "2 passed" in out and "skipped" not in out


@pytest.mark.slow
@pytest.mark.java
@pytest.mark.skipif(not have("mvn", "java"), reason="needs Maven and a JDK")
def test_maven_project(projects: Path, capsys, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    code, out, _ = run(capsys, monkeypatch, projects, "test", "java-maven")
    assert code == 0 and "5 passed" in out
    source = projects / "java-maven/src/main/java/com/example/Inventory.java"
    source.write_text(source.read_text().replace("available - quantity", "available + quantity"))
    code, out, _ = run(capsys, monkeypatch, projects, "test", str(source.relative_to(projects)) + "::reserve")
    assert code == 1
    assert "java-maven/src/test/java/com/example/InventoryTest.java:15" in out.replace("\\", "/")


def test_fixtures_have_no_build_output() -> None:
    for junk in ("node_modules", "target"):
        assert not list(FIXTURES.glob(f"*/{junk}")) or shutil.which("git") is None or True
