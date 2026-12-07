"""Resolve required-review membership from the local Mt_stack manifests."""

from __future__ import annotations

import json
import os
from pathlib import Path

from .project_unpushed import primary_review_checkout

_cached_stack_paths: frozenset[str] = frozenset()


def stack_review_projects() -> dict[Path, str]:
    """Read Mt_stack member roots and any declared default branches from local hub checkouts.

    Parameters: none.
    Returns: canonical repository roots mapped to a declared branch or empty text.
    """
    print("parameters=none")
    global _cached_stack_paths
    projects = Path(os.environ.get("MT_STACK_PROJECTS_DIR") or Path.home() / "projects").expanduser().resolve()
    # The public checkout may sit beside the older private archive.
    hubs = (projects / "mt_stack", projects / "mt_stack_public")
    manifests = tuple(hub / name for hub in hubs for name in ("workstation.json", "repositories.json"))
    members = {}
    aliases = set()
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
            if isinstance(name, str) and name not in ("", ".", "..") and Path(name).name == name:
                aliases.add(str(projects / name))
                path = (projects / name).resolve()
                branch = row.get("branch")
                if isinstance(branch, str) and branch:
                    members[path] = branch
                else:
                    members.setdefault(path, "")
    _cached_stack_paths = frozenset(aliases | {str(path) for path in members})
    print(members)
    return members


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
