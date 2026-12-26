"""Controller-level tests for the In Progress "commits behind master" badges.

Covers the wiring rather than the Git math (see ``test_worktree_behind``): that
the badge reaches the rendered active list, that its color ramp normalizes over
the rows currently listed, and that rows without a worktree are untouched.
"""

from __future__ import annotations

import re
import threading
from dataclasses import replace
from unittest.mock import MagicMock

from evdev import InputEvent, ecodes

from src.hotkey.notes_mode import NotesModeController
from src.notes.notes_store import NotesStore
from src.notes.worktree_behind import WorktreeBehindCache
from src.overlay.notes_display import BEHIND_GLYPH


class _Overlay:
    """Minimal overlay double: the render tests only need ``update`` to exist."""

    def __init__(self) -> None:
        self.texts: list[str] = []

    def show(self, initial_text="", centered=False) -> None:
        self.texts.append(initial_text)

    def update(self, text) -> None:
        self.texts.append(text)

    def hide(self) -> None:
        pass


def _controller(tmp_path, in_progress):
    """Return a controller whose In Progress list holds ``in_progress`` notes.

    Each controller gets its own store directory so two controllers built from
    one ``tmp_path`` (used to compare color ramps across differently sized
    lists) do not share a notes file.
    """
    root = tmp_path / f"store-{len(list(tmp_path.iterdir()))}"
    root.mkdir()
    path = root / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    in_progress_store = NotesStore(path=path, collection="in_progress_notes")
    for note in in_progress:
        in_progress_store.add(note)
    translator = MagicMock()
    translator.keycode_to_char.side_effect = lambda code: None
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    controller = NotesModeController(
        store=store,
        translator=translator,
        overlay=_Overlay(),
        in_progress_store=in_progress_store,
    )
    controller._reload_active_lists()
    # The list only paints rows that have been "revealed" (normally done by
    # ``activate``); reveal everything so every row reaches ``_render_note_row``.
    controller.revealed = max(len(in_progress), 1)
    # Never let a render schedule real Git for these synthetic paths.
    controller._worktree_behind_cache = WorktreeBehindCache(
        thread_factory=lambda target: None
    )
    return controller


def _assign_worktrees(controller, tmp_path, behind_by_index):
    """Give each In Progress entry a worktree path and a seeded behind-count."""
    entries = []
    for index, entry in enumerate(controller.in_progress_entries):
        worktree = str(tmp_path / f"wt-{index}")
        entries.append(replace(entry, agent_worktree=worktree))
        controller._worktree_behind_cache.put(worktree, behind_by_index[index])
    controller.in_progress_entries = entries


# The ``↓ more`` scroll hint also uses a down arrow, so badges are matched as
# "arrow immediately followed by digits" rather than by the glyph alone.
_BADGE_RE = re.compile(f"{BEHIND_GLYPH}(\\d+)")


def _badge_counts(rendered: str) -> list[int]:
    """Return every behind-count drawn in a rendered list, in row order."""
    return [int(match) for match in _BADGE_RE.findall(rendered)]


def test_behind_badge_renders_the_count_for_each_worktree_row(tmp_path):
    controller = _controller(tmp_path, ["alpha task", "beta task"])
    _assign_worktrees(controller, tmp_path, {0: 4, 1: 11})
    counts = _badge_counts(controller._render_active_view())
    assert counts == [4, 11]


