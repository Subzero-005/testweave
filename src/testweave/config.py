"""Optional settings from ``testweave.toml`` (or ``.testweave.toml``) at the root.

ignore = ["examples/**", "legacy-app"]   # directories not to treat as projects
timeout = 900                             # seconds per project
jobs = 2                                  # projects run in parallel

[projects."apps/web"]                     # keyed by project path or name
runner = "vitest"                         # force a runner
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path
from typing import Any, Optional

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib

CONFIG_NAMES = ("testweave.toml", ".testweave.toml")


class ConfigError(Exception):
    pass


@dataclass
class Config:
    path: Optional[Path] = None
    ignore: list[str] = field(default_factory=list)
    timeout: Optional[float] = None
    jobs: Optional[int] = None
    projects: dict[str, dict[str, Any]] = field(default_factory=dict)
    generate: dict[str, Any] = field(default_factory=dict)

    def ignored(self, relative: str) -> bool:
        relative = relative.replace("\\", "/").strip("/")
        return any(
            fnmatch(relative, pattern.strip("/")) or fnmatch(relative + "/", pattern)
            for pattern in self.ignore
        )


def load_config(root: Path) -> Config:
    for name in CONFIG_NAMES:
        path = root / name
        if path.is_file():
            try:
                data = tomllib.loads(path.read_text(encoding="utf-8"))
            except (OSError, tomllib.TOMLDecodeError) as exc:
                raise ConfigError(f"{path}: {exc}") from exc
            return _from_dict(data, path)
    return Config()


def _from_dict(data: dict[str, Any], path: Path) -> Config:
    known = {"ignore", "timeout", "jobs", "projects", "generate"}
    unknown = set(data) - known
    if unknown:
        raise ConfigError(f"{path}: unknown setting(s): {', '.join(sorted(unknown))}")
    ignore = data.get("ignore", [])
    if not isinstance(ignore, list) or not all(isinstance(i, str) for i in ignore):
        raise ConfigError(f"{path}: ignore must be a list of strings")
    timeout = data.get("timeout")
    if timeout is not None and (not isinstance(timeout, (int, float)) or timeout <= 0):
        raise ConfigError(f"{path}: timeout must be a positive number of seconds")
    jobs = data.get("jobs")
    if jobs is not None and (not isinstance(jobs, int) or jobs < 1):
        raise ConfigError(f"{path}: jobs must be a positive integer")
    projects = data.get("projects", {})
    if not isinstance(projects, dict):
        raise ConfigError(f"{path}: [projects] must be a table")
    generate = data.get("generate", {})
    return Config(path, ignore, float(timeout) if timeout else None, jobs, projects, generate)
