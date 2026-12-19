"""Tests for test_notes_mode: shift scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_shift_enter_inserts_newline_and_saves_multiline_note(tmp_path):
    """Shift+Enter breaks the line inline; plain Enter still saves the note."""
    controller, _, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "ab")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=_SHIFT)
    assert controller.mode == "compose"  # newline did not save/close
    assert controller._editor.buffer == "ab\n"
    _type(controller, "cd")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_newest_first() == ["ab\ncd"]
    assert controller.active is False




def test_shift_down_range_selects_and_marks_done(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c" (newest)
    # Shift+↓ anchors the range on "c" and extends it to "b".
    controller.handle(_event(ecodes.KEY_DOWN), shift_down={ecodes.KEY_LEFTSHIFT})
    view = overlay.last_update()
    assert "☑ c" in view and "☑ b" in view and "☑ a" not in view
    forward, binding, flush = controller.handle(
        _event(TODO_DONE_KEYCODE), shift_down=set()
    )
    assert (forward, binding, flush) == (False, None, None)
    assert store.read_newest_first() == ["a"]
    assert sorted(controller.done_store.read_newest_first()) == ["b", "c"]




def test_shift_up_shrinks_range_and_esc_clears(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down={ecodes.KEY_LEFTSHIFT})
    controller.handle(_event(ecodes.KEY_DOWN), shift_down={ecodes.KEY_LEFTSHIFT})
    view = overlay.last_update()
    assert "☑ c" in view and "☑ b" in view and "☑ a" in view
    # Stepping back toward the anchor deselects the row just left.
    controller.handle(_event(ecodes.KEY_UP), shift_down={ecodes.KEY_LEFTSHIFT})
    view = overlay.last_update()
    assert "☑ c" in view and "☑ b" in view and "☑ a" not in view
    # A first Esc only clears the selection; the list stays open.
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert "☑" not in overlay.last_update()
    assert controller.active is True




def test_shift_left_demotes_every_selected_in_progress_note(tmp_path):
    """Shift+Left demotes all selected In Progress rows back to Todo."""
    controller, overlay, store = _controller(
        tmp_path, in_progress=["a", "b", "c"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=_SHIFT)

    controller.handle(_event(ecodes.KEY_LEFT), shift_down=_SHIFT)

    assert controller.in_progress_store.read_newest_first() == ["a"]
    assert sorted(store.read_newest_first()) == ["b", "c"]
    assert "☑" not in overlay.last_update()




def test_shift_delete_confirmation_permanently_drops_every_marked_note(tmp_path):
    """Shift+Delete arms one prompt covering all marks and drops them on Enter."""
    confirm = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path, notes=["a", "b", "c"], confirm_overlay=confirm
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark c
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark b
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=_SHIFT)
    # One prompt, counting the selection rather than naming a single note.
    assert "2 selected notes" in confirm.last_update()
    assert store.read_newest_first() == ["c", "b", "a"]
    # Esc keeps every marked note.
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert store.read_newest_first() == ["c", "b", "a"]
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=_SHIFT)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_newest_first() == ["a"]
    # Permanent delete never records the notes in the used archive.
    assert controller.history_store.read_newest_first() == []
    assert controller._marked_ids == set()




def test_shift_delete_requires_confirmation_before_permanent_removal(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c"
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=_SHIFT)
    assert store.read_newest_first() == ["c", "b", "a"]
    assert controller.history_store.read_newest_first() == []
    assert "enter-confirm" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert store.read_newest_first() == ["c", "b", "a"]
    assert controller.history_store.read_newest_first() == []
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=_SHIFT)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_newest_first() == ["b", "a"]
    assert controller.history_store.read_newest_first() == []




def test_shift_delete_shows_confirmation_popup_window(tmp_path):
    """Shift+Delete routes the prompt to a centred popup, not the bottom footer.

    With a dedicated ``confirm_overlay`` wired, the main notes list keeps its
    normal browse hint (no inline ``enter-confirm`` footer) while the popup
    window shows the danger confirmation, and it is hidden again on
    cancel/confirm.
    """
    confirm = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path, notes=["a", "b", "c"], confirm_overlay=confirm
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c"
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=_SHIFT)
    # The main list footer stays the normal browse hint.
    assert "enter-confirm" not in overlay.last_update()
    # The popup window was shown with the confirmation text.
    assert ("show", "", True) in confirm.calls
    assert "enter-confirm" in confirm.last_update()
    assert "esc-cancel" in confirm.last_update()
    assert "permanently delete" in confirm.last_update()
    # Esc cancels: note survives and the popup is hidden.
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert store.read_newest_first() == ["c", "b", "a"]
    assert confirm.calls[-1] == ("hide",)
    # Footer returns to the normal browse hint (no inline confirmation).
    assert "enter-confirm" not in overlay.last_update()
    # Re-arm and confirm with Enter: note is permanently removed, popup hidden.
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=_SHIFT)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_newest_first() == ["b", "a"]
    assert controller.history_store.read_newest_first() == []
    assert confirm.calls[-1] == ("hide",)




def test_shift_digit_does_not_select_model_or_project_in_browse_list(tmp_path):
    """Shift+digit is a pure no-op for slots: never a model, never a project."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    _seed_fable_astra_oa_presets(store)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.mode == "view"

    controller.handle(_event(ecodes.KEY_1), shift_down=_SHIFT)

    entry = store.read_entries_sorted()[0]
    # No agent preset/model was applied ...
    assert (entry.agent_harness, entry.agent_model, entry.agent_effort) == (
        None, None, None,
    )
    # ... and no project was assigned either, so Shift+digit stays a true no-op.
    assert entry.project is None
    assert controller.mode == "view"