def test_browse_arrow_redraws_reuse_loaded_projects_with_behind_badges(tmp_path):
    """Check public arrow navigation with an In Progress badge and cached projects.

    Parameters: tmp_path - isolated notes and project directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller = _controller(tmp_path, ["alpha task", "beta task"])
    controller.overlay.set_color = MagicMock()
    project = controller.store.add_project(name="scrolling", color=(10, 20, 30))
    controller.store.set_project_path(project.id, str(tmp_path))
    for index in range(2):
        controller.in_progress_store.set_project_at(index, project.id)
    controller._worktree_behind_cache.put(str(tmp_path), 7)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert _badge_counts(controller.overlay.texts[-1]) == [7, 7]
    controller.store.read_projects = MagicMock(wraps=controller.store.read_projects)
    cache = controller._worktree_behind_cache
    cache.peek = MagicMock(wraps=cache.peek)

    for key in (ecodes.KEY_DOWN, ecodes.KEY_UP) * 4:
        controller.handle(InputEvent(0, 0, ecodes.EV_KEY, key, 2), shift_down=set())

    assert _badge_counts(controller.overlay.texts[-1]) == [7, 7]
    controller.store.read_projects.assert_not_called()
    assert cache.peek.call_count == 8
    print(None)


def test_behind_badge_scale_uses_the_listed_rows(tmp_path):
    """The worst row on screen is full red; the same count is greener beside a bigger one."""
    controller = _controller(tmp_path, ["alpha task", "beta task"])
    _assign_worktrees(controller, tmp_path, {0: 5, 1: 100})
    controller._refresh_worktree_behind_scale()
    assert controller._behind_scale_max == 100
    mild = controller._worktree_behind_badge(controller.in_progress_entries[0])

    solo = _controller(tmp_path, ["alpha task"])
    _assign_worktrees(solo, tmp_path, {0: 5})
    solo._refresh_worktree_behind_scale()
    assert solo._behind_scale_max == 5
    alone = solo._worktree_behind_badge(solo.in_progress_entries[0])

    assert BEHIND_GLYPH + "5" in mild
    assert BEHIND_GLYPH + "5" in alone
    # Same count, different company: worst-on-screen is redder than mid-ramp.
    assert mild != alone


def test_rows_without_a_worktree_get_no_badge(tmp_path):
    controller = _controller(tmp_path, ["no worktree here"])
    controller._refresh_worktree_behind_scale()
    assert controller._behind_by_note_id == {}
    assert controller._behind_scale_max == 0
    assert _badge_counts(controller._render_active_view()) == []


def test_level_worktrees_get_no_badge(tmp_path):
    controller = _controller(tmp_path, ["alpha task"])
    _assign_worktrees(controller, tmp_path, {0: 0})
    assert _badge_counts(controller._render_active_view()) == []


def test_unknown_counts_render_nothing_until_they_land(tmp_path):
    controller = _controller(tmp_path, ["alpha task"])
    _assign_worktrees(controller, tmp_path, {0: None})
    assert _badge_counts(controller._render_active_view()) == []
    controller._worktree_behind_cache.put(
        controller.in_progress_entries[0].agent_worktree, 3
    )
    assert _badge_counts(controller._render_active_view()) == [3]


def test_behind_update_callback_repaints_only_the_active_browse_list(
    tmp_path, monkeypatch
):
    scheduled = []

    class _FakeTimer:
        def __init__(self, _interval, target):
            self.target = target
            self.daemon = False

        def start(self):
            scheduled.append(self)

        def cancel(self):
            pass

    monkeypatch.setattr(threading, "Timer", _FakeTimer)
    controller = _controller(tmp_path, ["alpha task"])
    controller.active = False
    controller._on_browse_git_cache_update()
    assert controller.overlay.texts == []
    assert scheduled == []
    controller.active = True
    controller.mode = "view"
    controller.list_kind = "active"
    controller._on_browse_git_cache_update()
    assert len(scheduled) == 1
    controller._browse_git_repaint_last_update_at = 0.0
    scheduled[0].target()
    assert controller.overlay.texts, "browse list should repaint when counts land"


class _Session:
    """Live-session double carrying the linkage the monitor publishes."""

    def __init__(self, note_id: str, project_path: str) -> None:
        self.note_id = note_id
        self.project_path = project_path


def _tag_project(controller, path):
    """Tag every In Progress entry and load the project used by the browse view.

    Parameters: controller - isolated Notes controller; path - project checkout.
    Returns: the new project.
    """
    print(f"controller={controller} path={path}")
    project = controller.store.add_project(name="proj", color=(10, 20, 30))
    controller.store.set_project_path(project.id, str(path))
    controller._projects = controller.store.read_projects()
    controller.in_progress_entries = [
        replace(entry, project=project.id)
        for entry in controller.in_progress_entries
    ]
    print(project)
    return project


def test_live_session_worktree_scores_a_note_that_was_never_pinned(tmp_path):
    controller = _controller(tmp_path, ["alpha task"])
    entry = controller.in_progress_entries[0]
    worktree = str(tmp_path / "wt-live")
    controller.set_review_session_provider(lambda: [_Session(entry.id, worktree)])
    controller._worktree_behind_cache.put(worktree, 7)
    assert _badge_counts(controller._render_active_view()) == [7]


def test_assigned_worktree_outranks_the_live_session(tmp_path):
    controller = _controller(tmp_path, ["alpha task"])
    _assign_worktrees(controller, tmp_path, {0: 4})
    entry = controller.in_progress_entries[0]
    session_path = str(tmp_path / "wt-session")
    controller.set_review_session_provider(
        lambda: [_Session(entry.id, session_path)]
    )
    controller._worktree_behind_cache.put(session_path, 99)
    assert _badge_counts(controller._render_active_view()) == [4]


def test_session_for_another_note_is_ignored(tmp_path):
    controller = _controller(tmp_path, ["alpha task"])
    stranger = str(tmp_path / "wt-stranger")
    controller.set_review_session_provider(
        lambda: [_Session("some-other-note", stranger)]
    )
    controller._worktree_behind_cache.put(stranger, 12)
    assert _badge_counts(controller._render_active_view()) == []


def test_project_checkout_scores_a_note_with_no_worktree_or_session(tmp_path):
    controller = _controller(tmp_path, ["alpha task"])
    repo = tmp_path / "repo-wt"
    repo.mkdir()
    _tag_project(controller, repo)
    controller._worktree_behind_cache.put(str(repo), 2)
    assert _badge_counts(controller._render_active_view()) == [2]


def test_a_failing_session_provider_falls_back_to_the_project(tmp_path):
    controller = _controller(tmp_path, ["alpha task"])
    repo = tmp_path / "repo-fallback"
    repo.mkdir()
    _tag_project(controller, repo)
    controller._worktree_behind_cache.put(str(repo), 5)

    def _boom():
        raise RuntimeError("monitor gone")

    controller.set_review_session_provider(_boom)
    assert _badge_counts(controller._render_active_view()) == [5]


def _publish_title(controller, worktree_name, project_name="proj"):
    """Give the sole In Progress entry the ACC title a launch would persist."""
    entry = controller.in_progress_entries[0]
    title = f"{entry.text} - {project_name} - {worktree_name}"
    controller.in_progress_entries = [replace(entry, agent_task=title)]
    return controller.in_progress_entries[0]


def test_published_title_scores_a_note_whose_agent_has_exited(tmp_path):
    """The parked-task case: no pin, no live session, just the stored title."""
    controller = _controller(tmp_path, ["alpha task"])
    repo = tmp_path / "projects" / "proj"
    worktree = tmp_path / "projects" / ".worktrees" / "proj-wt-alpha"
    worktree.mkdir(parents=True)
    _tag_project(controller, repo)
    _publish_title(controller, "proj-wt-alpha")
    controller._worktree_behind_cache.put(str(worktree), 42)
    assert _badge_counts(controller._render_active_view()) == [42]


def test_published_title_falls_back_to_the_projects_root(tmp_path):
    """An untagged note still resolves against the configured projects root."""
    controller = _controller(tmp_path, ["alpha task"])
    worktree = tmp_path / "roots" / ".worktrees" / "proj-wt-rooted"
    worktree.mkdir(parents=True)
    controller.projects_root = str(tmp_path / "roots")
    _publish_title(controller, "proj-wt-rooted")
    controller._worktree_behind_cache.put(str(worktree), 8)
    assert _badge_counts(controller._render_active_view()) == [8]


def test_live_session_outranks_the_published_title(tmp_path):
    """A running agent's actual directory beats where it was launched."""
    controller = _controller(tmp_path, ["alpha task"])
    repo = tmp_path / "projects" / "proj"
    worktree = tmp_path / "projects" / ".worktrees" / "proj-wt-alpha"
    worktree.mkdir(parents=True)
    _tag_project(controller, repo)
    entry = _publish_title(controller, "proj-wt-alpha")
    live = str(tmp_path / "wt-live")
    controller.set_review_session_provider(lambda: [_Session(entry.id, live)])
    controller._worktree_behind_cache.put(str(worktree), 42)
    controller._worktree_behind_cache.put(live, 3)
    assert _badge_counts(controller._render_active_view()) == [3]


