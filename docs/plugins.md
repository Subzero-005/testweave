# Plugins

testweave loads plugins from installed Python packages through three entry point
groups. A plugin that fails to load is skipped with a warning and never stops a run.
A plugin with the same name as a built-in replaces it.

## Runners: `testweave.adapters`

An adapter runs one kind of project. Subclass `testweave.adapters.Adapter`:

```python
from pathlib import Path
from typing import Optional

from testweave.adapters import Adapter
from testweave.adapters.junit import parse_junit_xml
from testweave.models import Project, Selection, TestCase


class GoAdapter(Adapter):
    runner = "go"

    @classmethod
    def detect(cls, directory: Path, files: set[str], root: Path) -> Optional[Project]:
        if "go.mod" in files:
            return Project(directory, "go", "go", directory.name)
        return None

    def is_test_file(self, path: Path) -> bool:
        return path.name.endswith("_test.go")

    def command(self, selection: Selection, report: Path) -> list[str]:
        cmd = ["gotestsum", f"--junitfile={report}", "--", "./..."]
        if selection.pattern:
            cmd += ["-run", selection.pattern]
        return cmd

    def parse(self, report: Path, started: float) -> list[TestCase]:
        return parse_junit_xml(report, self.root) if report.exists() else []
```

```toml
# the plugin's pyproject.toml
[project.entry-points."testweave.adapters"]
go = "testweave_go:GoAdapter"
```

The base class provides file, function and test-case selection, process handling,
timeouts and failure explanations. Override `select_for_source`,
`select_for_function` or `selection_for_cases` for runner-specific selection, and
`problem()` / `install_command()` to report and fix missing dependencies.

## Model providers: `testweave.providers`

```python
from testweave.generate.providers import Conversation, Provider, Turn


class MyProvider(Provider):
    name = "mine"

    def reply(self, conversation: Conversation) -> Turn:
        text = call_my_model(conversation.system, [(t.role, t.text) for t in conversation.turns])
        return Turn("assistant", text)
```

```toml
[project.entry-points."testweave.providers"]
mine = "my_package:MyProvider"
```

Then `testweave generate src/x.ts --provider mine`, or set `provider = "mine"` under
`[generate]` in `testweave.toml`. Settings from that table are passed to the
provider as `self.settings`.

## Report formats: `testweave.reporters`

A reporter is a function from a `RunReport` to text:

```python
from testweave.models import RunReport


def render(report: RunReport) -> str:
    return f"{report.total('passed')} passed, {report.total('failed')} failed\n"
```

```toml
[project.entry-points."testweave.reporters"]
short = "my_package:render"
```

Use it with `testweave test --report short=out.txt`.
