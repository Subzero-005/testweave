from __future__ import annotations

import io
import json
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from testweave.adapters import adapter_for
from testweave.config import ConfigError, load_config
from testweave.detect import detect_projects
from testweave.generate.edit import disable_tests, failing_names, remove_tests
from testweave.generate.placement import extract_code, output_path
from testweave.models import Project, ProjectResult, RunReport, Selection, TestCase
from testweave.report import reporters
from testweave.report.terminal import render_run, useful_lines


def sample_report(tmp_path: Path) -> RunReport:
    web = Project(tmp_path / "web", "vitest", "typescript", "web", "react")
    api = Project(tmp_path / "api", "maven", "java", "api")
    py = Project(tmp_path / "py", "pytest", "python", "py")
    return RunReport(
        [
            ProjectResult(
                web,
                Selection(),
                ["vitest"],
                1,
                1.5,
                [
                    TestCase("Counter › counts", "src/C.test.tsx", "passed", 0.01),
                    TestCase(
                        "Counter › resets",
                        "src/C.test.tsx",
                        "failed",
                        0.02,
                        "expected 0 | got 1",
                        "expected 0\n at node_modules/x.js:1:1\n at src/C.test.tsx:9:3",
                        "src/C.test.tsx",
                        9,
                    ),
                ],
            ),
            ProjectResult(
                api,
                Selection(),
                ["mvn"],
                1,
                2.0,
                problem="compilation failed: A.java:[3,1]",
                output_tail="[ERROR] boom",
            ),
            ProjectResult(py, Selection("files"), [], None, 0.0, skipped_reason="0 test(s) use x"),
        ],
        3.6,
    )


def test_terminal_output(tmp_path: Path) -> None:
    out = io.StringIO()
    render_run(sample_report(tmp_path), out)
    text = out.getvalue()
    assert "web (vitest)" in text and "1 passed" in text and "1 failed" in text
    assert "compilation failed" in text and "[ERROR] boom" in text
    assert "nothing to run: 0 test(s) use x" in text
    assert "node_modules" not in text  # framework frames hidden
    assert text.rstrip().splitlines()[-1].startswith("FAILED")


def test_useful_lines() -> None:
    assert useful_lines("a\n    at org.junit.X(X.java:1)\nb\n") == ["a", "b"]


def test_json_report(tmp_path: Path) -> None:
    data = json.loads(reporters()["json"](sample_report(tmp_path)))
    assert data["ok"] is False and data["summary"]["failed"] == 1 and data["summary"]["errors"] == 1
    web = data["projects"][0]
    assert web["failures"][0]["name"] == "Counter › resets" and web["failures"][0]["line"] == 9


def test_junit_report_is_valid_xml(tmp_path: Path) -> None:
    root = ET.fromstring(reporters()["junit"](sample_report(tmp_path)).split("\n", 1)[1])
    assert root.get("tests") == "3" and root.get("failures") == "1" and root.get("errors") == "1"


def test_markdown_report_escapes_pipes(tmp_path: Path) -> None:
    text = reporters()["markdown"](sample_report(tmp_path))
    assert "Tests failed" in text and "expected 0 \\| got 1" in text and "Could not run" in text
    assert text.rstrip().endswith("Report by [testweave](https://github.com/Subzero-005/testweave)</sub>")


def test_config(tmp_path: Path) -> None:
    (tmp_path / "testweave.toml").write_text('ignore = ["legacy"]\ntimeout = 60\njobs = 2\n')
    config = load_config(tmp_path)
    assert config.timeout == 60 and config.jobs == 2 and config.ignored("legacy")
    (tmp_path / "testweave.toml").write_text("colour = true\n")
    with pytest.raises(ConfigError, match="unknown setting"):
        load_config(tmp_path)
    (tmp_path / "testweave.toml").write_text("jobs = 0\n")
    with pytest.raises(ConfigError, match="jobs"):
        load_config(tmp_path)


def test_extract_code() -> None:
    assert extract_code("x <test_file>\nA\n</test_file> y") == "A\n"
    assert extract_code("Sure:\n```ts\nshort\n```\n```ts\nthe longer one\n```") == "the longer one\n"
    assert extract_code("<test_file>\n```python\nB\n```\n</test_file>") == "B\n"


def test_output_paths(projects: Path) -> None:
    found = {p.runner: adapter_for(p) for p in detect_projects(projects)}
    assert (
        output_path(found["vitest"], projects / "react-vitest/src/format.ts").name
        == "format.testweave.test.ts"
    )
    java = output_path(found["maven"], projects / "java-maven/src/main/java/com/example/Inventory.java")
    assert (
        java.relative_to(projects).as_posix()
        == "java-maven/src/test/java/com/example/InventoryGeneratedTest.java"
    )
    py = output_path(found["pytest"], projects / "python-pytest/src/shop/pricing.py")
    assert py.relative_to(projects).as_posix() == "python-pytest/tests/test_pricing_testweave.py"


JS_FILE = """const { f } = require("./f");

describe("f", () => {
  it("works", () => {
    expect(f()).toBe(1);
  });

  // POSSIBLE BUG: should be 2
  it("breaks", () => {
    expect(f()).toBe(2);
  });
});
"""


def test_remove_and_disable_js(tmp_path: Path) -> None:
    path = tmp_path / "f.testweave.test.js"
    path.write_text(JS_FILE)
    names = failing_names(["f › breaks"], ".js")
    assert remove_tests(path, names) == 1
    text = path.read_text()
    assert "breaks" not in text and "POSSIBLE BUG" not in text and "works" in text
    path.write_text(JS_FILE)
    assert disable_tests(path, names) == 1
    assert 'it.skip("breaks"' in path.read_text() and "possible bug" in path.read_text()


def test_disable_python_method_keeps_indentation(tmp_path: Path) -> None:
    path = tmp_path / "test_x.py"
    path.write_text("class TestX:\n    def test_a(self):\n        assert False\n")
    disable_tests(path, {"test_a"})
    text = path.read_text()
    assert text.startswith("import pytest\n")
    assert "    @pytest.mark.skip(" in text
    compile(text, "x", "exec")


def test_disable_java_adds_import(tmp_path: Path) -> None:
    path = tmp_path / "XTest.java"
    path.write_text("package a;\n\nclass XTest {\n    @Test\n    void bad() {\n    }\n}\n")
    disable_tests(path, failing_names(["bad()"], ".java"))
    text = path.read_text()
    assert "import org.junit.jupiter.api.Disabled;" in text and '    @Disabled("' in text