def test_a_pruned_worktree_name_falls_back_to_the_project(tmp_path):
    """A deleted checkout must not silently score as the project's own lag."""
    controller = _controller(tmp_path, ["alpha task"])
    repo = tmp_path / "projects" / "proj-wt-tagged"
    repo.mkdir(parents=True)
    _tag_project(controller, repo)
    _publish_title(controller, "proj-wt-deleted")
    controller._worktree_behind_cache.put(str(repo), 6)
    assert _badge_counts(controller._render_active_view()) == [6]


def test_a_title_naming_the_live_checkout_scores_the_project(tmp_path):
    """``no worktree`` means the agent ran at the project root."""
    controller = _controller(tmp_path, ["alpha task"])
    repo = tmp_path / "projects" / "proj-wt-tagged"
    repo.mkdir(parents=True)
    _tag_project(controller, repo)
    _publish_title(controller, "no worktree")
    controller._worktree_behind_cache.put(str(repo), 9)
    assert _badge_counts(controller._render_active_view()) == [9]


def test_worktree_paths_are_resolved_once_not_once_per_paint(tmp_path):
    controller = _controller(tmp_path, ["alpha task"])
    repo = tmp_path / "projects" / "proj"
    worktree = tmp_path / "projects" / ".worktrees" / "proj-wt-alpha"
    worktree.mkdir(parents=True)
    _tag_project(controller, repo)
    _publish_title(controller, "proj-wt-alpha")
    controller._worktree_behind_cache.put(str(worktree), 4)
    for _ in range(3):
        assert _badge_counts(controller._render_active_view()) == [4]
    assert list(controller._behind_worktree_path_cache.values()) == [str(worktree)]
