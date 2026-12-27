"""Tests for test_notes_mode: ctrl_v scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_ctrl_v_arms_paste_confirmation_at_bottom(tmp_path):
    clipboard = _PasteClipboardSpy("from clipboard")
    controller, overlay, _ = _controller(
        tmp_path, notes=["existing"], clipboard_manager=clipboard
    )
    pending = _arm_paste(controller, clipboard)
    assert pending is not None
    assert clipboard.reads == 1
    footer = _wait_for_paste_footer(overlay).splitlines()[-1]
    assert "paste text from clipboard" in footer
    assert "from clipboard" in footer
    assert "enter-confirm" in footer
    assert "esc-cancel" in footer




def test_ctrl_v_is_silent_noop_without_clipboard(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["existing"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    decision = controller.handle(
        _event(ecodes.KEY_V, 1), shift_down=set(), ctrl_down=True
    )
    assert decision == (False, None, None)
    assert controller._pending_paste is None
    assert controller.mode == "view"




def test_ctrl_v_arms_paste_confirmation_with_preview(tmp_path):
    clipboard = _ReadableClipboard("from the clipboard")
    controller, overlay, store = _controller(
        tmp_path, notes=["existing"], clipboard_manager=clipboard
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    forward, binding, flush = controller.handle(
        _event(ecodes.KEY_V, 1), shift_down=set(), ctrl_down=True
    )
    assert (forward, binding, flush) == (False, None, None)
    pending = _wait_for_paste_prompt(controller)
    assert pending is not None and pending["text"] == "from the clipboard"
    # The confirmation renders at the bottom of the list.
    last_line = _wait_for_paste_footer(overlay).splitlines()[-1]
    assert "paste text from clipboard" in last_line
    assert "from the clipboard" in last_line
    assert "enter-confirm" in last_line and "esc-cancel" in last_line




def test_ctrl_v_shows_confirmation_popup_window(tmp_path):
    """Ctrl+V uses the same centered confirmation popup as Shift+Delete.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from threading import Event

    clipboard = _ReadableClipboard("from the clipboard")
    confirm = RecordingOverlay()
    controller, overlay, _ = _controller(
        tmp_path,
        notes=["existing"],
        clipboard_manager=clipboard,
        confirm_overlay=confirm,
    )
    rendered = Event()
    update = confirm.update

    def record(text):
        """Signal only after the confirmation has rendered.

        Parameters: text - private confirmation body.
        Returns: None.
        """
        print("text=<private>")
        update(text)
        rendered.set()
        print(None)

    confirm.update = record
    controller.open_for_trigger(ecodes.KEY_DOWN)
    rendered.clear()
    controller.handle(_event(ecodes.KEY_V, 1), shift_down=set(), ctrl_down=True)

    assert rendered.wait(2)
    assert _wait_for_paste_prompt(controller) is not None
    assert ("show", "", True) in confirm.calls
    assert "paste text from clipboard" in confirm.last_update()
    assert "enter-confirm" in confirm.last_update()
    assert "esc-cancel" in confirm.last_update()
    assert "enter-confirm" not in overlay.last_update()

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert confirm.calls[-1] == ("hide",)

    rendered.clear()
    controller.handle(_event(ecodes.KEY_V, 1), shift_down=set(), ctrl_down=True)
    assert rendered.wait(2)
    assert _wait_for_paste_prompt(controller) is not None
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert confirm.calls[-1] == ("hide",)
    print(None)




def test_ctrl_v_empty_clipboard_is_silent_noop(tmp_path):
    clipboard = _ReadableClipboard("   ")
    controller, overlay, store = _controller(
        tmp_path, notes=["existing"], clipboard_manager=clipboard
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    forward, binding, flush = controller.handle(
        _event(ecodes.KEY_V, 1), shift_down=set(), ctrl_down=True
    )
    assert (forward, binding, flush) == (False, None, None)
    import time
    deadline = time.time() + 0.5
    while clipboard.reads == 0 and time.time() < deadline:
        time.sleep(0.01)
    time.sleep(0.05)
    assert controller._pending_paste is None
    assert controller.active is True




def test_ctrl_v_without_clipboard_is_silent_noop(tmp_path):
    controller, overlay, store = _controller(
        tmp_path, notes=["existing"], clipboard_manager=None
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    forward, binding, flush = controller.handle(
        _event(ecodes.KEY_V, 1), shift_down=set(), ctrl_down=True
    )
    assert (forward, binding, flush) == (False, None, None)
    assert controller._pending_paste is None




def test_ctrl_v_result_dropped_after_close(tmp_path):
    clipboard = _ReadableClipboard("late text")
    controller, overlay, store = _controller(
        tmp_path, notes=["existing"], clipboard_manager=clipboard
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_V, 1), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ESC, 1), shift_down=set())  # close list
    import time
    time.sleep(0.1)
    assert controller._pending_paste is None


def test_ctrl_v_cancel_during_render_preserves_restored_view(tmp_path):
    """Cancel a paste while its worker still holds a rendered preview.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from threading import Event, current_thread

    controller, overlay, store = _controller(
        tmp_path, notes=["existing"], clipboard_manager=_ReadableClipboard("pending")
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    render = controller._render_view
    ready, resume = Event(), Event()
    workers = []

    def paused_render():
        """Pause the first paste preview until the cancel key has rendered.

        Parameters: none.
        Returns: the captured overlay content.
        """
        print("parameters=none")
        body = render()
        if "paste text from clipboard" in body:
            workers.append(current_thread())
            ready.set()
            assert resume.wait(3)
        print("result=<private>")
        return body

    controller._render_view = paused_render
    controller.handle(_event(ecodes.KEY_V, 1), shift_down=set(), ctrl_down=True)
    try:
        assert ready.wait(2)
        controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
        restored = overlay.last_update()
        assert "paste text from clipboard" not in restored
    finally:
        resume.set()
    workers[0].join(timeout=2)
    assert not workers[0].is_alive()
    assert overlay.last_update() == restored
    assert controller._pending_paste is None
    assert store.read_newest_first() == ["existing"]
    print(None)
