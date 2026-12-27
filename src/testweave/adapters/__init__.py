"""Runner adapters: one per test tool. Plugins add more via the
``testweave.adapters`` entry point group (see :mod:`testweave.plugins`)."""

from __future__ import annotations

from ..models import Project
from ..plugins import load
from .base import Adapter
from .java import GradleAdapter, MavenAdapter
from .js import JestAdapter, NpmScriptAdapter, VitestAdapter
from .python import PytestAdapter

BUILTIN_ADAPTERS: dict[str, type[Adapter]] = {
    "jest": JestAdapter,
    "vitest": VitestAdapter,
    "npm": NpmScriptAdapter,
    "maven": MavenAdapter,
    "gradle": GradleAdapter,
    "pytest": PytestAdapter,
}


def adapters() -> dict[str, type[Adapter]]:
    """Built-in adapters, overridden or extended by installed plugins."""
    return {**BUILTIN_ADAPTERS, **load("testweave.adapters")}


def adapter_for(project: Project, **options: object) -> Adapter:
    cls = adapters()[project.runner]
    if issubclass(cls, PytestAdapter):
        return cls(project, localize=bool(options.get("localize", False)))
    return cls(project)


__all__ = ["BUILTIN_ADAPTERS", "Adapter", "adapter_for", "adapters"]
