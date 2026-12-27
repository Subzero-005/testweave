# testweave

**One command to run your tests: every project in the repo, one file, or one function.
Across React, TypeScript, Node.js, Java and Python.**

[![CI](https://github.com/Subzero-005/testweave/actions/workflows/ci.yml/badge.svg)](https://github.com/Subzero-005/testweave/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/testweave.svg)](https://pypi.org/project/testweave/)
[![Python](https://img.shields.io/pypi/pyversions/testweave.svg)](https://pypi.org/project/testweave/)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

![testweave demo: one command runs a React app, a Node.js API, a Java service and a Python module, then runs only the tests for one function](https://raw.githubusercontent.com/Subzero-005/testweave/main/docs/demo.gif)

In a mixed repository every stack has its own test command: `npm test` here, `mvn test`
there, `pytest` somewhere else. Each has its own flags for "just this file" and its own
output. testweave finds every project, runs the right tool with the right flags, and
gives you one result, one report and one exit code.

testweave is free and open-source (Apache-2.0).

- **Any scope.** Run everything, a folder, a file, or a single function. For
  `src/cart.ts::applyDiscount`, testweave finds the individual test cases that use
  `applyDiscount` and runs only those.
- **Only what changed.** `testweave test --changed` runs the tests affected by your
  branch. That's useful for pull requests.
- **Writes missing tests.** `testweave generate src/cart.ts::applyDiscount` asks an AI
  model for unit tests, runs them, sends failures back for fixes, and keeps only tests
  that compile and pass twice in a row. Tests that fail against the current code are
  reported as possible bugs instead of being silently dropped.
- **Uses your tools.** testweave runs your existing Jest, Vitest, Maven, Gradle or
  pytest setup. It adds no test framework and no config files.
- **One report.** Terminal output, plus JSON, merged JUnit XML and Markdown for CI.
  The GitHub Action summarizes results and comments on failing pull requests.

## Tested on real projects

With no configuration, testweave runs the suites of [zustand](https://github.com/pmndrs/zustand)
(TypeScript, 298 tests), [humanize](https://github.com/python-humanize/humanize) (Python,
764) and [gson](https://github.com/google/gson) (multi-module Maven, 4,978). In gson it
also explains a module that fails to compile, which an exit code alone would hide.
Numbers and method: [docs/benchmarks.md](docs/benchmarks.md).

## Install

```bash
pip install testweave            # Python 3.9+
pip install "testweave[ai]"      # with test generation (Python 3.10+)
```

testweave runs the tools your projects already use, so those need to be on the
machine: Node.js for JavaScript and TypeScript projects, a JDK plus Maven (or the
project's `mvnw`/`gradlew`) for Java and Kotlin, Python for Python projects.

## Running tests

```bash
testweave detect                           # list the projects testweave found
testweave test                             # every project
testweave test apps/web                    # one project or folder
testweave test src/cart.ts                 # the tests that cover a source file
testweave test src/cart.test.ts            # one test file
testweave test src/cart.ts::applyDiscount  # only the tests that use this function
testweave test -f reserve                  # tests that use `reserve`, in every project
testweave test -k refund                   # tests whose name matches
testweave test -p maven -p web             # only these projects (name or runner)
testweave test --changed                   # tests affected by this branch (vs main)
testweave test --install                   # install missing dependencies first
testweave test -j 3 --timeout 900          # 3 projects at a time, stop any after 15 min
testweave test -v                          # stream runner output, list every test
```

Exit codes: `0` all passed, `1` tests failed or a project could not run, `2` usage
error, `5` no tests ran.

### Reports

```bash
testweave test --json report.json --junit junit.xml --markdown summary.md
testweave test --json -                    # JSON on stdout, human output on stderr
```

On GitHub Actions the Markdown summary is added to the job summary automatically.

### What gets detected

| Stack | Detected from | Runs | `path::function` selects |
|---|---|---|---|
| React, TypeScript, JavaScript | `package.json` with Vitest | `vitest run` / `vitest related` | test cases (`-t`) |
| React (Create React App), Node.js | `package.json` with Jest or react-scripts | `jest --findRelatedTests` / `--runTestsByPath` | test cases (`-t`) |
| Anything else with `npm test` | `scripts.test` | `npm test` | the whole project (pass/fail) |
| Java, Kotlin (Maven) | `pom.xml`; a multi-module build counts once | `mvnw`/`mvn test -Dtest=…` | test methods, built only in the modules that own them |
| Java, Kotlin (Gradle) | `settings.gradle(.kts)` / `build.gradle(.kts)` | `gradlew test --tests …` | test methods, run only in the owning subprojects |
| Python | `pyproject.toml` / `setup.py` / `setup.cfg` / `pytest.ini`, with tests | `pytest`, in the project's `.venv` if it has one | test functions, plus the module's doctests |

`node_modules`, build output and virtual environments are skipped. npm, pnpm and Yarn
workspaces are listed package by package. pnpm and Yarn are run through corepack or
npx when they aren't installed.

### How the function scope works

`path::function` should run every test that exercises the function, and as few others
as possible:

1. Test files that mention the function (and preferably its module) are candidates.
2. Inside them, testweave finds the individual test cases: Jest/Vitest `it`/`test`
   blocks with their `describe` titles, Java `@Test` methods, pytest functions and
   methods. It understands strings, comments and nesting.
3. Only test cases whose body uses the function are run. A file that uses the function
   only in shared setup or a helper is run whole, so nothing is missed.
4. If no test names the function (an internal helper), the tests of its file are run
   instead. For JavaScript and TypeScript that's every test that imports the file.

To check this, bugs were planted inside functions of real projects. The function run
caught 22 of the 24 bugs the full suite caught, while running far fewer tests: 57
instead of 764 in humanize, 138 instead of 4,978 in gson. The two misses were in
internal gson code reached only through its public API, by tests that never name it, so
run the full suite (or `--changed`) before you merge. Details in
[docs/benchmarks.md](docs/benchmarks.md).

## Generating tests

```bash
testweave generate src/cart.ts::applyDiscount        # tests for one function
testweave generate src/main/java/com/shop/Inventory.java
testweave generate src/shop/pricing.py --dry-run     # print them, write nothing
testweave generate src/cart.ts --keep-failing        # keep possible-bug tests, skipped
```

For each target, testweave:

1. Sends the source file, the project's test dependencies and an existing test (for
   style) to the model.
2. Saves the reply in the project's conventional place: `cart.testweave.test.ts`,
   `src/test/java/…/InventoryGeneratedTest.java` or `tests/test_pricing_testweave.py`.
3. Runs it with the project's own runner. If it doesn't compile or tests fail, the
   output goes back to the model for a fix (3 rounds by default).
4. Removes tests that still fail and lists them as **possible bugs**: either the test
   guessed wrong, or the code doesn't do what it should. With `--keep-failing` they stay
   in the file, marked skipped, with the reason.
5. Runs the file twice more and keeps it only if it passes both times, which filters
   out flaky tests.

Review generated tests like any other code before you commit them.

**Model providers.** The default provider is Claude (`claude-opus-5-6`) through the
Anthropic API:

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

The target's source code is sent to the provider. Claude Opus 5.6 needs an
organization with 30-day data retention; under zero data retention set
`model = "claude-opus-5-5"` (see Configuration). If the model declines a request, the
API retries it on a fallback model automatically.

To use another model, pass `--provider command` and set `TESTWEAVE_GENERATE_COMMAND`
to any program that reads the prompt on stdin and prints the reply. Or install a
provider plugin.

## Configuration

testweave needs no configuration. If you want some, put a `testweave.toml` at the
repository root:

```toml
ignore = ["examples/**", "legacy-app"]   # not treated as projects
timeout = 900                             # seconds per project
jobs = 2                                  # projects run in parallel

[projects."services/billing"]             # by path or name
runner = "gradle"                         # e.g. a folder with both pom.xml and Gradle files

[generate]
provider = "anthropic"
model = "claude-opus-5-6"
effort = "medium"                         # low | medium | high | xhigh | max
```

## GitHub Action

```yaml
- uses: actions/checkout@v4
  with:
    fetch-depth: 0                         # --changed needs history
- uses: actions/setup-node@v4              # the toolchains your projects need
  with: { node-version: "22" }
- uses: actions/setup-java@v4
  with: { distribution: temurin, java-version: "21" }
- uses: Subzero-005/testweave@v0
  with:
    args: ${{ github.event_name == 'pull_request' && '--changed' || '' }}
```

The Action installs project dependencies, runs the tests, writes the job summary,
comments on the pull request when tests fail, and exposes the JUnit, JSON and Markdown
reports as outputs. See [docs/github-action.md](docs/github-action.md) and
[examples/testweave.yml](examples/testweave.yml).

## Extending testweave

Runners, model providers and report formats are plugins: install a package that
registers an entry point in `testweave.adapters`, `testweave.providers` or
`testweave.reporters`. See [docs/plugins.md](docs/plugins.md).

## Python fault localization

For Python projects, `testweave test --localize` also ranks the likely bug locations
when tests fail, using [pytest-suspect](https://github.com/Subzero-005/pytest-suspect)
(`pip install "testweave[localize]"`).

## Contributing

Issues and pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).
Contributors sign a [CLA](CLA.md) once, on their first pull request.

## License

Apache License 2.0. Copyright 2026 Adhiraj Madan.