def test_shift_w_opens_worktree_picker_and_assigns(tmp_path, monkeypatch):
    controller, overlay, store, _launcher, _root = _worktree_controller(
        tmp_path, monkeypatch
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_W), shift_down={ecodes.KEY_LEFTSHIFT})
    assert controller.mode == "worktree"
    text = overlay.updates[-1]
    assert "wt-new" in text and "master" in text
    # Detached worktree renders a placeholder branch and unknown age.
    assert "(detached)" in text and "?]" in text
    # Assign the second row (the main checkout).
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].agent_worktree == "/repo"




def test_shift_w_without_project_shows_hint(tmp_path, monkeypatch):
    import src.hotkey.notes_mode as notes_mode_module

    controller, overlay, _store, _launcher, _root = _repo_controller(tmp_path)
    import src.hotkey.notes_mode_screens as notes_screens_module

    for module in (notes_mode_module, notes_screens_module):
        monkeypatch.setattr(module, "list_repo_worktrees", lambda repo: [])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_W), shift_down={ecodes.KEY_LEFTSHIFT})
    assert controller.mode == "worktree"
    assert "no project" in overlay.updates[-1]
    # Esc returns to the browse list without touching the note.
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"




def test_shift_w_untagged_project_detours_to_repo_picker(tmp_path, monkeypatch):
    controller, overlay, store, _launcher, root = _worktree_controller(
        tmp_path, monkeypatch
    )
    store.set_project_path(store.read_projects()[0].id, None)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_W), shift_down={ecodes.KEY_LEFTSHIFT})
    assert controller.mode == "project_repo"
    # Cancelling the detour lands on the worktree hint, not back in the
    # picker (regression guard against an Esc loop).
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "worktree"
    assert "no tagged repo" in overlay.updates[-1]
    # Retag via the detour: tagging "web" then reopens the worktree list.
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_W), shift_down={ecodes.KEY_LEFTSHIFT})
    assert controller.mode == "project_repo"
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "worktree"
    assert store.read_projects()[0].path == str(root / "web")
    assert "wt-new" in overlay.updates[-1]




# -- Tags (Shift+G / Ctrl+Shift+G submenu, Alt+digit quick-tag) -------------


