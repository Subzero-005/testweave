"""Files changed on this branch, for ``testweave test --changed``."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Optional

#: A change to one of these re-runs the whole project that owns it.
BUILD_FILES = {
    "package.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "tsconfig.json",
    "vite.config.ts",
    "vite.config.js",
    "vitest.config.ts",
    "vitest.config.js",
    "jest.config.js",
    "jest.config.ts",
    "babel.config.js",
    ".babelrc",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "settings.gradle",
    "settings.gradle.kts",
    "gradle.properties",
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "requirements.txt",
    "pytest.ini",
    "tox.ini",
    "conftest.py",
}


class GitError(Exception):
    pass


def _git(root: Path, *args: str) -> str:
    try:
        done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)
    except OSError as exc:
        raise GitError("git is not installed") from exc
    if done.returncode != 0:
        raise GitError(done.stderr.strip() or f"git {' '.join(args)} failed")
    return done.stdout


def default_base(root: Path) -> Optional[str]:
    for candidate in ("origin/main", "origin/master", "main", "master"):
        try:
            _git(root, "rev-parse", "--verify", "--quiet", candidate)
            return candidate
        except GitError:
            continue
    return None


def changed_files(root: Path, base: Optional[str] = None) -> list[Path]:
    """Files changed since the merge base with ``base``, plus uncommitted and new files."""
    top = Path(_git(root, "rev-parse", "--show-toplevel").strip())
    base = base or default_base(root)
    names: set[str] = set()
    if base:
        merge_base = _git(root, "merge-base", "HEAD", base).strip()
        names.update(_git(root, "diff", "--name-only", merge_base).splitlines())
    names.update(_git(root, "diff", "--name-only", "HEAD").splitlines())
    names.update(_git(root, "ls-files", "--others", "--exclude-standard").splitlines())
    return sorted(top / name for name in names if name and (top / name).exists())
