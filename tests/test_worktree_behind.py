"""Tests for per-worktree "commits behind the primary branch" counts and badges.

Uses real Git repositories (like ``test_project_worktrees``) so the behind math
is verified against Git's own answer rather than a hand-written porcelain
fixture, and drives :class:`WorktreeBehindCache` with an inline thread factory
so scheduling is deterministic.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from src.notes.worktree_behind import WorktreeBehindCache, compute_behind_count
from src.overlay.notes_display import (
    AGENT_BADGE_MARKER,
    TAG_NAME_TERMINATOR,
    behind_badge_hex,
    build_behind_badge,
)


def _git(cwd: Path, *args: str) -> str:
    """Run a real git command in ``cwd`` and return stripped stdout."""
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _init_repo(tmp_path: Path) -> Path:
    """Create a real git repo with one base commit on its default branch."""
    repo = tmp_path / "main"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    (repo / "README.md").write_text("base\n")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-m", "base")
    return repo


def _add_worktree(repo: Path, name: str) -> Path:
    """Add a linked worktree on a new branch cut from the current primary tip."""
    wt = repo.parent / name
    _git(repo, "worktree", "add", "-b", f"feat/{name}", str(wt))
    return wt


def _commit(checkout: Path, name: str) -> None:
    """Add one commit to ``checkout``."""
    (checkout / f"{name}.txt").write_text("x\n")
    _git(checkout, "add", "-A")
    _git(checkout, "commit", "-m", name)


# --- compute_behind_count ---


def test_behind_none_for_missing_or_blank_path():
    assert compute_behind_count(None) is None
    assert compute_behind_count("") is None
    assert compute_behind_count("   ") is None


def test_behind_none_for_non_repo(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    assert compute_behind_count(plain) is None


def test_behind_zero_for_fresh_worktree(tmp_path):
    repo = _init_repo(tmp_path)
    wt = _add_worktree(repo, "fresh")
    assert compute_behind_count(wt) == 0


def test_behind_counts_primary_commits_the_worktree_lacks(tmp_path):
    repo = _init_repo(tmp_path)
    wt = _add_worktree(repo, "lagging")
    for index in range(3):
        _commit(repo, f"primary-{index}")
    assert compute_behind_count(wt) == 3


def test_behind_ignores_the_worktrees_own_commits(tmp_path):
    """Being *ahead* does not affect lag; only missing commits count."""
    repo = _init_repo(tmp_path)
    wt = _add_worktree(repo, "busy")
    for index in range(5):
        _commit(wt, f"branch-{index}")
    assert compute_behind_count(wt) == 0
    _commit(repo, "primary-0")
    assert compute_behind_count(wt) == 1


def test_behind_zero_for_the_main_checkout_itself(tmp_path):
    repo = _init_repo(tmp_path)
    _add_worktree(repo, "other")
    _commit(repo, "primary-0")
    assert compute_behind_count(repo) == 0


def test_behind_none_when_main_checkout_is_detached(tmp_path):
    repo = _init_repo(tmp_path)
    wt = _add_worktree(repo, "linked")
    _git(repo, "checkout", "--detach")
    assert compute_behind_count(wt) is None


def test_behind_none_when_git_fails(tmp_path):
    repo = _init_repo(tmp_path)
    wt = _add_worktree(repo, "boom")

    def runner(*_args, **_kwargs):
        raise subprocess.SubprocessError("nope")

    assert compute_behind_count(wt, runner=runner) is None


# --- WorktreeBehindCache ---


def _inline_cache(**kwargs) -> WorktreeBehindCache:
    """Return a cache whose background refreshes run inline on ``prime``."""
    kwargs.setdefault("thread_factory", lambda target: target())
    return WorktreeBehindCache(**kwargs)


def test_cache_peek_is_empty_before_prime(tmp_path):
    repo = _init_repo(tmp_path)
    wt = _add_worktree(repo, "cold")
    _commit(repo, "primary-0")
    cache = _inline_cache()
    assert cache.peek(wt) is None


def test_cache_prime_then_peek_returns_the_count(tmp_path):
    repo = _init_repo(tmp_path)
    wt = _add_worktree(repo, "warm")
    _commit(repo, "primary-0")
    _commit(repo, "primary-1")
    cache = _inline_cache()
    cache.prime([wt, None, "", wt])
    assert cache.peek(wt) == 2


def test_cache_serves_fresh_entries_without_recomputing(tmp_path):
    repo = _init_repo(tmp_path)
    wt = _add_worktree(repo, "sticky")
    _commit(repo, "primary-0")
    calls: list[list[str]] = []
    real_run = subprocess.run

    def counting_runner(args, **kwargs):
        calls.append(list(args))
        return real_run(args, **kwargs)

    cache = _inline_cache(runner=counting_runner)
    cache.prime([wt])
    first = len(calls)
    assert first > 0
    cache.prime([wt])
    assert len(calls) == first
    assert cache.peek(wt) == 1


def test_cache_recomputes_once_the_ttl_expires(tmp_path):
    repo = _init_repo(tmp_path)
    wt = _add_worktree(repo, "moving")
    cache = _inline_cache()
    cache.prime([wt])
    assert cache.peek(wt) == 0
    _commit(repo, "primary-0")
    cache.prime([wt])  # still fresh: no recompute, the badge lags by up to a TTL
    assert cache.peek(wt) == 0
    expiring = _inline_cache(ttl_seconds=0.0)
    expiring.prime([wt])
    expiring.prime([wt])
    assert expiring.peek(wt) == 1


def test_cache_put_seeds_a_value_without_git(tmp_path):
    cache = _inline_cache()
    cache.put(tmp_path / "anywhere", 7)
    assert cache.peek(tmp_path / "anywhere") == 7


def test_cache_on_update_fires_only_when_the_count_changes(tmp_path):
    repo = _init_repo(tmp_path)
    wt = _add_worktree(repo, "notify")
    updates: list[int] = []
    cache = _inline_cache(ttl_seconds=0.0, on_update=lambda: updates.append(1))
    cache.prime([wt])
    assert len(updates) == 1  # None -> 0
    cache.prime([wt])
    assert len(updates) == 1  # unchanged: no repaint
    _commit(repo, "primary-0")
    cache.prime([wt])
    assert len(updates) == 2


def test_cache_on_update_failure_is_swallowed(tmp_path):
    repo = _init_repo(tmp_path)
    wt = _add_worktree(repo, "raising")

    def boom() -> None:
        raise RuntimeError("overlay gone")

    cache = _inline_cache(on_update=boom)
    cache.prime([wt])
    assert cache.peek(wt) == 0


# --- badge rendering ---


def test_build_behind_badge_is_empty_when_level_or_unknown():
    assert build_behind_badge(None, 5) == ""
    assert build_behind_badge(0, 5) == ""


def test_build_behind_badge_wraps_the_count_in_a_colored_run():
    badge = build_behind_badge(3, 9)
    assert badge.startswith(AGENT_BADGE_MARKER)
    assert badge.endswith(TAG_NAME_TERMINATOR)
    assert "↓3" in badge


def test_behind_badge_hex_is_green_at_the_bottom_and_red_at_the_max():
    green = behind_badge_hex(1, 10)
    red = behind_badge_hex(10, 10)
    assert green != red
    green_r, green_g = int(green[0:2], 16), int(green[2:4], 16)
    red_r, red_g = int(red[0:2], 16), int(red[2:4], 16)
    assert green_g > green_r
    assert red_r > red_g


def test_behind_badge_hex_reads_green_when_nothing_lags_by_more_than_one():
    """With every listed row one commit behind, the ramp has no red end to reach."""
    green = behind_badge_hex(1, 1)
    assert int(green[2:4], 16) > int(green[0:2], 16)


def test_behind_badge_hex_clamps_a_stale_scale_below_the_count():
    assert behind_badge_hex(9, 3) == behind_badge_hex(9, 9)


def test_behind_badge_hex_is_monotonic_toward_red():
    reds = [int(behind_badge_hex(n, 8)[0:2], 16) for n in range(1, 9)]
    assert reds == sorted(reds)


def test_behind_implementation_is_owned_by_acc():
    import inspect
    import src.notes.worktree_behind as consumer
    module = inspect.getmodule(compute_behind_count)
    assert module is not None
    assert Path(module.__file__).name == "worktree_behind.py"
    assert Path(module.__file__).resolve() != Path(consumer.__file__).resolve()
    assert WorktreeBehindCache is module.WorktreeBehindCache


def test_acc_loader_reports_missing_dependency(tmp_path):
    from src.notes.worktree_behind import _load_acc_module
    import pytest
    with pytest.raises(ImportError, match="Install Linux Agent Command Center"):
        _load_acc_module([tmp_path / "missing.py"])


def test_consumer_can_use_acc_checkout_without_installed_module(tmp_path):
    import os
    import sys
    import inspect
    import src.notes.worktree_behind as consumer
    acc = Path(inspect.getmodule(compute_behind_count).__file__).parent
    source = tmp_path / "acc" / "scripts"
    source.mkdir(parents=True)
    for name in ("worktree_behind.py", "acc_logging_utils.py"):
        (source / name).write_text((acc / name).read_text())
    home = tmp_path / "home"
    home.mkdir()
    env = dict(os.environ, HOME=str(home), AGENT_COMMAND_CENTER_DIR=str(source.parent))
    result = subprocess.run([sys.executable, "-c",
        "from src.notes.worktree_behind import compute_behind_count, WorktreeBehindCache; "
        "import inspect; print(inspect.getmodule(compute_behind_count).__file__); "
        "cache=WorktreeBehindCache(); cache.put('/tmp/checkout', 4); "
        "assert cache.peek('/tmp/checkout') == 4"],
        cwd=Path(consumer.__file__).resolve().parents[2],
        env=env, capture_output=True, text=True, check=True)
    assert str(source / "worktree_behind.py") in result.stdout
