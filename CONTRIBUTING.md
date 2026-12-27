# Contributing to testweave

Thanks for helping. Bug reports with a small repository that reproduces the problem
are the most useful thing you can send.

## Contributor License Agreement

Before a pull request can be merged, you sign the [CLA](CLA.md) once, by posting the
comment the CLA bot asks for on your first pull request. You keep the copyright in
your work; the CLA lets the project use and distribute it, including in future
commercial editions.

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,ai]"
pytest -q                 # Node.js and Maven tests run when those tools are installed
pytest -q -m "not slow"   # quick run: Python only
ruff check src tests && ruff format --check src tests && mypy
```

The sample repository in `tests/fixtures/projects` has one project per supported
runner. `tests/support/fake_model.py` stands in for a model in generation tests, so
the suite needs no API key.

## Adding a runner

Runners are adapters (`src/testweave/adapters/`). An adapter says which files are
tests, builds the command for a selection, and turns the runner's report into
`TestCase`s. Third-party adapters can be installed as plugins through the
`testweave.adapters` entry point group (see [docs/plugins.md](docs/plugins.md)).
