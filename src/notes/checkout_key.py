"""Shared resolved-path key used by the per-checkout caches."""

from __future__ import annotations

from pathlib import Path


def checkout_key(repo_path: str | Path | None) -> str | None:
    """Resolve a checkout path to one stable text key.

    Parameters: repo_path - checkout path, possibly ``None``, blank or
        ``~``-relative.
    Returns: the absolute path text, or ``None`` when nothing is usable.
    """
    # No trace: every indicator redraw calls this for each project.
    if repo_path is None:
        return None
    path_text = str(repo_path).strip()
    if not path_text:
        return None
    try:
        return str(Path(path_text).expanduser().resolve(strict=False))
    except OSError:
        return None
