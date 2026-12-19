"""Shared helpers for tests/test_notes_mode_*.py (split from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401



# -- Natural-language date prompt ("p" inside the date editor) ---------------

def _open_event_popup(tmp_path, note="meeting"):
    """Open the modal event date editor on a single note."""
    controller, overlay, store = _controller(tmp_path, notes=[note])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert controller._date_editor_popup["kind"] == "event"
    return controller, overlay, store




class _StubDatePhraseService:
    """Date parser that only ever answers through the (stubbed) model."""

    def __init__(self, result):
        self.result = result
        self.calls = []

    def parse(self, phrase, *, kind, now=None, allow_model=True, **kwargs):
        self.calls.append((phrase, kind, allow_model))
        if not allow_model:
            return DatePhraseResult(status=STATUS_UNPARSED, detail="offline")
        return self.result




def _workspace_top_setup(tmp_path, *, workspace=2):
    """Build a controller whose In Progress block spans two workspaces.

    The newest-first store order puts the *other* desktop's task first, so any
    reordering the pinning performs is visible in the rendered list.

    Args:
        tmp_path: Pytest temporary directory for the notes document.
        workspace: Desktop the "mine" task's project is assigned to.

    Returns:
        ``(controller, overlay, store)`` with "mine" tagged to a project on
        ``workspace`` and "theirs" tagged to a project on another desktop.
    """
    controller, overlay, store = _controller(
        tmp_path, in_progress=["mine", "theirs"]
    )
    mine_project = store.add_project("mine-project", (10, 20, 30))
    other_project = store.add_project("other-project", (40, 50, 60))
    store.set_project_workspace(mine_project.id, workspace)
    store.set_project_workspace(other_project.id, (workspace % 10) + 1)
    in_progress = controller.in_progress_store
    for text, project_id in (
        ("mine", mine_project.id),
        ("theirs", other_project.id),
    ):
        index = next(
            i
            for i, entry in enumerate(in_progress.read_entries_sorted())
            if entry.text == text
        )
        in_progress.set_project_at(index, project_id)
    return controller, overlay, store




@pytest.fixture
def session_placement(monkeypatch):
    """Capture workspace placement for nonvisual session reopen tests.

    Parameters: monkeypatch - dependency fixture.
    Returns: captured placement calls, each targeting default workspace six.
    """
    print(f"monkeypatch={monkeypatch}")
    calls = []
    monkeypatch.setattr("src.hotkey.notes_mode_agent_launch.switch_to_workspace", lambda workspace, **kwargs: calls.append(("switch", workspace)) or True)
    monkeypatch.setattr("src.hotkey.notes_mode_agent_launch.move_window_to_workspace", lambda window, workspace, **kwargs: calls.append((window, workspace)) or True)
    print(calls)
    yield calls
    assert all(workspace == 6 for window, workspace in calls)
    print(None)




def _autopush_footer_controller(tmp_path, monkeypatch, auto_push, auto_commit=True):
    """Build a notes overlay with isolated Git settings and deterministic counts.

    Parameters: tmp_path - scratch root; monkeypatch - patch fixture;
        auto_push - configured flag; auto_commit - configured commit gate.
    Returns: controller, overlay, settings path.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}, auto_push={auto_push}, auto_commit={auto_commit}")
    from src.notes.git_sync import NotesGitConfig, NotesGitSync
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    config = tmp_path / "notes-git.conf"
    config.write_text(f"mode=git\nrepo_dir={repo}\nrepo_slug=test/notes\nauto_commit={str(auto_commit).lower()}\nauto_push={str(auto_push).lower()}\n")
    monkeypatch.setattr("src.hotkey.notes_mode_rendering.format_relative_age", lambda elapsed: "0s")
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    store.sync = NotesGitSync(NotesGitConfig.load(config), logger=MagicMock())
    monkeypatch.setattr(controller, "_project_completion_rows", lambda: [(1, "alpha", "aabbcc", 40, 4, 10, 5)])
    monkeypatch.setattr(controller, "_completion_max_line_chars", lambda: 240)
    monkeypatch.setattr(controller, "_commit_graph_payload_line", lambda: "")
    monkeypatch.setattr(controller, "_local_unpushed_commit_total", lambda: 5)
    monkeypatch.setattr(controller, "_public_unpushed_total", lambda: 2)
    monkeypatch.setattr(controller, "_off_main_commit_total", lambda: 3)
    result = controller, overlay, config
    print(result)
    return result
