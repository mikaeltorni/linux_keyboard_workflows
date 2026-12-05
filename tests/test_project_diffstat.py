"""Tests for the per-project uncommitted-diff-size indicator.

Covers :func:`working_tree_diff_stat` (the ``git diff --numstat`` read and its
no-HEAD fallback), :class:`ProjectDiffStatCache` (the TTL wrapper that keeps
that read off the evdev/render thread), and
:func:`format_diff_stat_suffix` (the green ``+A`` / red ``-R`` marker the
projects menu and the completion footer both render).
"""

from __future__ import annotations

import time
from pathlib import Path
from subprocess import CompletedProcess

from src.notes.project_diffstat import (
    DiffStat,
    ProjectDiffStatCache,
    project_diff_summary,
    working_tree_diff_stat,
)
from src.overlay.notes_display import (
    DIFF_ADD_FG_END,
    DIFF_ADD_FG_MARKER,
    DIFF_DEL_FG_END,
    DIFF_DEL_FG_MARKER,
    format_diff_stat_suffix,
)


def _runner(numstat: str, *, has_head: bool = True, calls: list | None = None):
    """Return a subprocess runner stub answering the two Git reads.

    ``working_tree_diff_stat`` first probes ``rev-parse --verify HEAD`` and then
    runs the diff, so the stub dispatches on the sub-command instead of
    replaying one fixed stdout.

    Args:
        numstat: Text the fake ``git diff --numstat`` writes on stdout.
        has_head: When ``False``, the HEAD probe fails (repo with no commits).
        calls: Optional list that receives each argv for call-count assertions.

    Returns:
        A callable with :func:`subprocess.run`'s shape.
    """

    def run(args, **kwargs):
        argv = list(args)
        if calls is not None:
            calls.append(argv)
        if "rev-parse" in argv:
            return CompletedProcess(
                argv, 0 if has_head else 128, stdout="deadbee\n" if has_head else "",
                stderr="",
            )
        return CompletedProcess(argv, 0, stdout=numstat, stderr="")

    return run


def test_working_tree_diff_stat_sums_numstat_columns(tmp_path: Path):
    """Added/removed columns are summed across every changed file."""
    (tmp_path / ".git").mkdir()
    stat = working_tree_diff_stat(
        tmp_path, runner=_runner("40\t20\ta.py\n20\t4\tb.py\n")
    )
    assert stat == DiffStat(added=60, removed=24)


def test_working_tree_diff_stat_diffs_against_head(tmp_path: Path):
    """Staged edits count too, so the diff is taken against ``HEAD``."""
    (tmp_path / ".git").mkdir()
    calls: list[list[str]] = []
    working_tree_diff_stat(tmp_path, runner=_runner("1\t0\ta.py\n", calls=calls))
    diff_argv = [argv for argv in calls if "diff" in argv][0]
    assert "--numstat" in diff_argv and "HEAD" in diff_argv


def test_working_tree_diff_stat_falls_back_without_head(tmp_path: Path):
    """A repo with no commits has no ``HEAD``; the unstaged diff is used."""
    (tmp_path / ".git").mkdir()
    calls: list[list[str]] = []
    stat = working_tree_diff_stat(
        tmp_path, runner=_runner("3\t1\ta.py\n", has_head=False, calls=calls)
    )
    diff_argv = [argv for argv in calls if "diff" in argv][0]
    assert "HEAD" not in diff_argv
    assert stat == DiffStat(added=3, removed=1)


def test_working_tree_diff_stat_skips_binary_and_garbage_rows(tmp_path: Path):
    """Binary ``-\t-`` rows and malformed lines never abort the read."""
    (tmp_path / ".git").mkdir()
    stat = working_tree_diff_stat(
        tmp_path,
        runner=_runner("-\t-\tlogo.png\ngarbage\n5\t2\ta.py\n"),
    )
    assert stat == DiffStat(added=5, removed=2)


