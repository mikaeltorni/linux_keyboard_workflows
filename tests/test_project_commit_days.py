"""Tests for the daily commit counts sent to the footer's activity graph."""

from __future__ import annotations

from pathlib import Path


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
