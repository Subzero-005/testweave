"""Turn command-line targets into per-project test selections."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .adapters import Adapter, adapter_for
from .detect import find_project
from .models import Project, Selection
from .symbols import defines


@dataclass
class Target:
    raw: str
    path: Optional[Path]
    function: Optional[str]


@dataclass
class Plan:
    items: list[tuple[Adapter, Selection]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # targets that matched nothing, etc.

    @property
    def empty(self) -> bool:
        return all(sel.empty for _, sel in self.items)


def parse_target(raw: str, cwd: Path) -> Target:
    """``path``, ``path::function`` or ``path:function`` (Windows drive letters kept)."""
    path_part, function = raw, None
    if "::" in raw:
        path_part, function = raw.rsplit("::", 1)
    candidate = (cwd / path_part).resolve() if path_part else None
    return Target(raw, candidate, function or None)


def build_plan(
    projects: list[Project],
    targets: list[str],
    *,
    cwd: Path,
    function: Optional[str] = None,
    pattern: Optional[str] = None,
    only: Optional[list[str]] = None,
    localize: bool = False,
) -> Plan:
    plan = Plan()
    chosen = [p for p in projects if not only or p.name in only or p.runner in only]
    if only and not chosen:
        plan.notes.append(f"no project named {', '.join(only)}")

    def adapter(project: Project) -> Adapter:
        return adapter_for(project, localize=localize)

    if not targets:
        function = function.strip() if function else None
        for project in chosen:
            if function:
                selection = adapter(project).select_for_function(None, function)
            else:
                selection = Selection("all", reason="all tests")
            selection.pattern = pattern
            plan.items.append((adapter(project), selection))
        if function and plan.empty:
            plan.notes.append(f"no test references {function!r}; `testweave generate` can write some")
        return plan

    for raw in targets:
        target = parse_target(raw, cwd)
        path = target.path
        if path is None or not path.exists():
            plan.notes.append(f"{raw}: no such file or directory")
            continue
        if path.is_dir():
            inside = [p for p in chosen if p.root == path or path in p.root.parents]
            if inside:
                for project in inside:
                    selection = Selection("all", pattern=pattern, reason=f"all tests in {raw}")
                    plan.items.append((adapter(project), selection))
                continue
            owner = find_project(chosen, path)
            if owner is None:
                plan.notes.append(f"{raw}: not inside any detected project")
                continue
            runner = adapter(owner)
            files = [f for f in runner.test_files() if path in f.parents]
            selection = _for_files(runner, files, f"{len(files)} test file(s) under {raw}")
            selection.pattern = pattern
            plan.items.append((runner, selection))
            continue
        owner = find_project(chosen, path)
        if owner is None:
            plan.notes.append(f"{raw}: not inside any detected project")
            continue
        runner = adapter(owner)
        name = (target.function or function or "").strip() or None
        if name and not runner.is_test_file(path) and not defines(path, name):
            plan.notes.append(f"{raw}: {name!r} does not look defined in {path.name}; searching tests anyway")
        selection = runner.select_for_function(path, name) if name else runner.select_for_source(path)
        selection.pattern = pattern
        if selection.empty:
            what = f"{name!r} in {path.name}" if name else path.name
            plan.notes.append(f"{raw}: no tests found for {what}; `testweave generate {raw}` can write some")
        plan.items.append((runner, selection))
    return _merge(plan)


def _for_files(runner: Adapter, files: list[Path], reason: str) -> Selection:
    from .adapters.java import JvmAdapter

    if isinstance(runner, JvmAdapter):
        return Selection("classes", files, classes=[runner.class_name(f) for f in files], reason=reason)
    return Selection("files", files, reason=reason)


def _merge(plan: Plan) -> Plan:
    """Combine several targets in the same project into one run."""
    merged: dict[Path, tuple[Adapter, Selection]] = {}
    order: list[tuple[Path, str]] = []
    for runner, selection in plan.items:
        key = (runner.root, runner.runner)
        if key not in merged:  # type: ignore[comparison-overlap]
            merged[key] = (runner, selection)  # type: ignore[index]
            order.append(key)
            continue
        _, existing = merged[key]  # type: ignore[index]
        if existing.kind == "all" or selection.kind == "all":
            existing.kind, existing.paths, existing.classes, existing.tests = "all", [], [], []
        elif existing.kind == selection.kind:
            existing.paths += [p for p in selection.paths if p not in existing.paths]
            existing.classes += [c for c in selection.classes if c not in existing.classes]
            if existing.tests and selection.tests:
                existing.tests += [t for t in selection.tests if t not in existing.tests]
            else:
                existing.tests = []
        else:  # related + files: let the runner's related lookup cover both
            existing.kind, existing.tests = "related", []
            existing.paths += [p for p in selection.paths if p not in existing.paths]
        existing.reason = f"{existing.reason}; {selection.reason}"
    plan.items = [merged[k] for k in order]  # type: ignore[index]
    return plan