def test_shift_g_opens_tag_submenu_with_tooltip(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    assert controller.mode == "tag"
    text = overlay.last_update()
    assert "🏷 tag — task" in text
    assert "no tags yet — press a to add one" in text
    assert "a-add" in text and "alt+↑↓-reorder" in text and "←/esc-back" in text




def test_shift_digit_quick_tags_selected_note(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    _add_tag(controller, "a")
    _add_tag(controller, "b")
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())  # back to view
    controller.handle(_event(ecodes.KEY_2), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].tags == [store.read_tags()[1].id]




def test_shift_digit_toggles_tag_off_when_repressed(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    _add_tag(controller, "a")
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    controller.handle(_event(ecodes.KEY_1), shift_down=set(), alt_down=True)
    controller.handle(_event(ecodes.KEY_1), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].tags == []




def test_shift_left_on_in_progress_demotes_to_todo(tmp_path):
    controller, overlay, store = _controller(
        tmp_path, notes=["waiting"], in_progress=["active"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=_SHIFT)
    assert controller.in_progress_store.read_newest_first() == []
    assert store.read_newest_first() == ["active", "waiting"]
    assert "▶ active" in overlay.last_update()
    assert "Todo" in overlay.last_update()




def test_shift_left_on_blocked_returns_to_todo(tmp_path):
    controller, overlay, store = _controller(
        tmp_path, notes=["stay here"], blocked=["stuck"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "blocked":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=_SHIFT)
    assert controller.blocked_store.read_newest_first() == []
    assert {entry.text for entry in store.read_entries_sorted()} == {
        "stay here",
        "stuck",
    }
    assert _selected_line(overlay.last_update()) == "▶ stay here"




def test_shift_c_confirms_cursor_ready_prompt_copy_without_mutating_note(tmp_path):
    """Shift+C asks first, then copies a /goal prompt and keeps Notes open."""
    clipboard = _ClipboardManagerSpy()
    confirm = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path,
        notes=["ship the release"],
        clipboard_manager=clipboard,
        confirm_overlay=confirm,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(
        _event(ecodes.KEY_C, 1),
        shift_down={ecodes.KEY_LEFTSHIFT},
    )

    assert clipboard.calls == []
    assert controller._pending_prompt_copy is not None
    assert "enter-confirm" in confirm.last_update()

    controller.handle(_event(ecodes.KEY_ENTER, 1), shift_down=set())

    assert _wait_for_copy(clipboard) == "/goal ship the release"
    assert controller._pending_prompt_copy is None
    assert controller.active is True
    assert store.read_newest_first() == ["ship the release"]




@pytest.mark.parametrize("linked,ok", [(True, True), (True, False), (False, False)])
def test_shift_c_exports_linked_handoff_after_confirmation(tmp_path, monkeypatch, linked, ok):
    """A running note exports its session context, never the original note text."""
    from types import SimpleNamespace
    from src.hotkey import notes_mode_clipboard as clipboard_module

    clipboard = _ClipboardManagerSpy()
    controller, _, _ = _controller(
        tmp_path, notes=[], in_progress=["finish parser with quoted 'args'"],
        clipboard_manager=clipboard, confirm_overlay=RecordingOverlay(),
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    entry = controller.in_progress_store.read_entries_sorted()[0]
    before = controller.in_progress_store.path.read_bytes()
    controller.set_agent_session_provider(lambda note_id: "acc-source" if linked else None)
    workers = []
    controller._handoff_thread_runner = workers.append
    calls = []
    notifications = []
    controller.copy_notifier = SimpleNamespace(
        show_copy=lambda text, **kwargs: notifications.append(kwargs["success"]),
    )
    monkeypatch.setattr(
        clipboard_module, "invoke_acc_transfer",
        lambda argv: calls.append(argv) or SimpleNamespace(ok=ok, detail="failed"),
    )
    controller.handle(_event(ecodes.KEY_C, 1), shift_down=_SHIFT)
    assert calls == []
    assert workers == []
    controller.handle(_event(ecodes.KEY_ENTER, 1), shift_down=set())
    assert calls == []  # No subprocess work on the evdev thread.
    assert len(workers) == 1
    workers[0]()
    if linked:
        assert len(calls) == 1
        argv = calls[0]
        assert argv[:2] == ["agent-command-center", "transfer"]
        assert argv[argv.index("--source-session") + 1] == "acc-source"
        assert argv[argv.index("--note-text") + 1] == entry.text
        assert "--copy" in argv
        assert "--dry-run" not in argv
    else:
        assert calls == []
    assert clipboard.calls == []  # No fallback to the incomplete original prompt.
    assert notifications == ([] if ok else [False])  # ACC owns the success toast.
    assert controller.active is True
    assert controller.in_progress_store.path.read_bytes() == before




def test_shift_c_escape_cancels_cursor_ready_prompt_copy(tmp_path):
    """Esc cancels Shift+C without touching the clipboard or note store."""
    clipboard = _ClipboardManagerSpy()
    confirm = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path,
        notes=["keep this note"],
        clipboard_manager=clipboard,
        confirm_overlay=confirm,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_C, 1), shift_down={ecodes.KEY_LEFTSHIFT})

    controller.handle(_event(ecodes.KEY_ESC, 1), shift_down=set())

    assert clipboard.calls == []
    assert controller._pending_prompt_copy is None
    assert controller.active is True
    assert store.read_newest_first() == ["keep this note"]




def test_shift_r_on_done_note_arms_continue_for_the_minute_after_reset(tmp_path):
    reset_at = datetime.now(timezone.utc) + timedelta(hours=2, minutes=17, seconds=42)
    controller, _overlay = _done_note_ready_for_continue(tmp_path, reset_at=reset_at)

    controller.handle(_event(ecodes.KEY_R), shift_down={ecodes.KEY_LEFTSHIFT})

    entry = controller.done_store.read_entries_sorted()[0]
    due = entry.schedule_due_at()
    expected = reset_at.replace(second=0, microsecond=0) + timedelta(minutes=1)
    assert due is not None
    assert abs((due - expected).total_seconds()) < 5
    # Continue-resume never promotes the note out of done.
    assert controller.scheduled_store.read_entries_sorted() == []




def test_shift_r_twice_disarms_the_done_note(tmp_path):
    controller, _overlay = _done_note_ready_for_continue(tmp_path)

    controller.handle(_event(ecodes.KEY_R), shift_down={ecodes.KEY_LEFTSHIFT})
    assert controller.done_store.read_entries_sorted()[0].schedule_due_at() is not None

    controller.handle(_event(ecodes.KEY_R), shift_down={ecodes.KEY_LEFTSHIFT})
    assert controller.done_store.read_entries_sorted()[0].schedule_due_at() is None




def test_shift_r_without_linked_window_warns_and_does_not_arm(tmp_path):
    confirm = RecordingOverlay()
    controller, _overlay, _store = _controller(tmp_path, confirm_overlay=confirm)
    controller.done_store.add("orphan", agent_harness="cca")
    controller.set_reset_schedule_provider(
        _FakeResetProvider(reset_at=datetime.now(timezone.utc) + timedelta(hours=1))
    )
    controller._note_registry_link = lambda note_id: False
    controller.enter_done_view()

    controller.handle(_event(ecodes.KEY_R), shift_down={ecodes.KEY_LEFTSHIFT})

    assert "no agent window is linked" in confirm.last_update()
    assert controller.done_store.read_entries_sorted()[0].schedule_due_at() is None
