# Benchmarks

Two questions matter for a test runner like testweave:

1. **Does it run real projects correctly?** Same tests, same results as the project's own
   command.
2. **When you run one function's tests, do you miss bugs?** Running fewer tests is only
   useful if those tests still catch what the full suite catches.

All numbers below come from runs on public open-source projects, on macOS (Apple
silicon), with testweave 0.1.0 (real projects) and 0.1.1 (function runs). The script for the second question is in the repository,
so you can repeat it on your own code.

## Real projects

testweave was pointed at each repository with no configuration and no changes to the
project.

| Project | Stack | What testweave ran | Result |
|---|---|---|---|
| [zustand](https://github.com/pmndrs/zustand) | TypeScript, Vitest, pnpm | `pnpm` via `npx` (pnpm wasn't installed) | 298 passed |
| [humanize](https://github.com/python-humanize/humanize) | Python, pytest | pytest in the project's own `.venv` | 764 passed |
| [gson](https://github.com/google/gson) | Java, multi-module Maven | `mvn test`, all modules | 4,978 passed, plus one build problem explained (below) |
| [spring-guides/gs-rest-service](https://github.com/spring-guides/gs-rest-service) | Java, Spring Boot, Maven | `mvn test` | 2 passed |
| [chalk](https://github.com/chalk/chalk) | JavaScript, custom `npm test` | `npm test` | passed |

**gson's build problem.** One gson module (`test-jpms`) doesn't compile under a plain
`mvn test`. Maven exits with an error even though every test that ran passed. A runner
that only looks at the exit code reports "failed" with no reason; one that only looks at
the test reports says "passed" and hides the problem. testweave shows both: the 4,978
passing tests, and the compiler error that broke the build.

## Running one function's tests

`testweave test path/to/file::function` runs only the test cases that use that function
(see [How the function scope works](../README.md#how-the-function-scope-works)). To
measure what that costs in missed bugs:

1. Plant a small bug inside a real function: flip one operator (`<` to `<=`, `+` to `-`,
   `&&` to `||`, `==` to `!=`, `true` to `false`).
2. Run the full test suite. If nothing fails, the bug doesn't count: no tests would catch
   it anyway.
3. If the full suite catches it, run `testweave test file::function` and see whether that
   catches it too.
4. Undo the bug and repeat.

**Recall** is the share of caught bugs that the function run also caught.

| Project | Bugs the full suite caught | Also caught by the function run | Tests run per function (average) | Full suite |
|---|---:|---:|---:|---:|
| humanize (Python) | 12 | **12 (100%)** | 57 | 764 |
| gson (Java) | 8 | **6 (75%)** | 138 | 4,978 |
| zustand (TypeScript) | 4 | **4 (100%)** | 240 | 298 |

Bugs that the full suite didn't catch (testweave can't do better than the tests you have)
were skipped: 4 in humanize, 11 in gson, none in zustand.

### What the misses have in common

Both gson misses are in internal code (`ReflectionHelper`,
`ReflectiveTypeAdapterFactory`) that gson's tests never name. The tests that caught them
are broad "functional" tests that serialize objects through the public `Gson` API and
reach the internal code indirectly.

testweave picks tests by what they reference. A test that never mentions a class or
function, even indirectly through an import, isn't linked to it. So for code reached only
through a public entry point, the function and file scopes can miss bugs that the full
suite catches. That's why the recommended setup is:

- **While you work:** `testweave test file::function` or `testweave test file`, for fast
  feedback.
- **Before you merge:** `testweave test` (everything), or `--changed` in CI.

Earlier versions missed two other kinds of bug, both since fixed:

- **Python doctests.** A bug caught only by a doctest in the function's own docstring was
  missed. The function scope now includes the module's doctests when the project runs
  them (`--doctest-modules`).
- **Internal helpers.** In zustand, bugs in private helpers that no test names scored 0
  of 4. When no test names a function, testweave now runs the tests of its file instead
  (for JavaScript and TypeScript, every test that imports it), which scores 4 of 4.

### Notes on the numbers

- The samples are small: 24 caught bugs across three projects. They show the kind of
  misses to expect, not a precise rate for your code.
- In zustand the script found only 4 places where it could plant a bug, all in the
  `devtools` middleware.
- In zustand the function run used 240 of 298 tests, because those bugs were in internal
  helpers that no test names, so the fallback ran the tests that import the file.

## Repeat it yourself

```bash
pip install -e .            # from a clone of testweave
python scripts/selection_recall.py PATH/TO/REPO PROJECT_DIR --mutants 12 --seed 1
```

`PROJECT_DIR` is the project inside the repository (`.` for the whole repository). The
script restores each file after its run, but run it on a clean clone you don't mind
changing.