def test_working_tree_diff_stat_clean_tree_is_zero(tmp_path: Path):
    """Empty stdout reads as a clean checkout, not as "unavailable"."""
    (tmp_path / ".git").mkdir()
    stat = working_tree_diff_stat(tmp_path, runner=_runner(""))
    assert stat == DiffStat(added=0, removed=0)
    assert stat.is_empty


def test_working_tree_diff_stat_unusable_paths_return_none(tmp_path: Path):
    """Pathless projects and non-checkouts have no diff size at all."""
    assert working_tree_diff_stat(None, runner=_runner("1\t1\ta.py\n")) is None
    assert (
        working_tree_diff_stat(tmp_path / "missing", runner=_runner("1\t1\ta.py\n"))
        is None
    )


def _settle(cache: ProjectDiffStatCache, path: Path, timeout: float = 2.0):
    """Block until no background refresh is in flight for ``path``.

    The cache fills cold entries from the main checkout and upgrades them to
    the full worktree sweep on a daemon thread; tests that count Git calls or
    assert on refreshed values must wait for that thread to land first.

    Args:
        cache: Cache under test.
        path: Repository path being cached.
        timeout: Seconds to wait before failing the test.

    Returns:
        The settled summary for ``path``.
    """
    key = cache._key(path)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with cache._lock:
            entry = cache._entries.get(key)
        if entry is not None and not entry[3]:
            return entry[0]
        time.sleep(0.01)
    raise AssertionError("background diff-stat refresh did not settle")


def test_diff_stat_cache_cold_fill_then_serves_cached_value(tmp_path: Path):
    """A cold miss runs Git once; a fresh entry is served without re-reading."""
    (tmp_path / ".git").mkdir()
    calls: list[list[str]] = []
    cache = ProjectDiffStatCache(
        ttl_seconds=60.0, runner=_runner("40\t20\ta.py\n", calls=calls)
    )
    first = cache.get(tmp_path)
    assert first == DiffStat(added=40, removed=20)
    _settle(cache, tmp_path)
    calls.clear()
    assert cache.get(tmp_path) == first
    # Still fresh: no further Git invocation at all.
    assert [argv for argv in calls if "diff" in argv] == []


def test_diff_stat_cache_stale_entry_refreshes_to_new_value(tmp_path: Path):
    """A zero TTL re-reads Git and eventually serves the newer counts."""
    (tmp_path / ".git").mkdir()
    cache = ProjectDiffStatCache(ttl_seconds=0.0, runner=_runner("1\t1\ta.py\n"))
    assert cache.get(tmp_path) == DiffStat(added=1, removed=1)
    _settle(cache, tmp_path)
    # Swap the fake Git, then let the stale path recompute in the background.
    cache._runner = _runner("9\t3\ta.py\n")
    cache.get(tmp_path)
    for _ in range(200):
        if cache.peek(tmp_path) == DiffStat(added=9, removed=3):
            break
        time.sleep(0.01)
    assert cache.peek(tmp_path) == DiffStat(added=9, removed=3)


def test_diff_stat_cache_uncacheable_paths_return_none():
    """Pathless and blank project paths never reach Git."""
    cache = ProjectDiffStatCache(runner=_runner("1\t1\ta.py\n"))
    assert cache.get(None) is None
    assert cache.get("   ") is None
    assert cache.peek(None) is None


def test_diff_stat_cache_peek_does_not_fill(tmp_path: Path):
    """``peek`` is render-safe: an empty cache stays empty."""
    (tmp_path / ".git").mkdir()
    calls: list[list[str]] = []
    cache = ProjectDiffStatCache(runner=_runner("1\t1\ta.py\n", calls=calls))
    assert cache.peek(tmp_path) is None
    assert calls == []


def test_format_diff_stat_suffix_colors_each_half():
    """The added half is green-marked, the removed half red-marked."""
    suffix = format_diff_stat_suffix(60, 24)
    assert suffix == (
        f" {DIFF_ADD_FG_MARKER}+60{DIFF_ADD_FG_END}"
        f"/{DIFF_DEL_FG_MARKER}-24{DIFF_DEL_FG_END}"
    )
    # The separator stays outside both colored runs.
    assert f"{DIFF_ADD_FG_END}/{DIFF_DEL_FG_MARKER}" in suffix


