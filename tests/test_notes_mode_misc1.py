"""Tests for test_notes_mode: misc1 scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_side_menu_push_key_is_documented():
    """The side-menu P binding stays discoverable in the notes F1 catalog."""
    from src.hotkey.notes_keymap import REVIEW_PUSH_KEYCODE

    assert REVIEW_PUSH_KEYCODE == ecodes.KEY_P
    _assert_help_documents("P (side menu)", "without moving the task to Done")




def test_focused_in_progress_window_marks_and_selects_its_note(tmp_path):
    from src.overlay.notes_display import format_notes_overlay_text, notes_overlay_markup

    controller, overlay, _store = _controller(
        tmp_path, notes=["Todo item"], in_progress=["Focused agent"]
    )
    focused_entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.set_focused_note_id_provider(lambda: focused_entry.id)

    controller.enter_view(from_top=False, paginated=False)

    plain, markup = notes_overlay_markup(
        format_notes_overlay_text(overlay.last_update(), 160)
    )
    focused_row = next(line for line in plain.splitlines() if "Focused agent" in line)
    todo_row = next(line for line in plain.splitlines() if "Todo item" in line)
    assert "┃" in focused_row
    assert "┃" not in todo_row
    assert "#00ffe6" in markup
    assert controller._entry_at_unified_index(controller.cursor).id == focused_entry.id




def test_focused_window_change_moves_notes_caret_to_new_note(tmp_path):
    controller, _overlay, _store = _controller(
        tmp_path, in_progress=["First agent", "Second agent"]
    )
    entries = controller.in_progress_store.read_entries_sorted()
    focused_id = [entries[0].id]
    controller.set_focused_note_id_provider(lambda: focused_id[0])

    controller.enter_view(from_top=True, paginated=False)
    focused_id[0] = entries[1].id
    controller.request_focused_note_refresh()
    controller.drain_focused_note_refresh()

    assert controller._entry_at_unified_index(controller.cursor).id == entries[1].id




def test_i_opens_card_image_manager_and_delete_requires_confirmation(tmp_path):
    confirm = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path, notes=["card"], confirm_overlay=confirm
    )
    entry = store.read_entries_sorted()[0]
    assert store.add_image_by_id(entry.id, "b" * 32 + ".png")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    # Untagged note: plain I still opens images.
    controller.handle(_event(ecodes.KEY_I), shift_down=set())

    assert controller.mode == "images"
    assert "🖼 card images" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller.mode == "image_confirm"
    assert "remove image" in confirm.last_update()




def test_image_manager_payload_contains_thumbnail_path_for_attached_card(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["card"])
    entry = store.read_entries_sorted()[0]
    image_name = "c" * 32 + ".png"
    assert store.add_image_by_id(entry.id, image_name)
    manager = CardImageManager(notes_path=store.path)
    manager.path_for(image_name).parent.mkdir(parents=True, exist_ok=True)
    manager.path_for(image_name).write_bytes(b"png")
    controller.image_manager = manager
    controller.open_for_trigger(ecodes.KEY_DOWN)

    # Untagged note uses plain I for images (project-tagged notes use Shift+I).
    controller.handle(_event(ecodes.KEY_I), shift_down=set())

    assert str(manager.path_for(image_name)) in overlay.last_update()




def test_up_down_move_between_lines_of_a_multiline_draft(tmp_path):
    controller, _, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "ab")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=_SHIFT)
    _type(controller, "cd")
    assert controller._editor.buffer == "ab\ncd"
    assert controller._editor.cursor == len("ab\ncd")
    # Up moves onto the first line (still composing, list not peeked).
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    assert controller.mode == "compose"
    assert controller._editor.cursor == len("ab")
    # Down returns to the second line.
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert controller.mode == "compose"
    assert controller._editor.cursor == len("ab\ncd")




def test_up_at_top_line_still_peeks_the_notes_list(tmp_path):
    """A single-line draft keeps the historical Up=peek behavior at the top."""
    controller, _, _ = _controller(tmp_path, notes=["existing"])
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "draft")
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    assert controller.mode == "view"
    assert controller._draft_pending is True




def test_todo_quick_compose_save_adds_to_in_progress_store(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.enter_todo_quick_compose()
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.in_progress_store.read_newest_first() == ["hi"]
    assert store.read_newest_first() == []
    assert controller.active is False




def test_quick_add_schedule_stays_in_progress_collection(tmp_path):
    """A scheduled quick-add remains in progress instead of entering scheduled_notes."""
    controller, overlay, _ = _controller(tmp_path)
    controller.enter_todo_quick_compose()

    controller.handle(_event(ecodes.KEY_Y), shift_down=set(), ctrl_down=True)

    assert controller._schedule_value == timedelta(hours=1)
    assert "schedule" in overlay.last_update().lower()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    _type(controller, "active")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    saved = controller.in_progress_store.read_entries_sorted()[0]
    assert saved.schedule_duration_value() == timedelta(hours=1)
    assert controller.scheduled_store.read_entries_sorted() == []




def test_todo_quick_render_has_banner_and_amber_color(tmp_path):
    controller, overlay, _ = _controller(tmp_path)
    controller.enter_todo_quick_compose()
    rendered = overlay.last_update()
    assert rendered.startswith("↳ add straight to the In Progress list")
    assert "Enter/Esc add to in progress" in rendered
    colors = [call[1] for call in overlay.calls if call[0] == "set_color"]
    assert TODO_QUICK_OVERLAY_COLOR in colors
    assert NOTES_OVERLAY_COLOR not in colors[-1:]




def test_non_trigger_key_returns_none(tmp_path):
    controller, _, _ = _controller(tmp_path)
    assert controller.open_for_trigger(ecodes.KEY_A) is None
    assert controller.active is False




def test_ctrl_down_jumps_ten_and_clamps_at_bottom(tmp_path):
    notes = [f"n{i}" for i in range(25)]
    controller, _, _ = _controller(tmp_path, notes=notes)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.cursor == 0
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set(), ctrl_down=True)
    assert controller.cursor == 10
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set(), ctrl_down=True)
    assert controller.cursor == 20
    # Clamps at the last row instead of wrapping past it.
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set(), ctrl_down=True)
    assert controller.cursor == 24
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set(), ctrl_down=True)
    assert controller.cursor == 24




def test_ctrl_up_jumps_ten_and_clamps_at_top(tmp_path):
    notes = [f"n{i}" for i in range(25)]
    controller, _, _ = _controller(tmp_path, notes=notes)
    controller.open_for_trigger(ecodes.KEY_UP)
    assert controller.cursor == 24
    controller.handle(_event(ecodes.KEY_UP), shift_down=set(), ctrl_down=True)
    assert controller.cursor == 14
    controller.handle(_event(ecodes.KEY_UP), shift_down=set(), ctrl_down=True)
    assert controller.cursor == 4
    # Clamps at the top instead of wrapping to the bottom.
    controller.handle(_event(ecodes.KEY_UP), shift_down=set(), ctrl_down=True)
    assert controller.cursor == 0
    controller.handle(_event(ecodes.KEY_UP), shift_down=set(), ctrl_down=True)
    assert controller.cursor == 0




def test_alt_up_adjusts_end_when_editing_end(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["existing"])
    store.update_event_date_at(0, "2030-01-02T03:04:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    controller.handle(_event(ecodes.KEY_E), shift_down=set())  # editing end (04:04)

    controller.handle(_event(ecodes.KEY_UP), shift_down=set(), alt_down=True)  # +1 hour

    assert (
        store.read_entries_sorted()[0].event_end_datetime().isoformat()
        == "2030-01-02T05:04:00+00:00"
    )
    # The start is untouched by end adjustments.
    assert (
        store.read_entries_sorted()[0].event_date_datetime().isoformat()
        == "2030-01-02T03:04:00+00:00"
    )




def test_undated_note_does_not_show_notification_bell(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["not scheduled"])

    controller.open_for_trigger(ecodes.KEY_DOWN)

    assert "🔔" not in overlay.last_update()
    assert "🔕" not in overlay.last_update()




def test_overdue_deadline_row_gets_red_proximity_wash(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["late", "future"])
    late_index = next(
        index for index, entry in enumerate(store.read_entries_sorted()) if entry.text == "late"
    )
    store.update_deadline_at(late_index, "2000-01-02T03:04:00+00:00")
    # Setting a deadline arms the bell, and this one is already overdue, so
    # acknowledge it: an alert still on screen would take the notifying wash
    # instead, and this test is about the proximity ramp.
    store.acknowledge_notification_at(
        next(
            index
            for index, entry in enumerate(store.read_entries_sorted())
            if entry.text == "late"
        )
    )
    future_index = next(
        index for index, entry in enumerate(store.read_entries_sorted()) if entry.text == "future"
    )
    store.update_deadline_at(future_index, "2999-01-02T03:04:00+00:00")

    controller.open_for_trigger(ecodes.KEY_DOWN)

    rows = overlay.last_update().splitlines()
    late_row = next(row for row in rows if "late" in row)
    future_row = next(row for row in rows if "future" in row)
    # The overdue note carries the deadline background marker with the red
    # (overdue) color; the far-future note is outside the day-ahead window and
    # gets no wash.
    assert late_row.startswith(DEADLINE_BG_ROW_MARKER + deadline_background_hex(-1))
    assert not future_row.startswith(DEADLINE_BG_ROW_MARKER)




def test_ai_rewritten_note_gets_the_fixed_purple_wash(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["plain", "rewritten"])
    target = next(
        entry for entry in store.read_entries_sorted() if entry.text == "rewritten"
    )
    store.update_text_by_id(target.id, "rewritten by ai", record_original=True)

    controller.open_for_trigger(ecodes.KEY_DOWN)

    rows = overlay.last_update().splitlines()
    ai_row = next(row for row in rows if "rewritten by ai" in row)
    plain_row = next(row for row in rows if "plain" in row)
    # The AI-authored note carries the row background marker with the one fixed
    # purple; the untouched note gets no wash at all.
    assert ai_row.startswith(DEADLINE_BG_ROW_MARKER + AI_REWRITTEN_BACKGROUND_HEX)
    assert not plain_row.startswith(DEADLINE_BG_ROW_MARKER)




def test_acknowledged_notification_falls_back_to_the_deadline_wash(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["alerting"])
    store.update_deadline_at(0, "2000-01-02T03:04:00+00:00")
    store.acknowledge_notification_at(0)

    controller.open_for_trigger(ecodes.KEY_DOWN)

    row = next(
        row
        for row in overlay.last_update().splitlines()
        if "alerting" in row and row.startswith(DEADLINE_BG_ROW_MARKER)
    )
    # The toast is gone once acknowledged, so the overdue red keeps the row.
    assert row.startswith(DEADLINE_BG_ROW_MARKER + deadline_background_hex(-1))




def test_restoring_the_original_text_clears_the_purple_wash(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["draft"])
    target = store.read_entries_sorted()[0]
    store.update_text_by_id(target.id, "draft rewritten", record_original=True)
    store.restore_original_by_id(target.id)

    controller.open_for_trigger(ecodes.KEY_DOWN)

    row = next(row for row in overlay.last_update().splitlines() if "draft" in row)
    assert not row.startswith(DEADLINE_BG_ROW_MARKER)




def test_h_m_l_set_and_toggle_selected_note_priority(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_H), shift_down=set())
    assert store.read_entries_sorted()[0].priority == "high"
    controller.handle(_event(ecodes.KEY_M), shift_down=set())
    assert store.read_entries_sorted()[0].priority == "medium"
    controller.handle(_event(ecodes.KEY_L), shift_down=set())
    assert store.read_entries_sorted()[0].priority == "low"
    # Pressing the current priority key again clears it.
    controller.handle(_event(ecodes.KEY_L), shift_down=set())
    assert store.read_entries_sorted()[0].priority is None
    assert controller.active is True




def test_project_slot_follows_the_tagged_note(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["one", "two"])
    controller.open_for_trigger(ecodes.KEY_UP)  # cursor on "two" (bottom)
    assert controller.cursor == 1
    # Give the store a project so the slot exists.
    project_id = store.add_project("proj", color=(255, 255, 255))
    controller._reload_active_lists()
    controller._projects = store.read_projects()
    # Arm the project slot on the bottom row.
    target_id = controller._entry_at_unified_index(controller.cursor).id
    controller.handle(_event(ecodes.KEY_1), shift_down=set())
    # Tagging re-sorts the list, and the selection follows the note by stable
    # id into its new row so it never looks like the note vanished.
    assert controller._entry_at_unified_index(controller.cursor).id == target_id
    # The project was applied to the note that was under the cursor, even
    # though the list re-sorted that note into a new row.
    applied = next(
        e for e in controller.store.read_entries_sorted() if e.id == target_id
    )
    assert applied.project == project_id.id




def test_future_deadline_row_keeps_priority_color(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["timed"])
    store.set_priority_at(0, "high")
    store.update_deadline_at(0, "2999-01-02T03:04:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    row = next(row for row in overlay.last_update().splitlines() if "timed" in row)
    assert row.startswith(PRIORITY_ROW_MARKERS["high"])




def test_menu_view_is_not_limited_to_ten(tmp_path):
    notes = [f"note{i}" for i in range(25)]
    controller, _, _ = _controller(tmp_path, notes=notes)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # §Down opens the full menu, so every note is revealed immediately.
    assert controller.revealed == 25




def test_pathless_project_send_does_not_enter_in_progress(tmp_path):
    """Enter on a pathless project shows the repo UI and leaves the note in todo."""
    controller, overlay, store, launcher, _root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))  # no repo path tagged
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller.mode == "agent"
    assert controller._agent_stage == "project"
    assert store.read_newest_first() == ["ship it"]
    assert controller.in_progress_store.read_newest_first() == []
    launcher.assert_not_called()

    # Esc cancel must leave the note in its original collection.
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"
    assert store.read_newest_first() == ["ship it"]
    assert controller.in_progress_store.read_newest_first() == []




def test_block_applies_to_every_selected_active_note(tmp_path):
    """B moves all selected todo rows to Blocked, not only the cursor row."""
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=_SHIFT)

    controller.handle(_event(ecodes.KEY_B), shift_down=set())

    assert store.read_newest_first() == ["a"]
    assert sorted(controller.blocked_store.read_newest_first()) == ["b", "c"]
    assert "☑" not in overlay.last_update()




def test_permanent_delete_in_progress_deactivates_its_linked_session(tmp_path):
    """Confirmed permanent deletion also queues linked session cleanup."""
    controller, _, _ = _controller(tmp_path, in_progress=["working"])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    cleaned: list[str] = []
    controller.set_agent_session_provider(
        lambda note_id: "sess-42" if note_id == entry.id else None
    )
    controller.set_session_cleanup(
        lambda session_id: cleaned.append(session_id) or True,
        thread_runner=lambda target: target(),
    )

    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=_SHIFT)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller.in_progress_store.read_entries_sorted() == []
    assert controller.history_store.read_newest_first() == []
    assert cleaned == ["sess-42"]




def test_pagedown_opens_used_archive_and_toggles_back(tmp_path):
    controller, overlay, _ = _controller(
        tmp_path, notes=["a"], history=["x", "y"], with_done_store=True, done=["b"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_PAGEDOWN), shift_down=set())
    assert controller.list_kind == "history"
    rendered = overlay.last_update()
    assert "🗂 archive" in rendered
    assert "PgDn-back" in rendered.splitlines()[-1]
    controller.handle(_event(ecodes.KEY_PAGEDOWN), shift_down=set())
    assert controller.list_kind == "active"
    # The way back into the archive is documented on the F1 screen.
    _assert_help_documents("PgDn", "archive list")




def test_pagedown_reaches_used_archive_when_done_store_configured(tmp_path):
    controller, overlay, _ = _controller(
        tmp_path, notes=["a"], history=["archived"], with_done_store=True, done=["b"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_PAGEDOWN), shift_down=set())
    assert controller.list_kind == "history"
    assert "🗂 archive" in overlay.last_update()
    assert "▶ archived" in overlay.last_update()




def test_pagedown_toggles_back_from_empty_used_archive(tmp_path):
    controller, overlay, _ = _controller(
        tmp_path, notes=["a"], history=[], with_done_store=True, done=["b"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_PAGEDOWN), shift_down=set())
    assert controller.list_kind == "history"
    assert controller.active is True
    assert "no archived notes" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_PAGEDOWN), shift_down=set())
    assert controller.list_kind == "active"
    assert controller.active is True
    assert "F1-hotkeys" in overlay.last_update().splitlines()[-1]




def test_archive_delete_cancel_then_confirm(tmp_path):
    controller, overlay, _ = _controller(
        tmp_path, notes=["a"], history=["x", "y"], with_done_store=False
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_PAGEDOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller.history_store.read_newest_first() == ["y", "x"]
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.history_store.read_newest_first() == ["y", "x"]
    assert "del-delete(confirm)" in overlay.last_update().splitlines()[-1]
    # Release the first physical Delete press; without it the duplicate
    # value-1 guard treats the second press as the same hold and drops it.
    controller.handle(_event(ecodes.KEY_DELETE, value=0), shift_down=set())
    # Simulate the anti-repeat cooldown window elapsing between the two
    # deliberate presses (a human re-press is slower than 0.28s).
    controller._browse_move_cool_until.clear()
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.history_store.read_newest_first() == ["x"]




# -- Compose ----------------------------------------------------------------

def test_compose_enter_saves_note(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    decision = controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert decision == (False, None, None)
    assert store.read_newest_first() == ["hi"]
    assert controller.active is False
    assert overlay.calls[-1] == ("hide",)




def test_compose_hides_time_editing_hotkeys_until_time_is_configured(tmp_path):
    controller, overlay, _ = _controller(tmp_path)

    controller.open_for_trigger(ecodes.KEY_LEFT)

    rendered = overlay.last_update()
    for token in ("Ctrl+H/M/L priority", "Ctrl+T add time"):
        assert token in rendered
    for token in ("Alt+←/→", "Alt+↑/↓", "Ctrl+N notification"):
        assert token not in rendered




def test_compose_catalogs_pack_into_columns(tmp_path):
    """Twenty projects occupy a handful of packed rows, not twenty lines."""
    controller, _overlay, store = _controller(tmp_path)
    _add_projects(store, *[f"p{index}" for index in range(20)])
    controller.enter_compose()

    from src.overlay.notes_display import _cells_from_catalog_payload, pack_display_columns

    lines = controller._compose_project_catalog_lines()
    # A header plus one payload line the helper packs at its measured width.
    assert len(lines) == 2
    assert lines[0] == "projects"
    cells = _cells_from_catalog_payload(lines[1])
    assert cells is not None and len(cells) == 20

    rows = pack_display_columns(cells, columns=3)
    assert len(rows) == 7
    # Reading order is row-major: the first row carries slots 1, 2, 3 and the
    # second row picks up at 4 — left to right, then down.
    assert " 1 p0" in rows[0]
    assert " 2 p1" in rows[0]
    assert " 3 p2" in rows[0]
    assert " 4 p3" in rows[1]
    assert "20 p19" in rows[6]




def test_compose_project_catalog_empty_without_projects(tmp_path):
    """No projects means no catalog rows — nothing to advertise."""
    controller, overlay, _store = _controller(tmp_path)
    controller.enter_compose()

    assert controller._compose_project_catalog_lines() == []
    assert "projects\n" not in overlay.last_update()




def test_compose_left_ctrl_digit_tags_first_bank_project(tmp_path):
    """Left Ctrl+1 tags project index 0; Left Ctrl+0 tags index 9 while composing."""
    controller, overlay, store = _controller(tmp_path)
    _add_projects(store, *_twenty_project_names())
    projects = store.read_projects()
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(
        _event(ecodes.KEY_1),
        shift_down=set(),
        ctrl_down=True,
        left_ctrl_down=True,
        right_ctrl_down=False,
    )
    assert controller._compose_project == projects[0].id
    assert controller._editor.buffer == "hi"

    controller.handle(
        _event(ecodes.KEY_0),
        shift_down=set(),
        ctrl_down=True,
        left_ctrl_down=True,
        right_ctrl_down=False,
    )
    assert controller._compose_project == projects[9].id
    assert controller._editor.buffer == "hi"
    assert controller.mode == "compose"




def test_compose_both_ctrl_digit_uses_left_bank(tmp_path):
    """When both Ctrl keys are held, the Left bank (indices 0–9) wins."""
    controller, _, store = _controller(tmp_path)
    _add_projects(store, *_twenty_project_names())
    projects = store.read_projects()
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(
        _event(ecodes.KEY_1),
        shift_down=set(),
        ctrl_down=True,
        left_ctrl_down=True,
        right_ctrl_down=True,
    )

    assert controller._compose_project == projects[0].id
    assert controller._editor.buffer == "hi"




def test_project_quick_assign_slot_helper_banks():
    """Pure slot helper: Right Ctrl alone offsets by ten; Left/both stay page 1."""
    from src.hotkey.notes_mode import project_quick_assign_slot

    assert project_quick_assign_slot(0, left_ctrl_down=True, right_ctrl_down=False) == 0
    assert project_quick_assign_slot(9, left_ctrl_down=True, right_ctrl_down=False) == 9
    assert project_quick_assign_slot(0, left_ctrl_down=False, right_ctrl_down=True) == 10
    assert project_quick_assign_slot(1, left_ctrl_down=False, right_ctrl_down=True) == 11
    assert project_quick_assign_slot(9, left_ctrl_down=False, right_ctrl_down=True) == 19
    assert project_quick_assign_slot(0, left_ctrl_down=False, right_ctrl_down=False) == 0
    assert project_quick_assign_slot(0, left_ctrl_down=True, right_ctrl_down=True) == 0




def test_compose_escape_saves(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert store.read_newest_first() == ["hi"]
    assert controller.active is False
    assert overlay.calls[-1] == ("hide",)




def test_compose_down_browses_without_discarding_draft(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["a", "b"])
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    # Switched to browsing, but the draft is still held.
    assert controller.mode == "view"
    assert controller.cursor == 0  # newest at top for Down
    assert controller._editor.buffer == "hi"




def test_compose_up_browses_from_bottom(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["a", "b"])
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    assert controller.mode == "view"
    assert controller.cursor == 1  # oldest at bottom for Up




def test_compose_browse_then_save_persists_draft(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["a"])
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # browse
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())  # back to draft
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_newest_first() == ["hi", "a"]




def test_compose_browse_with_no_notes_keeps_composing(tmp_path):
    controller, _, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    # No notes to browse, so composition continues uninterrupted.
    assert controller.mode == "compose"
    assert controller._editor.buffer == "hi"




def test_empty_list_renders_hint(tmp_path):
    controller, overlay, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert "no todo" in overlay.last_update()




def test_compose_preset_is_saved_on_a_new_in_progress_note(tmp_path):
    """Ctrl+U applies a reusable config before the quick-add draft is saved."""
    controller, _overlay, store = _controller(tmp_path)
    store.add_agent_preset("ca", "gpt-6-astra", "high")
    controller.enter_todo_quick_compose()
    controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
    assert controller.mode == "agent_preset_pick"
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    entry = controller.in_progress_store.read_entries_sorted()[0]
    assert (entry.agent_harness, entry.agent_model, entry.agent_effort) == (
        "ca", "gpt-6-astra", "high"
    )




def test_ctrl_u_on_main_list_manages_agent_presets(tmp_path):
    """The main-list shortcut opens a separate CRUD menu from note config U."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    preset = store.add_agent_preset("ca", "gpt-6-astra", "high")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
    assert controller.mode == "agent_presets"
    assert "gpt-6-astra" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert store.read_agent_presets() == []




@pytest.mark.parametrize("exit_key", [ecodes.KEY_ESC, ecodes.KEY_LEFT])
def test_preset_manager_navigation_and_exit(tmp_path, exit_key):
    """Navigate saved presets and exit without changing them.

    Parameters: tmp_path - isolated notes directory; exit_key - requested cancellation key.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, exit_key={exit_key}")
    controller, _, store = _controller(tmp_path, notes=["task"])
    first = store.add_agent_preset("ca", "gpt-6-astra", "high")
    second = store.add_agent_preset("ga", "grok-4.5", None)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert controller._agent_presets[controller._agent_preset_cursor].id == second.id
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    assert controller._agent_presets[controller._agent_preset_cursor].id == first.id
    controller.handle(_event(exit_key), shift_down=set())
    assert controller.mode == "view"
    assert [item.id for item in store.read_agent_presets()] == [first.id, second.id]
    print(None)
