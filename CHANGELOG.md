# Changelog

## Unreleased

- Markdown reports (job summaries and pull request comments) end with a small link to
  testweave.
- Docs: real-project results and selection benchmarks in `docs/benchmarks.md`; a demo
  recorded from real runs (`scripts/make_demo_gif.py`).

## 0.1.1

- Windows: run the `.cmd` shims in `node_modules/.bin`; the `command` provider
  handles quoted paths.
- Java method finder runs in linear time (it could hang on very large files).
- GitHub Action listed on the Marketplace as "testweave runner".

## 0.1.0

First release.

- `testweave detect`: finds Vitest, Jest (including Create React App), `npm test`,
  Maven, Gradle and pytest projects anywhere in a repository.
- `testweave test`: runs every project, a folder, a source file (the tests that cover
  it), a test file, or `path::function` (only the test cases that use the function).
  Also `-f`, `-k`, `-p`, `--changed`, `--install`, `--jobs`, `--timeout`, `-v`.
- Failures are reported with the test's file and line, without framework stack frames.
  Build and compilation errors are explained in one line.
- Reports: terminal, JSON, merged JUnit XML, Markdown (and the GitHub job summary).
- `testweave generate`: writes unit tests with an AI model, runs them, fixes them over
  up to 3 rounds, keeps only tests that pass twice, and reports tests that fail against
  the current code as possible bugs (`--keep-failing` keeps them as skipped tests).
  Providers: Anthropic (default) and `command`.
- GitHub Action with pull-request comments and report outputs.
- Plugins for runners, model providers and report formats.
