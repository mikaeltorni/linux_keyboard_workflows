"""Tests for test_notes_mode: compose_live scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_compose_live_preview_lists_closest_notes_while_typing(tmp_path):
    """Typing an existing note shows the ranked matches under the editor.

    The user must see the 1.00 row *before* pressing Enter, not only in the
    live preview only.
    """
    controller, overlay, store = _controller(tmp_path, notes=["Add"])
    controller._dupecheck_interval = 0.0  # rescan on every keystroke
    controller._dupecheck_initial_delay = 0.0  # no first-scan grace period
    controller.open_for_trigger(ecodes.KEY_LEFT)  # compose
    _type(controller, "add")
    rendered = controller._render_compose()
    assert "1.00" in rendered
    assert "Add" in rendered




def test_compose_live_preview_is_throttled_by_dupecheck_interval(tmp_path):
    """Keystrokes inside the interval reuse the previous scan."""
    controller, overlay, store = _controller(tmp_path, notes=["Add"])
    controller._dupecheck_interval = 30.0
    controller._dupecheck_initial_delay = 0.0
    scans = []
    original = store.rank_similar_notes

    def counting(text, **kwargs):
        scans.append(text)
        return original(text, **kwargs)

    store.rank_similar_notes = counting  # type: ignore[assignment]
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "add")
    controller._render_compose()
    controller._render_compose()
    # Only the first keystroke scanned; the rest fall inside the 30s window.
    assert scans == ["a"]




def test_compose_live_preview_waits_for_the_initial_delay(tmp_path):
    """No scan runs until the initial delay elapses from the first keystroke."""
    controller, _overlay, store = _controller(tmp_path, notes=["Add"])
    controller._dupecheck_interval = 0.0
    controller._dupecheck_initial_delay = 5.0
    scans = []
    original = store.rank_similar_notes

    def counting(text, **kwargs):
        scans.append(text)
        return original(text, **kwargs)

    store.rank_similar_notes = counting  # type: ignore[assignment]
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "add")
    rendered = controller._render_compose()
    assert scans == []
    assert "first duplicate check in" in rendered
    # Pretend the user started writing more than the delay ago.
    controller._live_dupe_typing_started_at = time.monotonic() - 6.0
    rendered = controller._render_compose()
    assert scans == ["add"]
    assert "1.00" in rendered




def test_compose_live_preview_clears_on_empty_buffer(tmp_path):
    """Deleting the draft removes the preview block instead of pinning it."""
    controller, overlay, store = _controller(tmp_path, notes=["Add"])
    controller._dupecheck_interval = 0.0
    controller._dupecheck_initial_delay = 0.0
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "add")
    assert "1.00" in controller._render_compose()
    for _ in range(3):
        controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set())
    rendered = controller._render_compose()
    assert "1.00" not in rendered
    assert not controller._live_dupe_matches


def test_failed_live_duplicate_scan_is_reported(tmp_path):
    """A failing scan leaves its error for the status line and does not raise.

    Parameters: tmp_path - notes folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store = _controller(tmp_path, notes=["Add"])

    def fail(text, **kwargs):
        """Fail like a missing native program.

        Parameters: text - scanned text; kwargs - scan options.
        Returns: never.
        """
        print(f"text={text!r} kwargs={kwargs}")
        raise RuntimeError("scorer missing")

    store.rank_similar_notes = fail  # type: ignore[assignment]
    controller._run_live_duplicate_scan("add")
    assert controller._live_dupe_pending == ("add", None, "scorer missing")
    print(None)
