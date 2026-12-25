"""Stars and forks of the GitHub repositories behind projects."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import native
from .refresh_cache import RefreshCache

_STATS_TTL_SECONDS = 300.0


@dataclass(frozen=True)
class ProjectGithubStats:
    """Both counts of one GitHub repository."""

    stars: int
    forks: int
    repo_slug: str = ""


def fetch_github_stats(repo_path: str | Path) -> ProjectGithubStats:
    """Ask GitHub for the counts of a project.

    Parameters: repo_path - project folder.
    Returns: the counts. Raises ValueError when GitHub gives none.
    """
    print(f"repo_path={repo_path}", file=sys.stderr)
    result = ProjectGithubStats(**native.call("github_stats", path=str(repo_path)))
    print(result, file=sys.stderr)
    return result


class ProjectGithubStatsCache(RefreshCache):
    """Counts per project; a failed request keeps the last known ones."""

    def __init__(self, *, ttl_seconds: float = _STATS_TTL_SECONDS, **options: Any) -> None:
        """Create an empty cache.

        Parameters: self - cache; ttl_seconds - how long counts stay fresh;
            options - other `RefreshCache` settings.
        Returns: None.
        """
        print(f"ttl_seconds={ttl_seconds}", file=sys.stderr)
        super().__init__(fetch_github_stats, ttl_seconds=ttl_seconds, **options)
        print(None, file=sys.stderr)
