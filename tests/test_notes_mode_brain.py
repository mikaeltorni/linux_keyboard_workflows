"""Tests for test_notes_mode: brain scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_brain_dump_numbers_each_line_as_its_own_note(tmp_path):
    """The dump view lists every typed line as a numbered note-to-be."""
    controller, overlay, _ = _controller(tmp_path)
    controller.enter_brain_dump_compose()
    _type(controller, "milk")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=_SHIFT)
    _type(controller, "call bob")
    controller.overlay.update(controller._render_brain_dump())

    text = overlay.last_update()
    assert "1. milk" in text
    assert "2. call bob" in text




def test_brain_dump_header_counts_only_non_empty_lines(tmp_path):
    """The live count ignores blank separator lines, matching what gets saved."""
    controller, overlay, _ = _controller(tmp_path)
    controller.enter_brain_dump_compose()
    assert "0 notes" in overlay.last_update()

    _type(controller, "one")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=_SHIFT)
    # A blank line in the middle must not be counted or numbered.
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=_SHIFT)
    _type(controller, "two")
    controller.overlay.update(controller._render_brain_dump())

    text = overlay.last_update()
    assert "2 notes" in text
    assert "1. one" in text
    assert "2. two" in text
    assert "3." not in text




def test_brain_dump_view_drops_per_note_compose_chrome(tmp_path):
    """Priority/project/time hints belong to single notes, not to a dump."""
    controller, overlay, _ = _controller(tmp_path)
    controller.enter_brain_dump_compose()
    _type(controller, "x")
    controller.overlay.update(controller._render_brain_dump())

    text = overlay.last_update()
    assert "Ctrl+H/M/L priority" not in text
    assert "Ctrl+P project" not in text
    assert "Ctrl+T add time" not in text
    # Its own hint line still explains the two keys that do apply.
    assert "Shift+Enter next note" in text
    assert "Enter/Esc save all" in text




def test_brain_dump_view_keeps_the_caret_visible(tmp_path):
    """The caret must survive the numbering so typing stays trackable."""
    controller, overlay, _ = _controller(tmp_path)
    controller.enter_brain_dump_compose()
    _type(controller, "ab")
    controller.overlay.update(controller._render_brain_dump())

    assert "ab█" in overlay.last_update()




def test_brain_dump_empty_line_shows_a_placeholder_row(tmp_path):
    """A blank current line still renders a row so the caret has a home."""
    controller, overlay, _ = _controller(tmp_path)
    controller.enter_brain_dump_compose()

    text = overlay.last_update()
    assert "█" in text
    assert "0 notes" in text