def test_format_diff_stat_suffix_keeps_one_sided_zero():
    """An addition-only diff keeps its ``-0`` so it cannot be misread."""
    assert "+12" in format_diff_stat_suffix(12, 0)
    assert "-0" in format_diff_stat_suffix(12, 0)
    assert "-7" in format_diff_stat_suffix(0, 7)


def test_format_diff_stat_suffix_hides_clean_and_unusable():
    """Clean, untagged, and nonsensical inputs render no marker at all."""
    assert format_diff_stat_suffix(0, 0) == ""
    assert format_diff_stat_suffix(None, None) == ""
    assert format_diff_stat_suffix(5, None) == ""
    assert format_diff_stat_suffix(-3, 1) == ""
    assert format_diff_stat_suffix("x", 1) == ""


def _worktree_runner(porcelain: str, per_path: dict[str, str], calls=None):
    """Return a runner stub answering HEAD probes, worktree lists and diffs.

    Args:
        porcelain: Text the fake ``git worktree list --porcelain`` writes.
        per_path: Map of checkout directory -> that checkout's numstat stdout.
        calls: Optional list receiving ``(cwd, argv)`` for call assertions.

    Returns:
        A callable with :func:`subprocess.run`'s shape.
    """

    def run(args, **kwargs):
        argv = list(args)
        cwd = str(kwargs.get("cwd", ""))
        if calls is not None:
            calls.append((cwd, argv))
        if "rev-parse" in argv:
            return CompletedProcess(argv, 0, stdout="deadbee\n", stderr="")
        if "worktree" in argv:
            return CompletedProcess(argv, 0, stdout=porcelain, stderr="")
        return CompletedProcess(argv, 0, stdout=per_path.get(cwd, ""), stderr="")

    return run


def _checkout(root: Path, name: str, *, linked: bool = True) -> Path:
    """Create a fake checkout directory carrying a ``.git`` entry.

    Args:
        root: Parent directory.
        name: Checkout directory name.
        linked: When ``True`` write a ``.git`` *file* (linked worktree shape).

    Returns:
        The created checkout path.
    """
    path = root / name
    path.mkdir()
    if linked:
        (path / ".git").write_text("gitdir: /somewhere\n")
    else:
        (path / ".git").mkdir()
    return path


def test_project_diff_summary_sums_main_and_worktrees(tmp_path: Path):
    """The project total covers the main checkout plus every linked worktree."""
    main = _checkout(tmp_path, "repo", linked=False)
    wt_a = _checkout(tmp_path, "repo-wt-a")
    wt_b = _checkout(tmp_path, "repo-wt-b")
    porcelain = (
        f"worktree {main}\nbranch refs/heads/master\n\n"
        f"worktree {wt_a}\nbranch refs/heads/feat/a\n\n"
        f"worktree {wt_b}\ndetached\n"
    )
    summary = project_diff_summary(
        main,
        runner=_worktree_runner(
            porcelain,
            {
                str(main): "1\t1\ta.py\n",
                str(wt_a): "40\t20\tb.py\n",
                str(wt_b): "0\t0\tc.py\n",
            },
        ),
    )
    assert summary is not None
    assert summary.stat == DiffStat(added=41, removed=21)
    # Only the checkouts with pending changes count as "being written".
    assert summary.dirty_count == 2
    assert len(summary.entries) == 3
    # Largest diff first, so the breakdown menu leads with the busiest worktree.
    assert summary.entries[0].label == "repo-wt-a"
    assert summary.entries[0].branch == "feat/a"
    assert summary.entries[0].is_main is False
    assert not summary.partial


def test_project_diff_summary_counts_main_checkout_once(tmp_path: Path):
    """The main worktree record must not be diffed and summed twice."""
    main = _checkout(tmp_path, "repo", linked=False)
    porcelain = f"worktree {main}\nbranch refs/heads/master\n"
    summary = project_diff_summary(
        main, runner=_worktree_runner(porcelain, {str(main): "5\t2\ta.py\n"})
    )
    assert summary is not None
    assert summary.stat == DiffStat(added=5, removed=2)
    assert [entry.is_main for entry in summary.entries] == [True]
    assert summary.entries[0].branch == "master"


