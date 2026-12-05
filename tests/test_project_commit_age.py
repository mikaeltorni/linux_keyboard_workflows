"""Tests for the per-project "seconds since last commit" indicator.

Covers :func:`last_commit_age_seconds` (the single cheap ``git log -1`` read)
and :class:`ProjectCommitAgeCache` (the TTL wrapper that keeps that read off
the evdev/render thread), including the cache's "advance a served value by the
time elapsed since capture" behavior so a displayed age counts up in real time.
"""

from __future__ import annotations

import time
from pathlib import Path
from subprocess import CompletedProcess

from src.notes.project_commits import (
    ProjectCommitAgeCache,
    last_commit_age_seconds,
)


def _runner(stdout: str, returncode: int = 0):
    """Return a subprocess runner stub yielding a fixed Git result.

    Args:
        stdout: Text the fake ``git`` writes on stdout.
        returncode: Process exit status (non-zero marks an unreadable repo).

    Returns:
        A callable with :func:`subprocess.run`'s shape.
    """

    def run(args, **kwargs):
        return CompletedProcess(args, returncode, stdout=stdout, stderr="")

    return run


def test_last_commit_age_seconds_uses_committer_time(tmp_path: Path):
    """The committer epoch is subtracted from the injected clock."""
    (tmp_path / ".git").mkdir()
    age = last_commit_age_seconds(
        tmp_path, runner=_runner("1000\n"), now=4600.0
    )
    assert age == 3600.0


def test_last_commit_age_seconds_clamps_future_commits(tmp_path: Path):
    """Clock skew between machines sharing a repo reads as "just now"."""
    (tmp_path / ".git").mkdir()
    age = last_commit_age_seconds(tmp_path, runner=_runner("9000\n"), now=1000.0)
    assert age == 0.0


def test_last_commit_age_seconds_unusable_inputs(tmp_path: Path):
    """Pathless, non-checkout, empty-repo, and garbage outputs return None."""
    assert last_commit_age_seconds(None, runner=_runner("1000\n")) is None
    # Not a checkout: no .git entry under the path.
    assert last_commit_age_seconds(tmp_path / "missing", runner=_runner("1")) is None
    (tmp_path / ".git").mkdir()
    assert last_commit_age_seconds(tmp_path, runner=_runner("")) is None
    assert last_commit_age_seconds(tmp_path, runner=_runner("not-a-number\n")) is None


def test_commit_age_cache_cold_fill_then_serves_advancing_value(tmp_path: Path):
    """A cold miss runs Git once; the cached value counts up afterwards."""
    (tmp_path / ".git").mkdir()
    calls: list[list[str]] = []

    def run(args, **kwargs):
        calls.append(list(args))
        return CompletedProcess(args, 0, stdout=f"{int(time.time()) - 120}\n", stderr="")

    cache = ProjectCommitAgeCache(ttl_seconds=60.0, runner=run)
    first = cache.get(tmp_path)
    assert first is not None and 119.0 <= first <= 121.0
    second = cache.get(tmp_path)
    # Still fresh: no second Git invocation, and the value has not gone
    # backwards while being advanced to "now".
    assert len(calls) == 1
    assert second is not None and second >= first


def test_commit_age_cache_uncacheable_paths_return_none():
    """Pathless and blank project paths never reach Git."""
    calls: list[list[str]] = []

    def run(args, **kwargs):  # pragma: no cover - defensive
        calls.append(list(args))
        return CompletedProcess(args, 0, stdout="0\n", stderr="")

    cache = ProjectCommitAgeCache(runner=run)
    assert cache.get(None) is None
    assert cache.get("   ") is None
    assert cache.peek(None) is None
    assert calls == []
