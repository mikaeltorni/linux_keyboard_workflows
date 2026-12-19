"""Tests for test_notes_mode: night scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_night_mode_moon_glyph_renders_right_of_project_square(tmp_path):
    """A tagged, night-mode note shows the moon immediately right of the square."""
    controller, overlay, store = _controller(tmp_path, notes=["ship it"])
    project = store.add_project("web", (10, 20, 30))
    store.set_project_at(0, project.id)
    store.update_text_and_metadata_at(
        0, "ship it", deadline=None, notify=False, priority=None,
        project=project.id, daily=False, tags=[], night_mode=True,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    text = overlay.last_update()

    assert NIGHT_MODE_MARKER in text
    square_index = text.index(PROJECT_ROW_MARKER)
    moon_index = text.index(NIGHT_MODE_MARKER)
    assert moon_index > square_index




def test_night_mode_launch_appends_autonomous_suffix(tmp_path):
    """Alt+Enter on a configured, night-mode todo insta-sends with the suffix.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.update_text_and_metadata_at(
        0, "ship it", deadline=None, notify=True, priority=None,
        project=project.id, daily=False, tags=[], agent_harness="ca",
        agent_model="gpt-6-astra", agent_effort="high", night_mode=True,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True)

    launcher.assert_called_once()
    argv = launcher.call_args.args[0]
    assert argv[-1].endswith(STARTUP_SUFFIX + NIGHT_MODE_PROMPT_SUFFIX)
    assert argv[-1].count(NIGHT_MODE_PROMPT_SUFFIX) == 1
    assert "not ask any questions" in argv[-1].lower()
    assert "overnight" in argv[-1].lower()
    assert "morning" in argv[-1].lower()
    assert NIGHT_MODE_PROMPT_SUFFIX not in argv[0]
    print(None)




def test_night_mode_key_applies_to_all_marked_notes(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down={ecodes.KEY_LEFTSHIFT})
    controller.handle(_event(ecodes.KEY_K), shift_down=set())
    flags = {e.text: e.night_mode for e in store.read_entries_sorted()}
    assert flags["b"] is True
    assert flags["c"] is True
    assert flags["a"] is False
