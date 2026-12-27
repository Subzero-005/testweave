from __future__ import annotations

import json
from pathlib import Path

from testweave.config import Config
from testweave.detect import detect_projects, discover, find_project, js_runner


def write(path: Path, text: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_finds_all_four_sample_projects(projects: Path) -> None:
    found = {p.name: p for p in detect_projects(projects)}
    assert {(p.runner, p.language) for p in found.values()} == {
        ("maven", "java"),
        ("jest", "javascript"),
        ("pytest", "python"),
        ("vitest", "typescript"),
    }
    assert found["react-vitest"].framework == "react"


def test_js_runner_preference(tmp_path: Path) -> None:
    assert js_runner(tmp_path, {"devDependencies": {"vitest": "1", "jest": "1"}}) == "vitest"
    assert js_runner(tmp_path, {"devDependencies": {"jest": "1"}}) == "jest"
    assert js_runner(tmp_path, {"dependencies": {"react-scripts": "5"}}) == "jest"
    assert js_runner(tmp_path, {"scripts": {"test": "mocha"}}) == "npm"
    assert js_runner(tmp_path, {"scripts": {"test": 'echo "Error: no test specified" && exit 1'}}) is None
    assert js_runner(tmp_path, {}) is None


def test_maven_modules_and_gradle_subprojects_are_one_project(tmp_path: Path) -> None:
    write(tmp_path / "api" / "pom.xml", "<project/>")
    write(tmp_path / "api" / "core" / "pom.xml", "<project/>")
    write(tmp_path / "android" / "settings.gradle.kts")
    write(tmp_path / "android" / "app" / "build.gradle.kts")
    runners = sorted((p.runner, p.root.name) for p in detect_projects(tmp_path))
    assert runners == [("gradle", "android"), ("maven", "api")]


def test_node_modules_and_build_output_are_ignored(tmp_path: Path) -> None:
    write(tmp_path / "package.json", json.dumps({"devDependencies": {"jest": "29"}}))
    write(tmp_path / "node_modules" / "dep" / "package.json", json.dumps({"devDependencies": {"jest": "29"}}))
    write(tmp_path / "target" / "pom.xml", "<project/>")
    assert [p.root for p in detect_projects(tmp_path)] == [tmp_path.resolve()]


def test_python_project_needs_tests(tmp_path: Path) -> None:
    write(tmp_path / "lib" / "pyproject.toml", "[project]\nname='x'\n")
    assert detect_projects(tmp_path) == []
    write(tmp_path / "lib" / "tests" / "test_x.py", "def test_x(): pass\n")
    assert [p.runner for p in detect_projects(tmp_path)] == ["pytest"]


def test_workspace_root_dropped_when_packages_are_listed(tmp_path: Path) -> None:
    write(tmp_path / "package.json", json.dumps({"workspaces": ["packages/*"], "scripts": {"test": "jest"}}))
    write(tmp_path / "packages" / "a" / "package.json", json.dumps({"devDependencies": {"jest": "29"}}))
    assert [p.root.name for p in detect_projects(tmp_path)] == ["a"]


def test_find_project_innermost(projects: Path) -> None:
    found = detect_projects(projects)
    owner = find_project(found, projects / "node-jest" / "src" / "cart.js")
    assert owner is not None and owner.name == "node-jest"
    assert find_project(found, projects) is None


def test_config_ignore_and_runner_override(projects: Path) -> None:
    config = Config(ignore=["java-*"], projects={"node-jest": {"runner": "npm"}})
    found = {p.name: p.runner for p in discover(projects, config)}
    assert "java-maven" not in found
    assert found["node-jest"] == "npm"
