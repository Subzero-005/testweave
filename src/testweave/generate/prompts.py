"""Prompts for test generation. Kept in one place so they are easy to review."""

from __future__ import annotations

SYSTEM = """\
You write unit tests for an existing codebase. Your tests are run immediately; \
only tests that compile and pass against the current code are kept.

Write tests that:
- exercise the public behaviour of the code under test, including edge cases and error paths \
(empty input, boundaries, invalid arguments, nulls) that a careful reviewer would ask about
- use only the test framework and libraries the project already depends on (listed below); \
never add dependencies
- are deterministic and isolated: no network, no real clock or randomness without control, \
no shared mutable state, no reliance on test order
- assert specific values rather than just "no exception"
- follow the style of the existing tests when an example is given
- have descriptive names that state the expected behaviour

Assert what the code is clearly meant to do. If the code appears to contradict its own name, \
documentation or obvious intent, still write the test for the intended behaviour: a failing \
test there is reported to the developer as a possible bug.

Reply with the complete test file inside <test_file></test_file> tags and nothing else \
after it. The file must be complete and runnable as-is, with all imports.\
"""


def first_request(
    *,
    project: str,
    runner: str,
    language: str,
    framework: str,
    dependencies: str,
    source_path: str,
    source: str,
    output_path: str,
    import_hint: str,
    functions: list[str],
    example_path: str,
    example: str,
    existing_tests: str,
) -> str:
    focus = (
        f"Focus on: {', '.join(functions)}. Test other code in the file only as needed."
        if functions
        else "Cover the public functions, classes and methods in the file."
    )
    parts = [
        f"Project: {project} (runner: {runner}, language: {language}"
        + (f", framework: {framework}" if framework else "")
        + ")",
        f"Available test dependencies:\n{dependencies or '(see example test)'}",
        f"Code under test: {source_path}\n<source>\n{source}\n</source>",
        focus,
        f"The test file will be saved as: {output_path}\n{import_hint}",
    ]
    if example:
        parts.append(
            f"An existing test in this project, for style and setup ({example_path}):\n"
            f"<example_test>\n{example}\n</example_test>"
        )
    if existing_tests:
        parts.append(f"Tests that already exist for this code (do not duplicate them):\n{existing_tests}")
    return "\n\n".join(parts)


def fix_request(output: str, failures: str) -> str:
    return (
        "The test file was run. Here is what happened:\n"
        f"<runner_output>\n{output}\n</runner_output>\n"
        + (f"<failures>\n{failures}\n</failures>\n" if failures else "")
        + "\nFix the test file. If it does not compile or load, fix that first. For each failing "
        "test, decide: if the test's expectation was wrong about what the code is meant to do, "
        "correct the test; if the code looks wrong (it contradicts its name, documentation or "
        "obvious intent), keep the test unchanged so it reports the bug, and add a comment "
        "starting with 'POSSIBLE BUG:' above it explaining why. "
        "Reply with the complete updated file in <test_file></test_file> tags."
    )
