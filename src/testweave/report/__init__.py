"""Report formats. Plugins add more via the ``testweave.reporters`` entry point
group: each entry point is a callable ``render(report: RunReport) -> str``."""

from __future__ import annotations

from typing import Callable

from ..models import RunReport
from ..plugins import load
from .json import render as render_json
from .junit import render as render_junit
from .markdown import render as render_markdown

Renderer = Callable[[RunReport], str]

BUILTIN_REPORTERS: dict[str, Renderer] = {
    "json": render_json,
    "junit": render_junit,
    "markdown": render_markdown,
}


def reporters() -> dict[str, Renderer]:
    return {**BUILTIN_REPORTERS, **load("testweave.reporters")}


__all__ = ["BUILTIN_REPORTERS", "reporters"]
