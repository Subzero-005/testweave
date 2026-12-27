from __future__ import annotations

from pathlib import Path

from testweave.adapters import adapter_for
from testweave.adapters.java import GradleAdapter
from testweave.adapters.js import JestAdapter, VitestAdapter
from testweave.adapters.python import PytestAdapter
from testweave.detect import detect_projects
from testweave.models import Project, Selection
from testweave.scope import build_plan, parse_target


def plan_for(projects: Path, *targets: str, **kwargs):  # type: ignore[no-untyped-def]
    return build_plan(detect_projects(projects), list(targets), cwd=projects, **kwargs)


def test_parse_target(tmp_path: Path) -> None:
    target = parse_target("src/a.ts::fn", tmp_path)
    assert target.path == (tmp_path / "src/a.ts").resolve() and target.function == "fn"
    assert parse_target("src/a.ts", tmp_path).function is None


def test_no_targets_runs_everything(projects: Path) -> None:
    plan = plan_for(projects)
    assert len(plan.items) == 4 and all(sel.kind == "all" for _, sel in plan.items)


def test_project_filter(projects: Path) -> None:
    plan = plan_for(projects, only=["maven"])
    assert [runner.project.name for runner, _ in plan.items] == ["java-maven"]


def test_js_source_file_uses_related_tests(projects: Path) -> None:
    ((_, selection),) = plan_for(projects, "node-jest/src/users.js").items
    assert selection.kind == "related"


def test_function_narrows_to_test_cases(projects: Path) -> None:
    ((_, selection),) = plan_for(projects, "react-vitest/src/format.ts::pluralize").items
    assert selection.kind == "files"
    assert sorted(selection.tests) == [
        "pluralize adds an s otherwise",
        "pluralize keeps the singular for one",
    ]


def test_java_function_selects_methods(projects: Path) -> None:
    ((_, selection),) = plan_for(
        projects, "java-maven/src/main/java/com/example/Inventory.java::reserve"
    ).items
    assert selection.classes == ["com.example.InventoryTest#reserveReducesStock+reserveFailsWhenShort"]


def test_python_function_selects_node_ids(projects: Path) -> None:
    ((runner, selection),) = plan_for(projects, "python-pytest/src/shop/pricing.py::add_tax").items
    assert [Path(t.split("::")[0]).name + "::" + t.split("::")[1] for t in selection.tests] == [
        "test_pricing.py::test_add_tax"
    ]
    assert isinstance(runner, PytestAdapter)


def test_unknown_function_gives_a_hint(projects: Path) -> None:
    plan = plan_for(projects, "node-jest/src/cart.js::nothingHere")
    assert plan.empty
    assert any("not look defined" in note for note in plan.notes)
    assert any("testweave generate" in note for note in plan.notes)


def test_missing_path_is_reported(projects: Path) -> None:
    plan = plan_for(projects, "nope.js")
    assert not plan.items and "no such file" in plan.notes[0]


def test_folder_inside_project(projects: Path) -> None:
    ((_, selection),) = plan_for(projects, "react-vitest/src/components").items
    assert [p.name for p in selection.paths] == ["Counter.test.tsx"]


def test_targets_in_one_project_are_merged(projects: Path) -> None:
    plan = plan_for(projects, "node-jest/src/cart.test.js", "node-jest/src/users.test.js")
    ((_, selection),) = plan.items
    assert sorted(p.name for p in selection.paths) == ["cart.test.js", "users.test.js"]


def project(tmp_path: Path, runner: str) -> Project:
    return Project(tmp_path, runner, "javascript", "p")


def test_jest_command(tmp_path: Path) -> None:
    adapter = JestAdapter(project(tmp_path, "jest"))
    report = tmp_path / "r.json"
    cmd = adapter.command(Selection("files", [tmp_path / "a.test.js"], tests=["a b", "c(d)"]), report)
    assert "--runTestsByPath" in cmd and "--json" in cmd and f"--outputFile={report}" in cmd
    assert cmd[-2:] == ["-t", r"^(?:a\ b|c\(d\))$"]
    assert "--findRelatedTests" in adapter.command(Selection("related", [tmp_path / "a.js"]), report)


def test_vitest_command_uses_relative_files(tmp_path: Path) -> None:
    adapter = VitestAdapter(project(tmp_path, "vitest"))
    cmd = adapter.command(Selection("files", [tmp_path / "src" / "a.test.ts"]), tmp_path / "r")
    assert cmd[1] == "run" and "src/a.test.ts".replace("/", __import__("os").sep) in cmd
    assert adapter.command(Selection("related", [tmp_path / "a.ts"]), tmp_path / "r")[1:3] == [
        "related",
        "--run",
    ]


def test_maven_command(projects: Path) -> None:
    adapter = adapter_for(next(p for p in detect_projects(projects) if p.runner == "maven"))
    cmd = adapter.command(Selection("classes", classes=["a.BTest#x+y"]), Path("r"))
    assert cmd[-1] == "-Dtest=a.BTest#x+y" and "-DfailIfNoTests=false" in cmd
    pattern = adapter.command(Selection("classes", classes=["a.BTest#x"], pattern="dis"), Path("r"))
    assert pattern[-1] == "-Dtest=a.BTest#*dis*"


def test_gradle_command(tmp_path: Path) -> None:
    adapter = GradleAdapter(Project(tmp_path, "gradle", "java", "g"))
    cmd = adapter.command(Selection("classes", classes=["a.BTest#x+y", "a.CTest"]), Path("r"))
    assert cmd[cmd.index("--tests") :] == [
        "--tests",
        "a.BTest.x",
        "--tests",
        "a.BTest.y",
        "--tests",
        "a.CTest",
    ]
    assert "cleanTest" in cmd


def test_pytest_command(projects: Path) -> None:
    adapter = adapter_for(next(p for p in detect_projects(projects) if p.runner == "pytest"), localize=True)
    cmd = adapter.command(
        Selection("files", [Path("t.py")], tests=["t.py::test_a"], pattern="x"), Path("r.xml")
    )
    assert "--suspect" in cmd and "t.py::test_a" in cmd and cmd[-2:] == ["-k", "x"]
