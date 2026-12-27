"""Tests for test_notes_mode: ctrl_c scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_ctrl_c_copies_every_marked_note(tmp_path):
    """Ctrl+C with a multi-selection copies the whole selection as one block."""
    clipboard = _ClipboardManagerSpy()
    controller, overlay, store = _controller(
        tmp_path, notes=["a", "b", "c"], clipboard_manager=clipboard
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c" (newest)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark c
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark b
    controller.handle(_event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True)
    # Same top-to-bottom, blank-line-joined format as a multi-note paste.
    assert _wait_for_copy(clipboard) == "c\n\nb"
    # Copying consumes nothing: the notes and the selection both survive.
    assert store.read_newest_first() == ["c", "b", "a"]
    assert controller._marked_ids == {
        entry.id for entry in store.read_entries_sorted() if entry.text in ("b", "c")
    }




def test_ctrl_c_copies_selected_note_to_clipboard(tmp_path):
    clipboard = _ClipboardManagerSpy()
    controller, overlay, store = _controller(
        tmp_path, notes=["first", "second"], clipboard_manager=clipboard
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)  # newest ("second") selected
    controller.handle(
        _event(ecodes.KEY_LEFTCTRL, 1), shift_down=set(), ctrl_down=True
    )
    controller.handle(
        _event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True
    )
    controller.handle(
        _event(ecodes.KEY_LEFTCTRL, 0), shift_down=set(), ctrl_down=False
    )
    assert _wait_for_copy(clipboard) == "second"




def test_ctrl_c_does_not_remove_note(tmp_path):
    clipboard = _ClipboardManagerSpy()
    controller, overlay, store = _controller(
        tmp_path, notes=["first", "second"], clipboard_manager=clipboard
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(
        _event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True
    )
    # The copy must not mutate the notes storage.
    assert _wait_for_copy(clipboard) == "second"
    assert store.read_newest_first() == ["second", "first"]
    assert controller.active is True




def test_ctrl_c_shows_confirmation_toast(tmp_path):
    """Verify successful copy feedback.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    clipboard = _ClipboardManagerSpy()
    notifier = _copy_notifier()
    controller, overlay, store = _controller(
        tmp_path,
        notes=["ship the release"],
        clipboard_manager=clipboard,
        copy_notifier=notifier,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(
        _event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True
    )
    notifier.wait_for_dismiss()
    toast = next(
        call[1] for call in notifier.overlay.calls if call[0] == "toast"
    )
    assert "Copied to clipboard" in toast
    assert "ship the release" in toast
    print(None)




def test_ctrl_c_is_silent_noop_without_clipboard(tmp_path):
    # Without a clipboard helper the key is swallowed but nothing is written.
    controller, overlay, store = _controller(
        tmp_path, notes=["only"], clipboard_manager=None
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    forward, binding, flush = controller.handle(
        _event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True
    )
    assert (forward, binding, flush) == (False, None, None)
    assert controller.active is True




def test_ctrl_c_works_in_used_history_view(tmp_path):
    clipboard = _ClipboardManagerSpy()
    controller, overlay, store = _controller(
        tmp_path,
        history=["archived task"],
        with_done_store=False,
        clipboard_manager=clipboard,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)  # active list
    controller.handle(_event(ecodes.KEY_HOME, 1), shift_down=set())  # used-notes view
    controller.handle(
        _event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True
    )
    assert _wait_for_copy(clipboard) == "archived task"




def test_ctrl_c_works_in_done_view(tmp_path):
    clipboard = _ClipboardManagerSpy()
    controller, overlay, store = _controller(
        tmp_path, done=["done task"], clipboard_manager=clipboard
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)  # active list
    controller.handle(_event(ecodes.KEY_HOME, 1), shift_down=set())  # done view
    controller.handle(
        _event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True
    )
    assert _wait_for_copy(clipboard) == "done task"




def test_ctrl_c_copies_full_multiline_note(tmp_path):
    clipboard = _ClipboardManagerSpy()
    controller, overlay, store = _controller(
        tmp_path, notes=["line one line two line three"], clipboard_manager=clipboard
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(
        _event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True
    )
    # The full stored text (all lines) is copied, not just the first line.
    assert _wait_for_copy(clipboard) == "line one line two line three"




def test_ctrl_c_toast_reports_failure(tmp_path):
    """Verify failed copy feedback.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    class _FailingClipboard:
        def write_text(self, text):
            """Simulate a rejected clipboard write.

            Parameters: self - clipboard double; text - private content.
            Returns: False.
            """
            print(f"self={object.__repr__(self)} text=<private>")
            print(False)
            return False

    notifier = _copy_notifier()
    controller, overlay, store = _controller(
        tmp_path,
        notes=["won't copy"],
        clipboard_manager=_FailingClipboard(),
        copy_notifier=notifier,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(
        _event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True
    )
    notifier.wait_for_dismiss()
    toast = next(
        call[1] for call in notifier.overlay.calls if call[0] == "toast"
    )
    assert "Copy failed" in toast
    print(None)
