"""Tests for the per-day commit histogram behind the activity graph.

Covers :func:`commit_day_counts` (the single ``git log --date=short`` walk that
tallies commits per calendar day) and :class:`ProjectCommitDaysCache` (the TTL
wrapper that keeps that walk off the evdev/render thread, including the
``peek``/``prime`` contract the footer renderer relies on to never block).

Git is always injected as a stub runner: no test may reach a real repository.
"""

from __future__ import annotations

from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired

from src.notes.project_commits import (
    ProjectCommitDaysCache,
    commit_day_counts,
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
        if args[1] == "config":
            return CompletedProcess(args, 0, stdout="me@example.com\n", stderr="")
        return CompletedProcess(args, returncode, stdout=stdout, stderr="")

    return run


def test_commit_day_counts_tallies_repeated_dates(tmp_path: Path):
    """Each ``%cd`` line increments its day; idle days stay absent."""
    (tmp_path / ".git").mkdir()
    output = (
        "2026-09-09\tme@example.com\tother@example.com\n"
        "2026-09-09\tother@example.com\tme@example.com\n"
        "2026-09-07\tme@example.com\tme@example.com\n"
    )
    counts = commit_day_counts(tmp_path, runner=_runner(output))
    assert counts == {"2026-09-09": 2, "2026-09-07": 1}


def test_commit_day_counts_excludes_upstream_week_34(tmp_path: Path):
    """Upstream history does not invent work on otherwise idle weekdays."""
    (tmp_path / ".git").mkdir()
    output = "2026-08-16\tme@example.com\tother@example.com\n"
    output += "".join(
        f"2026-08-{day:02d}\tupstream@example.com\tupstream@example.com\n"
        for day in range(17, 23)
    )
    assert commit_day_counts(tmp_path, runner=_runner(output)) == {"2026-08-16": 1}


def test_commit_day_counts_requires_configured_identity(tmp_path: Path):
    """Without a local Git identity, unrelated history cannot be attributed."""
    (tmp_path / ".git").mkdir()

    def run(args, **kwargs):
        return CompletedProcess(
            args,
            1 if args[1] == "config" else 0,
            stdout="2026-08-17\tother@example.com\tother@example.com\n",
            stderr="",
        )

    assert commit_day_counts(tmp_path, runner=run) == {}


def test_commit_day_counts_asks_git_for_the_requested_window(tmp_path: Path):
    """The window size and short-date format reach the Git command line."""
    (tmp_path / ".git").mkdir()
    calls: list[list[str]] = []

    def run(args, **kwargs):
        calls.append(list(args))
        output = "me@example.com\n" if args[1] == "config" else ""
        return CompletedProcess(args, 0, stdout=output, stderr="")

    commit_day_counts(tmp_path, days=30, runner=run)
    assert calls == [
        ["git", "config", "--get", "user.email"],
        ["git", "log", "--since=30.days", "--date=short", "--format=%cd%x09%ae%x09%ce"],
    ]
    # A nonsensical window is clamped rather than passed through to Git.
    commit_day_counts(tmp_path, days=0, runner=run)
    assert "--since=1.days" in calls[3]


def test_commit_day_counts_default_covers_eighteen_graph_weeks(tmp_path: Path):
    """The cache fetches enough history to populate every visible column."""
    (tmp_path / ".git").mkdir()
    calls: list[list[str]] = []

    def run(args, **kwargs):
        calls.append(list(args))
        output = "me@example.com\n" if args[1] == "config" else ""
        return CompletedProcess(args, 0, stdout=output, stderr="")

    commit_day_counts(tmp_path, runner=run)

    assert "--since=84.days" in calls[1]


def test_commit_day_counts_is_best_effort(tmp_path: Path):
    """Pathless, non-checkout, failing, timing-out, and noisy Git all give {}."""

    def timeout_runner(args, **kwargs):
        raise TimeoutExpired(args, 1.0)

    assert commit_day_counts(None, runner=_runner("2026-09-09\n")) == {}
    assert commit_day_counts(tmp_path / "missing", runner=_runner("2026-09-09")) == {}
    (tmp_path / ".git").mkdir()
    assert commit_day_counts(tmp_path, runner=_runner("", returncode=128)) == {}
    assert commit_day_counts(tmp_path, runner=timeout_runner) == {}
    # Unparsable lines are dropped, not trusted as dates.
    assert commit_day_counts(tmp_path, runner=_runner("nonsense\n2026/09/09\n")) == {}


def test_commit_days_cache_cold_fill_then_serves_cached_counts(tmp_path: Path):
    """A cold miss runs Git once; a fresh entry is served without touching it."""
    (tmp_path / ".git").mkdir()
    calls: list[list[str]] = []

    def run(args, **kwargs):
        calls.append(list(args))
        output = "me@example.com\n" if args[1] == "config" else (
            "2026-09-09\tme@example.com\tme@example.com\n"
        )
        return CompletedProcess(args, 0, stdout=output, stderr="")

    cache = ProjectCommitDaysCache(ttl_seconds=300.0, runner=run)
    assert cache.get(tmp_path) == {"2026-09-09": 1}
    assert cache.get(tmp_path) == {"2026-09-09": 1}
    assert len(calls) == 2


def test_commit_days_cache_get_returns_a_private_copy(tmp_path: Path):
    """A caller mutating the returned histogram cannot corrupt the cache."""
    (tmp_path / ".git").mkdir()
    cache = ProjectCommitDaysCache(runner=_runner("2026-09-09\tme@example.com\tme@example.com\n"))
    counts = cache.get(tmp_path)
    counts["2026-09-09"] = 999
    assert cache.peek(tmp_path) == {"2026-09-09": 1}


def test_commit_days_cache_peek_never_runs_git(tmp_path: Path):
    """The render path reads only what already landed."""
    (tmp_path / ".git").mkdir()
    calls: list[list[str]] = []

    def run(args, **kwargs):  # pragma: no cover - must never be reached
        calls.append(list(args))
        return CompletedProcess(args, 0, stdout="2026-09-09\n", stderr="")

    cache = ProjectCommitDaysCache(runner=run)
    assert cache.peek(tmp_path) is None
    assert calls == []


def test_commit_days_cache_prime_schedules_without_blocking(tmp_path: Path):
    """``prime`` hands each missing path to a worker and returns immediately."""
    (tmp_path / ".git").mkdir()
    scheduled: list[object] = []
    cache = ProjectCommitDaysCache(
        runner=_runner("2026-09-09\tme@example.com\tme@example.com\n"),
        thread_factory=lambda target: scheduled.append(target),
    )
    cache.prime([tmp_path, None, "   "])
    # Only the real path is schedulable, and it is in flight, not computed.
    assert len(scheduled) == 1
    assert cache.peek(tmp_path) == {}
    # A second prime does not pile up another worker for an in-flight path.
    cache.prime([tmp_path])
    assert len(scheduled) == 1
    # Running the scheduled work lands the counts and notifies nothing else.
    scheduled[0]()
    assert cache.peek(tmp_path) == {"2026-09-09": 1}


def test_commit_days_cache_refresh_notifies_only_on_change(tmp_path: Path):
    """A background refresh repaints the overlay only when the counts moved."""
    (tmp_path / ".git").mkdir()
    entry = "2026-09-09\tme@example.com\tme@example.com\n"
    outputs = [entry, entry, entry + entry]
    repaints: list[int] = []

    def run(args, **kwargs):
        output = "me@example.com\n" if args[1] == "config" else outputs.pop(0)
        return CompletedProcess(args, 0, stdout=output, stderr="")

    cache = ProjectCommitDaysCache(
        runner=run,
        on_update=lambda: repaints.append(1),
        thread_factory=lambda target: target(),
    )
    cache.get(tmp_path)
    cache._refresh_one(str(Path(tmp_path).resolve()))
    assert repaints == []
    cache._refresh_one(str(Path(tmp_path).resolve()))
    assert repaints == [1]
    assert cache.peek(tmp_path) == {"2026-09-09": 2}


def test_commit_days_cache_invalidate_forces_a_re_read(tmp_path: Path):
    """Committing on the user's behalf must brighten today's cell at once."""
    (tmp_path / ".git").mkdir()
    cache = ProjectCommitDaysCache(runner=_runner("2026-09-09\tme@example.com\tme@example.com\n"))
    cache.get(tmp_path)
    cache.invalidate(tmp_path)
    assert cache.peek(tmp_path) is None
    cache.get(tmp_path)
    cache.invalidate()
    assert cache.peek(tmp_path) is None


def test_commit_days_cache_uncacheable_paths_return_empty():
    """Pathless and blank project paths never reach Git."""
    calls: list[list[str]] = []

    def run(args, **kwargs):  # pragma: no cover - defensive
        calls.append(list(args))
        return CompletedProcess(args, 0, stdout="", stderr="")

    cache = ProjectCommitDaysCache(runner=run)
    assert cache.get(None) == {}
    assert cache.get("   ") == {}
    assert cache.peek(None) is None
    assert calls == []


def test_footer_payload_sums_visible_projects_only(tmp_path: Path):
    """The footer aggregates every visible project's cached days, hidden ones out.

    Exercises the renderer's wire-up directly on
    :class:`NotesRenderingMixin` (the mixin reads only ``self._projects`` and
    the days cache here), so the aggregation is covered without building a
    whole controller.
    """
    from types import SimpleNamespace

    from src.hotkey.notes_mode_rendering import NotesRenderingMixin
    from src.overlay.notes_display import (
        _day_counts_from_commit_graph_payload,
    )

    class _Footer(NotesRenderingMixin):
        """Minimal host exposing just what the payload builder reads."""

        def __init__(self, projects, cache):
            self._projects = projects
            self._project_commit_days_cache = cache

    alpha = tmp_path / "alpha"
    beta = tmp_path / "beta"
    hidden = tmp_path / "hidden"
    for repo in (alpha, beta, hidden):
        repo.mkdir()
        (repo / ".git").mkdir()

    counts = {
        str(alpha.resolve()): {"2026-09-09": 2, "2026-09-08": 1},
        str(beta.resolve()): {"2026-09-09": 3},
        str(hidden.resolve()): {"2026-09-09": 99},
    }

    class _Cache:
        def peek(self, path):
            return counts.get(str(Path(path).resolve())) if path else None

    footer = _Footer(
        [
            SimpleNamespace(path=str(alpha), hidden=False),
            SimpleNamespace(path=str(beta), hidden=False),
            SimpleNamespace(path=str(hidden), hidden=True),
            SimpleNamespace(path=None, hidden=False),
        ],
        _Cache(),
    )
    decoded = _day_counts_from_commit_graph_payload(
        footer._commit_graph_payload_line()
    )
    assert decoded == {"2026-09-09": 5, "2026-09-08": 1}


def test_footer_payload_includes_configured_notes_repository(tmp_path: Path):
    """The aggregate workspace graph includes the separately synced notes Git repo."""
    from types import SimpleNamespace

    from src.hotkey.notes_mode_rendering import NotesRenderingMixin
    from src.overlay.notes_display import _day_counts_from_commit_graph_payload

    project = tmp_path / "project"
    notes_repo = tmp_path / "notes"
    counts = {
        str(project.resolve()): {"2026-09-24": 4},
        str(notes_repo.resolve()): {"2026-09-24": 116},
    }

    class _Cache:
        def peek(self, path):
            return counts.get(str(Path(path).resolve())) if path else None

    class _Footer(NotesRenderingMixin):
        def __init__(self):
            self._projects = [SimpleNamespace(path=str(project), hidden=False)]
            self.store = SimpleNamespace(
                sync=SimpleNamespace(
                    config=SimpleNamespace(mode="git", repo_dir=notes_repo)
                )
            )
            self._project_commit_days_cache = _Cache()

    decoded = _day_counts_from_commit_graph_payload(
        _Footer()._commit_graph_payload_line()
    )
    assert decoded == {"2026-09-24": 120}


def test_footer_payload_counts_tagged_notes_checkout_once(tmp_path: Path):
    """A notes repo already tagged as a project is not added a second time."""
    from types import SimpleNamespace

    from src.hotkey.notes_mode_rendering import NotesRenderingMixin
    from src.overlay.notes_display import _day_counts_from_commit_graph_payload

    notes_repo = tmp_path / "notes"
    counts = {str(notes_repo.resolve()): {"2026-09-24": 116}}

    class _Cache:
        def peek(self, path):
            return counts.get(str(Path(path).resolve())) if path else None

    class _Footer(NotesRenderingMixin):
        def __init__(self):
            self._projects = [SimpleNamespace(path=str(notes_repo), hidden=False)]
            self.store = SimpleNamespace(
                sync=SimpleNamespace(
                    config=SimpleNamespace(mode="git", repo_dir=notes_repo)
                )
            )
            self._project_commit_days_cache = _Cache()

    decoded = _day_counts_from_commit_graph_payload(
        _Footer()._commit_graph_payload_line()
    )
    assert decoded == {"2026-09-24": 116}


def test_notes_only_footer_primes_and_renders_notes_repository_graph(tmp_path: Path):
    """Notes activity remains visible when no project tags exist."""
    from types import SimpleNamespace

    from src.hotkey.notes_mode_projects import NotesProjectsMixin
    from src.hotkey.notes_mode_rendering import NotesRenderingMixin
    from src.overlay.notes_display import _day_counts_from_commit_graph_payload

    notes_repo = tmp_path / "notes"
    counts = {str(notes_repo.resolve()): {"2026-09-24": 116}}
    primed: list[list[Path | str | None]] = []

    class _Cache:
        def prime(self, paths):
            primed.append(list(paths))

        def peek(self, path):
            return counts.get(str(Path(path).resolve())) if path else None

    class _Footer(NotesProjectsMixin, NotesRenderingMixin):
        def __init__(self):
            self._projects = []
            self.store = SimpleNamespace(
                sync=SimpleNamespace(
                    config=SimpleNamespace(mode="git", repo_dir=notes_repo)
                )
            )
            self._project_commit_days_cache = _Cache()

        def _completion_max_line_chars(self):
            return 120

    footer = _Footer()
    lines = footer._render_completion_footer()

    assert primed == [[notes_repo]]
    assert len(lines) == 1
    assert _day_counts_from_commit_graph_payload(lines[0]) == {
        "2026-09-24": 116
    }


def test_footer_payload_empty_while_the_cache_is_cold(tmp_path: Path):
    """A cold cache emits no payload, so the footer renders exactly as before."""
    from types import SimpleNamespace

    from src.hotkey.notes_mode_rendering import NotesRenderingMixin

    class _Footer(NotesRenderingMixin):
        def __init__(self, projects, cache):
            self._projects = projects
            self._project_commit_days_cache = cache

    class _ColdCache:
        def peek(self, path):
            return None

    footer = _Footer(
        [SimpleNamespace(path=str(tmp_path), hidden=False)], _ColdCache()
    )
    assert footer._commit_graph_payload_line() == ""


def test_footer_payload_adds_net_positive_stars_for_visible_repositories(tmp_path: Path):
    """The workspace graph combines cached commits with the activity log."""
    from types import SimpleNamespace

    from src.hotkey.notes_mode_rendering import NotesRenderingMixin
    from src.notes.notes_store import GithubActivityEntry
    from src.overlay.notes_display import _activity_counts_from_commit_graph_payload

    class _Footer(NotesRenderingMixin):
        def __init__(self):
            self._projects = [SimpleNamespace(path=str(tmp_path), hidden=False)]
            self._project_commit_days_cache = SimpleNamespace(
                peek=lambda _path: {"2026-09-18": 4}
            )
            self._project_github_stats_cache = SimpleNamespace(
                get=lambda _path: SimpleNamespace(repo_slug="owner/repo")
            )
            self._github_activity_entries = (
                GithubActivityEntry(
                    "starred", "owner/repo", "alice",
                    "2026-09-18T10:00:00+00:00", "now",
                ),
            )

    payload = _activity_counts_from_commit_graph_payload(
        _Footer()._commit_graph_payload_line()
    )
    assert payload == ({"2026-09-18": 4}, {"2026-09-18": 1}, {})


def test_project_graph_uses_only_its_own_token_totals(tmp_path: Path):
    from types import SimpleNamespace

    from src.hotkey.notes_mode_rendering import NotesRenderingMixin
    from src.overlay.notes_display import _commit_graph_row_activity_fields

    project = tmp_path / "alpha"
    other = tmp_path / "beta"

    class _ProjectGraph(NotesRenderingMixin):
        _project_commit_days_cache = SimpleNamespace(peek=lambda path: {})
        _project_github_stats_cache = SimpleNamespace(get=lambda path: None)
        _daily_token_cache = SimpleNamespace(
            peek_project=lambda path: {"2026-09-24": 100} if path == str(project) else {}
        )

    graph = _ProjectGraph()
    payload = graph._project_commit_graph_payload(
        SimpleNamespace(path=str(project), hidden=False), indent=3
    )
    assert _commit_graph_row_activity_fields(payload) == (3, {}, {}, {"2026-09-24": 100})
    assert graph._project_commit_graph_payload(
        SimpleNamespace(path=str(other), hidden=False), indent=3
    ) == ""