def test_project_diff_summary_skips_missing_worktrees(tmp_path: Path):
    """A pruned worktree path is skipped instead of voiding the whole total."""
    main = _checkout(tmp_path, "repo", linked=False)
    gone = tmp_path / "repo-wt-gone"
    porcelain = (
        f"worktree {main}\nbranch refs/heads/master\n\n"
        f"worktree {gone}\nbranch refs/heads/feat/gone\n"
    )
    summary = project_diff_summary(
        main, runner=_worktree_runner(porcelain, {str(main): "3\t1\ta.py\n"})
    )
    assert summary is not None
    assert summary.stat == DiffStat(added=3, removed=1)
    assert len(summary.entries) == 1


def test_project_diff_summary_caps_worktree_scan(tmp_path: Path):
    """Beyond the cap the sweep stops and flags the total as partial."""
    main = _checkout(tmp_path, "repo", linked=False)
    wt_a = _checkout(tmp_path, "repo-wt-a")
    wt_b = _checkout(tmp_path, "repo-wt-b")
    porcelain = (
        f"worktree {main}\nbranch refs/heads/master\n\n"
        f"worktree {wt_a}\nbranch refs/heads/feat/a\n\n"
        f"worktree {wt_b}\nbranch refs/heads/feat/b\n"
    )
    summary = project_diff_summary(
        main,
        runner=_worktree_runner(
            porcelain,
            {str(main): "1\t0\ta.py\n", str(wt_a): "2\t0\tb.py\n",
             str(wt_b): "4\t0\tc.py\n"},
        ),
        max_worktrees=1,
    )
    assert summary is not None
    assert summary.stat == DiffStat(added=3, removed=0)
    assert summary.partial


def test_project_diff_summary_unusable_path_is_none(tmp_path: Path):
    """A non-checkout path yields no summary at all."""
    assert project_diff_summary(tmp_path / "nope") is None


def test_project_diff_summary_with_main_resums_without_resweeping(tmp_path: Path):
    """Folding a fresh main-checkout stat in keeps worktree totals intact."""
    main = _checkout(tmp_path, "repo", linked=False)
    wt_a = _checkout(tmp_path, "repo-wt-a")
    porcelain = (
        f"worktree {main}\nbranch refs/heads/master\n\n"
        f"worktree {wt_a}\nbranch refs/heads/feat/a\n"
    )
    summary = project_diff_summary(
        main,
        runner=_worktree_runner(
            porcelain, {str(main): "1\t1\ta.py\n", str(wt_a): "10\t0\tb.py\n"}
        ),
    )
    assert summary is not None
    updated = summary.with_main(DiffStat(added=7, removed=3))
    assert updated.stat == DiffStat(added=17, removed=3)
    assert updated.dirty_count == 2


def test_diff_stat_cache_upgrades_cold_fill_to_project_total(tmp_path: Path):
    """The cold fill is main-only; the background sweep adds the worktrees."""
    main = _checkout(tmp_path, "repo", linked=False)
    wt_a = _checkout(tmp_path, "repo-wt-a")
    porcelain = (
        f"worktree {main}\nbranch refs/heads/master\n\n"
        f"worktree {wt_a}\nbranch refs/heads/feat/a\n"
    )
    cache = ProjectDiffStatCache(
        ttl_seconds=60.0,
        runner=_worktree_runner(
            porcelain, {str(main): "1\t1\ta.py\n", str(wt_a): "40\t20\tb.py\n"}
        ),
    )
    cold = cache.get_summary(main)
    assert cold is not None and cold.partial
    assert cold.stat == DiffStat(added=1, removed=1)
    settled = _settle(cache, main)
    assert settled is not None and not settled.partial
    assert settled.stat == DiffStat(added=41, removed=21)
    assert settled.dirty_count == 2
