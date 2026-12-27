"""Find the testable projects in a repository."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Optional

from .models import Project

#: Directories never searched (dependencies, build output, caches, VCS).
IGNORED_DIRS = frozenset(
    {
        "node_modules",
        ".git",
        ".hg",
        ".svn",
        "target",
        "build",
        "dist",
        "out",
        ".next",
        ".nuxt",
        "coverage",
        ".venv",
        "venv",
        "env",
        ".tox",
        ".nox",
        "__pycache__",
        ".gradle",
        ".idea",
        ".vscode",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".testweave",
        "site-packages",
        "vendor",
        "bower_components",
    }
)

_PY_MARKERS = ("pyproject.toml", "setup.cfg", "setup.py", "pytest.ini", "tox.ini")
_GRADLE_BUILD = ("build.gradle", "build.gradle.kts")
_GRADLE_SETTINGS = ("settings.gradle", "settings.gradle.kts")
_NPM_DEFAULT_TEST = 'echo "Error: no test specified" && exit 1'


def _walk(root: Path) -> Iterator[tuple[Path, list[str]]]:
    for current, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS and not d.startswith("."))
        yield Path(current), files


def _read_package(path: Path) -> Optional[dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def js_runner(directory: Path, package: dict[str, Any]) -> Optional[str]:
    """Test runner of a package.json directory, or None if it has no tests."""
    deps: dict[str, Any] = {}
    for key in ("dependencies", "devDependencies", "peerDependencies"):
        section = package.get(key)
        if isinstance(section, dict):
            deps.update(section)
    files = {p.name for p in directory.iterdir()} if directory.is_dir() else set()
    if "vitest" in deps or any(f.startswith("vitest.config.") for f in files):
        return "vitest"
    if (
        "jest" in deps
        or "react-scripts" in deps
        or "jest" in package
        or any(f.startswith("jest.config.") for f in files)
    ):
        return "jest"
    script = (package.get("scripts") or {}).get("test")
    if isinstance(script, str) and script.strip() and script.strip() != _NPM_DEFAULT_TEST:
        return "npm"
    return None


def _js_project(directory: Path, root: Path) -> Optional[Project]:
    package = _read_package(directory / "package.json")
    if package is None:
        return None
    runner = js_runner(directory, package)
    if runner is None:
        return None
    deps = {**(package.get("dependencies") or {}), **(package.get("devDependencies") or {})}
    language = (
        "typescript" if (directory / "tsconfig.json").exists() or "typescript" in deps else "javascript"
    )
    if "react" in deps or "react-scripts" in deps:
        framework = "react"
    elif any(k in deps for k in ("express", "@nestjs/core", "fastify", "koa")):
        framework = "node"
    else:
        framework = None
    return Project(directory, runner, language, _name(directory, root, package.get("name")), framework)


def _name(directory: Path, root: Path, fallback: Any = None) -> str:
    relative = directory.relative_to(root).as_posix()
    if relative != ".":
        return relative
    if isinstance(fallback, str) and fallback:
        return fallback
    return root.resolve().name


def _has_tests_py(directory: Path) -> bool:
    for current, files in _walk(directory):
        if any((f.startswith("test_") and f.endswith(".py")) or f.endswith("_test.py") for f in files):
            return True
        if current != directory and any(m in files for m in _PY_MARKERS):
            continue
    return False


def _java_framework(build_file: Path) -> Optional[str]:
    try:
        text = build_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    return "spring" if "spring-boot" in text or "org.springframework" in text else None


def detect_projects(root: Path) -> list[Project]:
    """Every project under ``root``, outermost first.

    Nested Maven modules and Gradle subprojects are covered by their root build,
    and nested Python packages by the outer one, so they are not listed twice.
    """
    root = root.resolve()
    projects: list[Project] = []
    maven_roots: list[Path] = []
    gradle_roots: list[Path] = []
    python_roots: list[Path] = []

    plugin_adapters = _plugin_adapters()

    def inside(path: Path, roots: list[Path]) -> bool:
        return any(path != r and r in path.parents for r in roots)

    for directory, files in _walk(root):
        names = set(files)
        if "package.json" in names:
            project = _js_project(directory, root)
            if project is not None:
                projects.append(project)
        if "pom.xml" in names and not inside(directory, maven_roots):
            maven_roots.append(directory)
            projects.append(
                Project(
                    directory,
                    "maven",
                    "java",
                    _name(directory, root),
                    _java_framework(directory / "pom.xml"),
                )
            )
        gradle_settings = names & set(_GRADLE_SETTINGS)
        gradle_build = names & set(_GRADLE_BUILD)
        if (
            (gradle_settings or gradle_build)
            and not inside(directory, gradle_roots)
            and (gradle_settings or not any(r in directory.parents for r in gradle_roots))
        ):
            gradle_roots.append(directory)
            build = directory / (sorted(gradle_build)[0] if gradle_build else sorted(gradle_settings)[0])
            language = "kotlin" if build.suffix == ".kts" else "java"
            projects.append(
                Project(directory, "gradle", language, _name(directory, root), _java_framework(build))
            )
        if names & set(_PY_MARKERS) and not inside(directory, python_roots) and _has_tests_py(directory):
            python_roots.append(directory)
            projects.append(Project(directory, "pytest", "python", _name(directory, root)))
        for adapter in plugin_adapters.values():
            try:
                found = adapter.detect(directory, names, root)
            except Exception:
                found = None
            if found is not None:
                projects.append(found)
    return _one_jvm_build(_dedupe_workspaces(projects))


def _one_jvm_build(projects: list[Project]) -> list[Project]:
    """A folder with both pom.xml and Gradle files (common in Spring guides) is one
    project: use the build that can run here, preferring Maven when both can."""
    import shutil

    def runnable(project: Project) -> bool:
        wrapper = "mvnw" if project.runner == "maven" else "gradlew"
        tool = "mvn" if project.runner == "maven" else "gradle"
        return (project.root / wrapper).exists() or shutil.which(tool) is not None

    by_root: dict[Path, list[Project]] = {}
    for project in projects:
        if project.runner in ("maven", "gradle"):
            by_root.setdefault(project.root, []).append(project)
    drop = set()
    for both in by_root.values():
        if len(both) < 2:
            continue
        maven = next(p for p in both if p.runner == "maven")
        gradle = next(p for p in both if p.runner == "gradle")
        drop.add(id(maven) if runnable(gradle) and not runnable(maven) else id(gradle))
    return [p for p in projects if id(p) not in drop]


def _plugin_adapters() -> dict[str, Any]:
    from .plugins import load

    return {k: v for k, v in load("testweave.adapters").items() if hasattr(v, "detect")}


def _dedupe_workspaces(projects: list[Project]) -> list[Project]:
    """Drop a JS workspace root when its packages are listed on their own."""
    js = [p for p in projects if p.runner in ("jest", "vitest", "npm")]
    result = []
    for project in projects:
        if project.runner in ("jest", "vitest", "npm"):
            package = _read_package(project.root / "package.json") or {}
            if package.get("workspaces") and any(
                other is not project and project.root in other.root.parents for other in js
            ):
                continue
        result.append(project)
    return result


def find_project(projects: list[Project], path: Path) -> Optional[Project]:
    """The innermost project containing ``path`` (a file or directory)."""
    path = path.resolve()
    owners = [p for p in projects if p.root == path or p.root in path.parents]
    if not owners:
        return None
    return max(owners, key=lambda p: len(p.root.parts))


def discover(root: Path, config: Any = None) -> list[Project]:
    """Projects under ``root`` with ``testweave.toml`` settings applied."""
    import dataclasses

    root = root.resolve()
    projects = detect_projects(root)
    if config is None:
        return projects
    result = []
    for project in projects:
        relative = project.root.relative_to(root).as_posix() if project.root != root else "."
        if relative != "." and config.ignored(relative):
            continue
        override = config.projects.get(relative) or config.projects.get(project.name) or {}
        if override.get("runner"):
            project = dataclasses.replace(project, runner=str(override["runner"]))
        result.append(project)
    return result
