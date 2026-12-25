"""Cached private or public state of projects."""

from __future__ import annotations

import sys
from typing import Any

from ..lazy_facade import facade_loader
from .project_unpushed_constants import _VISIBILITY_TTL_SECONDS
from .refresh_cache import RefreshCache

_facade = facade_loader(__package__, "project_unpushed")


class ProjectVisibilityCache(RefreshCache):
    """Whether each project is private, public or unknown on GitHub."""

    def __init__(self, *, ttl_seconds: float = _VISIBILITY_TTL_SECONDS, **options: Any) -> None:
        """Create an empty cache.

        Parameters: self - cache; ttl_seconds - how long an answer stays fresh;
            options - other `RefreshCache` settings.
        Returns: None.
        """
        print(f"ttl_seconds={ttl_seconds}", file=sys.stderr)
        super().__init__(
            lambda key: _facade().classify_repo_visibility(key), ttl_seconds=ttl_seconds, **options
        )
        print(None, file=sys.stderr)
