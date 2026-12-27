from __future__ import annotations

from pathlib import Path

from testweave.adapters.js import parse_jest_json
from testweave.adapters.junit import collect_reports, parse_junit_xml, snapshot
from testweave.adapters.locate import locate


def test_jest_json(tmp_path: Path) -> None:
    data = {
        "testResults": [
            {
                "name": str(tmp_path / "src" / "a.test.js"),
                "status": "failed",
                "message": "",
                "assertionResults": [
                    {
                        "ancestorTitles": ["cart"],
                        "title": "adds",
                        "status": "passed",
                        "duration": 5,
                        "failureMessages": [],
                    },
                    {
                        "ancestorTitles": ["cart"],
                        "title": "breaks",
                        "status": "failed",
                        "duration": 2,
                        "failureMessages": [
                            "\x1b[31mError: boom\x1b[0m\n"
                            f"    at Object.<anonymous> ({tmp_path}/src/a.test.js:12:5)\n"
                            f"    at x ({tmp_path}/node_modules/jest/y.js:1:1)"
                        ],
                    },
                    {"ancestorTitles": [], "title": "later", "status": "todo", "failureMessages": []},
                ],
            },
            {
                "name": str(tmp_path / "src" / "b.test.js"),
                "status": "failed",
                "message": f"SyntaxError: Unexpected token\n  at {tmp_path}/src/b.test.js:3:9",
                "assertionResults": [],
            },
        ]
    }
    cases = parse_jest_json(data, tmp_path)
    assert [(c.name, c.status) for c in cases] == [
        ("cart › adds", "passed"),
        ("cart › breaks", "failed"),
        ("later", "skipped"),
        ("(test file failed to load)", "error"),
    ]
    assert cases[0].duration == 0.005 and cases[0].suite == "src/a.test.js"
    assert cases[1].message == "Error: boom" and (cases[1].file, cases[1].line) == ("src/a.test.js", 12)
    assert (cases[3].file, cases[3].line) == ("src/b.test.js", 3)


JUNIT = """<?xml version="1.0"?>
<testsuites>
  <testsuite name="s">
    <testcase classname="com.example.InventoryTest" name="ok" time="0.01"/>
    <testcase classname="com.example.InventoryTest" name="bad" time="0.2">
      <failure message="expected: &lt;2&gt; but was: &lt;8&gt;">org.opentest4j.AssertionFailedError: expected
	at org.junit.Assert.fail(Assert.java:1)
	at com.example.InventoryTest.bad(InventoryTest.java:15)</failure>
    </testcase>
    <testcase classname="tests.test_x" name="skipped"><skipped message="later"/></testcase>
    <testcase classname="tests.test_x" name="err"><error message="">Traceback
tests/test_x.py:7: in err
    boom()
E   ValueError</error></testcase>
  </testsuite>
</testsuites>
"""


def test_junit_xml(tmp_path: Path) -> None:
    report = tmp_path / "r.xml"
    report.write_text(JUNIT)
    cases = parse_junit_xml(report, tmp_path)
    assert [c.status for c in cases] == ["passed", "failed", "skipped", "error"]
    assert cases[1].message == "expected: <2> but was: <8>"
    assert (cases[1].file, cases[1].line) == ("com/example/InventoryTest.java", 15)
    assert (cases[3].file, cases[3].line) == ("tests/test_x.py", 7)
    assert cases[3].message == "Traceback"


def test_broken_junit_file_is_empty(tmp_path: Path) -> None:
    report = tmp_path / "r.xml"
    report.write_text("<testsuite")
    assert parse_junit_xml(report) == []


def test_reports_written_after_snapshot_only(tmp_path: Path) -> None:
    old = tmp_path / "target" / "surefire-reports" / "TEST-a.xml"
    old.parent.mkdir(parents=True)
    old.write_text(JUNIT)
    before = snapshot([tmp_path], ["**/TEST-*.xml"])
    new = old.with_name("TEST-b.xml")
    new.write_text(JUNIT)
    assert collect_reports([tmp_path], ["**/TEST-*.xml"], before) == [new]
    old.write_text(JUNIT + " ")  # rewritten by this run
    assert collect_reports([tmp_path], ["**/TEST-*.xml"], before) == [old, new]


def test_locate_skips_dependencies(tmp_path: Path) -> None:
    text = "at f (/x/node_modules/lib.js:1:1)\nat g (src/app.ts:9:3)"
    assert locate(text, tmp_path) == ("src/app.ts", 9)
    assert locate("", tmp_path) == (None, None)
