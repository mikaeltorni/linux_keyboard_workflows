"""Resolve required-review membership from the local Mt_stack manifests."""

from __future__ import annotations

import json
import os
import subprocess
from functools import lru_cache
from pathlib import Path

from .project_unpushed import _run_git, parse_github_slug, primary_review_checkout

_cached_stack_paths: frozenset[str] = frozenset()


def _revision(path: Path) -> int:
    """Get the timestamp that invalidates a cached stack inventory.

    Parameters: path - directory or manifest to watch.
    Returns: its mtime in nanoseconds, or zero when absent.
    """
    print(f"path={path}")
    try:
        result = path.stat().st_mtime_ns
    except OSError:
        result = 0
    print(result)
    return result


@lru_cache(maxsize=8)
def _load_stack_projects(
    projects: Path, manifests: tuple[Path, ...], revision: tuple[int, ...],
) -> tuple[dict[Path, str], frozenset[str]]:
    """Read manifests and recover installed aliases for absent checkout names.

    Parameters: projects - checkout directory; manifests - ordered local manifests;
        revision - cache key for manifest and directory changes.
    Returns: canonical checkout branches and the paths recognized by the close gate.
    """
    print(f"projects={projects} manifests={manifests} revision={revision}")
    members: dict[Path, str] = {}
    aliases = set()
    absent_sources = {}
    for manifest in manifests:
        try:
            rows = json.loads(manifest.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(rows, list):
            continue
        members[manifest.parent.resolve()] = "master"
        for row in rows:
            name = row.get("name") if isinstance(row, dict) else None
            if not isinstance(name, str) or name in ("", ".", "..") or Path(name).name != name:
                continue
            aliases.add(str(projects / name))
            path = (projects / name).resolve()
            branch = row.get("branch")
            if isinstance(branch, str) and branch:
                members[path] = branch
            else:
                members.setdefault(path, "")
            source = row.get("source")
            if isinstance(source, str) and not (path / ".git").exists():
                slug = parse_github_slug(source)
                if slug:
                    absent_sources[slug.casefold()] = path

    if absent_sources:
        for location in projects.iterdir():
            path = location.resolve()
            if path in members or not (path / ".git").exists():
                continue
            origin = _run_git(subprocess.run, str(path), ["remote", "get-url", "origin"])
            slug = parse_github_slug(origin)
            expected = absent_sources.get(slug.casefold()) if slug else None
            if expected is not None:
                members[path] = members[expected]
                aliases.add(str(location))
    result = (members, frozenset(aliases | {str(path) for path in members}))
    print(result)
    return result


def stack_review_projects() -> dict[Path, str]:
    """Refresh Mt_stack member roots and any declared default branches.

    Parameters: none.
    Returns: canonical repository roots mapped to a declared branch or empty text.
    """
    print("parameters=none")
    global _cached_stack_paths
    projects = Path(os.environ.get("MT_STACK_PROJECTS_DIR") or Path.home() / "projects").expanduser().resolve()
    # The public checkout may sit beside the older private archive.
    hubs = (projects / "mt_stack", projects / "mt_stack_public")
    manifests = tuple(hub / name for hub in hubs for name in ("workstation.json", "repositories.json"))
    revision = tuple(_revision(path) for path in (projects, *manifests))
    members, _cached_stack_paths = _load_stack_projects(projects, manifests, revision)
    result = dict(members)
    print(result)
    return result


def cached_stack_review_required(path: str | None) -> bool:
    """Check a configured project path without running Git or reading manifests.

    Parameters: path - configured project root, if any.
    Returns: whether the warmed registry requires review for that path.
    """
    print(f"path={path}")
    result = bool(path and os.path.abspath(os.path.expanduser(path)) in _cached_stack_paths)
    print(result)
    return result


def stack_review_required(path: str | Path | None) -> bool:
    """Check whether the primary checkout belongs to the local Mt_stack installation.

    Parameters: path - primary or linked checkout path, or None when unknown.
    Returns: whether the hub or either manifest owns the checked-out project.
    """
    print(f"path={path}")
    if not path:
        print(False)
        return False
    members = stack_review_projects()
    checkout = Path(path).expanduser().resolve()
    primary = primary_review_checkout(str(checkout)) if members and checkout not in members else ""
    result = checkout in members or bool(primary and Path(primary).resolve() in members)
    print(result)
    return result
