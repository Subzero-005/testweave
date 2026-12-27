from __future__ import annotations

from pathlib import Path

from testweave.symbols import defines, functions_in, java_tests, js_tests, python_tests, uses

JS = """
import { add, sub } from "./math";

describe("math", () => {
  // it("commented out", () => add(1, 2));
  it("adds", () => {
    expect(add(1, 2)).toBe(3);
  });

  describe("sub", () => {
    test.each([[1, 1, 0]])("subtracts %i", (a, b, c) => {
      expect(sub(a, b)).toBe(c);
    });
    it.skip(`template ${"title"}`, () => {
      const s = "}"; expect(sub(1, 0)).toBe(1);
    });
  });
});

test('top level', () => { expect(1).toBe(1); });
"""


def test_js_blocks_with_ancestry() -> None:
    blocks = js_tests(JS)
    assert [b.name for b in blocks] == [
        "math adds",
        "math sub subtracts %i",
        'math sub template ${"title"}',
        "top level",
    ]
    assert uses(blocks[0].body, "add") and not uses(blocks[0].body, "sub")
    assert uses(blocks[1].body, "sub")
    assert JS[blocks[0].start : blocks[0].end].startswith("it(") and JS[
        blocks[0].start : blocks[0].end
    ].endswith(");")


def test_commented_out_tests_are_ignored() -> None:
    assert "commented out" not in {b.name for b in js_tests(JS)}


JAVA = """
package com.example;

class CalcTest {
    @Test
    void addsNumbers() {
        assertEquals(3, calc.add(1, 2));
    }

    @ParameterizedTest
    @ValueSource(ints = {1, 2})
    public void subtracts(int value) throws Exception {
        String s = "{";
        assertEquals(0, calc.sub(value, value));
    }

    private void helper() { calc.add(0, 0); }
}
"""


def test_java_test_methods() -> None:
    blocks = java_tests(JAVA)
    assert [b.name for b in blocks] == ["addsNumbers", "subtracts"]
    assert uses(blocks[1].body, "sub") and not uses(blocks[1].body, "add")


def test_kotlin_backtick_names() -> None:
    text = "class T {\n  @Test\n  fun `adds two numbers`() {\n    assertEquals(3, add(1, 2))\n  }\n}\n"
    assert [b.name for b in java_tests(text)] == ["adds two numbers"]


PY = """
import pytest
from shop import price


def helper():
    return price(1)


@pytest.mark.parametrize("x", [1])
def test_price(x):
    assert price(x)


class TestThing:
    def test_inner(self):
        assert helper()
"""


def test_python_tests_and_spans() -> None:
    blocks = python_tests(PY)
    assert [(b.name, b.owner) for b in blocks] == [("test_price", None), ("test_inner", "TestThing")]
    assert PY[blocks[0].start : blocks[0].end].startswith("@pytest.mark.parametrize")
    assert python_tests("def broken(:\n") == []


def test_defines_and_functions_in(tmp_path: Path) -> None:
    js = tmp_path / "a.ts"
    js.write_text(
        "export function one() {}\nexport const two = (x: number) => x;\nconst three = async () => 1;\n"
    )
    assert defines(js, "one") and defines(js, "two") and defines(js, "three") and not defines(js, "four")
    assert functions_in(js) == ["one", "two", "three"]
    java = tmp_path / "A.java"
    java.write_text("class A {\n  public int add(int a, int b) { return a + b; }\n  if (x) {}\n}\n")
    assert defines(java, "add") and functions_in(java) == ["add"]
    py = tmp_path / "a.py"
    py.write_text(
        "def f():\n    pass\n\nclass K:\n    def m(self):\n        pass\n    def _p(self):\n        pass\n"
    )
    assert defines(py, "m") and functions_in(py) == ["f", "m"]
