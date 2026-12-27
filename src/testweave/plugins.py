"""Extension points.

Other packages can add runners, AI providers and report formats without
changing testweave, by declaring entry points in their own packaging metadata::

    [project.entry-points."testweave.adapters"]
    cypress = "my_package.cypress:CypressAdapter"      # an Adapter subclass

    [project.entry-points."testweave.providers"]
    hosted = "my_package.hosted:HostedProvider"        # a Provider implementation

    [project.entry-points."testweave.reporters"]
    dashboard = "my_package.dashboard:render"          # callable(RunReport) -> str

A plugin with the same name as a built-in replaces it. See docs/plugins.md.
"""

from __future__ import annotations

import sys
from typing import Any

GROUPS = ("testweave.adapters", "testweave.providers", "testweave.reporters")


def _entry_points(group: str) -> list[Any]:
    if sys.version_info >= (3, 10):
        from importlib.metadata import entry_points

        return list(entry_points(group=group))
    from importlib.metadata import entry_points  # pragma: no cover - Python 3.9

    return list(entry_points().get(group, []))


def load(group: str) -> dict[str, Any]:
    """Name -> loaded object for every installed plugin in ``group``.

    A plugin that fails to import is skipped with a warning on stderr; it never
    breaks a test run.
    """
    loaded: dict[str, Any] = {}
    for entry in _entry_points(group):
        try:
            loaded[entry.name] = entry.load()
        except Exception as exc:
            print(f"testweave: skipping plugin {entry.name!r} ({group}): {exc}", file=sys.stderr)
    return loaded
