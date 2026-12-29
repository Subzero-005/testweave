# GitHub Action

```yaml
- uses: Subzero-005/testweave@v0
  with:
    args: --changed
```

The Action runs `testweave test` in your repository. It does not install language
toolchains: add `actions/setup-node`, `actions/setup-java` and `actions/setup-python`
for the stacks you use, before it.

## Inputs

| Input | Default | Meaning |
|---|---|---|
| `args` | `""` | Arguments for `testweave test`: targets, `--changed`, `-p maven`, `-k name`... |
| `install-dependencies` | `true` | Install missing dependencies (`npm ci`, `pnpm install`, ...) first |
| `jobs` | `2` | Projects run in parallel |
| `install` | `action` | `action` installs testweave from the Action's own source; `pypi` from PyPI; `none` uses an installed one |
| `version` | `""` | Version specifier with `install: pypi`, e.g. `==0.1.0` |
| `comment` | `true` | Comment on the pull request when tests fail (updated, not duplicated) |
| `working-directory` | `.` | Repository root |
| `github-token` | `github.token` | Token for the comment |

## Outputs

| Output | Meaning |
|---|---|
| `exit-code` | `0` passed, `1` failed, `2` usage error, `5` no tests ran |
| `junit-path` | Merged JUnit XML report, for test-report actions |
| `json-path` | JSON report |
| `markdown-path` | Markdown summary (also written to the job summary) |

The step fails when tests fail. A `--changed` run that touched no tested code (exit
code 5) passes.

## Pull requests: only the affected tests

```yaml
on: pull_request
jobs:
  test:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      pull-requests: write
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - uses: actions/setup-node@v4
        with: { node-version: "22" }
      - uses: Subzero-005/testweave@v0
        with:
          args: --changed
```

With `--changed`, the Action compares against the pull request's target branch.
A change to a build file (`package.json`, `pom.xml`, lockfiles, ...) runs that whole
project.

## Monorepo example

For a repository with `apps/web` (Node/Vitest), `services/api` (Java/Maven), and `tools/` (Python/pytest), install the toolchains before the Action. The example in [`examples/testweave.yml`](../examples/testweave.yml) runs `testweave test --changed` on pull requests and the full `testweave test` suite on pushes to `main`. The changed run needs the complete Git history so it can compare with the pull request target branch.

Keep only the setup steps for languages the repository uses. Testweave discovers the project manifests and selects each project's test command.

## Publishing test results elsewhere

```yaml
      - uses: Subzero-005/testweave@v0
        id: tests
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: test-reports
          path: ${{ steps.tests.outputs.junit-path }}
```
