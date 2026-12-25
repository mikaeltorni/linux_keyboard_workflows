"""Counts of local commits that a remote or the main branch lacks."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Callable

from .. import native
from .project_unpushed_constants import _UNPUSHED_TTL_SECONDS
from .refresh_cache import RefreshCache


def _count(repo_path: str | Path | None, scope: str) -> int | None:
    """Count the commits of a project.

    Parameters: repo_path - project path; scope - which commits the library counts.
    Returns: the count, or None without a checkout or anything to compare with.
    """
    print(f"repo_path={repo_path} scope={scope}", file=sys.stderr)
    result = native.call("unpushed_count", path=str(repo_path or ""), scope=scope)
    print(result, file=sys.stderr)
    return result


def compute_unpushed_count(repo_path: str | Path | None) -> int | None:
    """Count checked-out commits that the remote branch lacks.

    Parameters: repo_path - project path.
    Returns: the count, or None when the branch follows no remote branch.
    """
    print(f"repo_path={repo_path}", file=sys.stderr)
    result = _count(repo_path, "upstream")
    print(result, file=sys.stderr)
    return result


def compute_local_only_count(repo_path: str | Path | None) -> int | None:
    """Count commits on any local branch that no remote branch has.

    Parameters: repo_path - project path.
    Returns: the count, or None without a checkout.
    """
    print(f"repo_path={repo_path}", file=sys.stderr)
    result = _count(repo_path, "any_branch")
    print(result, file=sys.stderr)
    return result


def compute_off_main_count(repo_path: str | Path | None) -> int | None:
    """Count commits on any local branch that main and master lack.

    Parameters: repo_path - project path.
    Returns: the count, or None without a main or master branch.
    """
    print(f"repo_path={repo_path}", file=sys.stderr)
    result = _count(repo_path, "off_main")
    print(result, file=sys.stderr)
    return result


def compute_primary_local_only_count(repo_path: str | Path | None) -> int | None:
    """Count commits on main or master that no remote branch has.

    Parameters: repo_path - project path.
    Returns: the count, or None without a main or master branch.
    """
    print(f"repo_path={repo_path}", file=sys.stderr)
    result = _count(repo_path, "main_branch")
    print(result, file=sys.stderr)
    return result


class ProjectUnpushedCache(RefreshCache):
    """One commit count per project."""

    def __init__(
        self,
        load: Callable[[str], int | None] = compute_local_only_count,
        *,
        ttl_seconds: float = _UNPUSHED_TTL_SECONDS,
        **options: Any,
    ) -> None:
        """Create an empty cache.

        Parameters: self - cache; load - counts one project; ttl_seconds - how
            long a count stays fresh; options - other `RefreshCache` settings.
        Returns: None.
        """
        print(f"ttl_seconds={ttl_seconds}", file=sys.stderr)
        super().__init__(load, ttl_seconds=ttl_seconds, **options)
        print(None, file=sys.stderr)
