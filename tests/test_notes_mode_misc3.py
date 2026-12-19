"""Tests for test_notes_mode: misc3 scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_send_flow_after_config_save_launches_with_picked_flags(tmp_path):
    """Verify launch operands and startup instructions remain intact.

    Parameters: tmp_path - isolated test fixture.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["send me"], in_progress=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(tmp_path / "projects_root" / "web"))
    controller.in_progress_store.set_project_at(0, project.id)
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Configure the in-progress note via u (cursor starts on it) and save.
    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # ca → model
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # model → effort
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # effort → save
    assert controller.mode == "view"
    # Now Enter on the todo below: promote + agent menu, pick cli/model/effort.
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # promote → menu
    assert controller.mode == "agent"
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # ca → model
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # model → effort
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # effort → LAUNCH
    launcher.assert_called_once()
    args = launcher.call_args.args[0]
    assert args[0] == "ca"
    assert args[-1] == "send me" + STARTUP_SUFFIX
    assert controller.mode == "view"
    print(None)




def test_compose_saves_tags_from_edited_note(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    _add_tag(controller, "hab")
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())  # tag note
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())  # edit note
    _type(controller, " a")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    saved = store.read_entries_sorted()[0]
    assert saved.text == "task a"
    assert saved.tags == [store.read_tags()[0].id]






def test_ctrl_y_removes_schedule_from_plain_list(tmp_path):
    """Ctrl+Y removes a configured schedule straight from the browse list."""
    controller, overlay, store = _controller(tmp_path, notes=["remind me"])
    store.update_schedule_at(0, "01:00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert store.read_entries_sorted()[0].schedule_duration_value() is not None
    assert controller.mode == "view"

    controller.handle(_event(ecodes.KEY_Y), shift_down=set(), ctrl_down=True)
    assert store.read_entries_sorted()[0].schedule_duration_value() is None
    assert controller.mode == "view"
    # The Sch: marker disappears from the rendered row.
    assert "Sch:" not in overlay.last_update()




@pytest.mark.parametrize(
    ("minutes", "amount", "expected"),
    [
        (0, 1, 5),
        (0, -1, 55),
        (55, 1, 0),
        (7, 1, 10),  # off-grid values snap in the direction of travel
        (7, -1, 5),
        (10, -1, 5),
        (10, 2, 20),
        (12, 0, 12),
    ],
)
def test_adjust_notify_before_duration_minute_grid(minutes, amount, expected):
    value = timedelta(hours=1, minutes=minutes, seconds=30)
    adjusted = NotesModeController._adjust_notify_before_duration(
        value, "minute", amount
    )
    assert adjusted == timedelta(hours=1, minutes=expected, seconds=30)




def test_compose_notify_before_minute_field_steps_by_five(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_V), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_T), shift_down=set(), ctrl_down=True)
    assert controller._notify_before_value == timedelta(hours=1)

    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())

    assert controller._notify_before_value == timedelta(hours=1, minutes=5)




# -- Calendar view (C) -------------------------------------------------------


def test_c_opens_calendar_with_events(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b"])
    store.update_event_date_at(0, "2030-07-15T00:00:00+00:00")  # "b" (newest) -> July 15
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_C), shift_down=set())
    assert controller.mode == "calendar"
    rendered = overlay.last_update()
    assert "📅" in rendered
    assert "July" in rendered or "2030" in rendered
    assert "•15" in rendered
    assert "b" in rendered




def test_c_opens_empty_calendar(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["plain"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_C), shift_down=set())
    assert controller.mode == "calendar"
    rendered = overlay.last_update()
    assert "no events yet" in rendered




def test_c_opens_calendar_from_empty_list(tmp_path):
    controller, overlay, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_C), shift_down=set())
    assert controller.mode == "calendar"
    assert "no events yet" in overlay.last_update()




def test_synthetic_press_release_repeat_marks_only_one_done(tmp_path):
    """Stacks that repeat as value-1/0 cycles must still complete only one task."""
    controller, _, _ = _controller(
        tmp_path, in_progress=["first", "second", "third"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    for _ in range(5):
        controller.handle(_event(ecodes.KEY_RIGHT, value=1), shift_down=set())
        controller.handle(_event(ecodes.KEY_RIGHT, value=0), shift_down=set())

    assert len(controller.done_store.read_entries_sorted()) == 1
    assert len(controller.in_progress_store.read_entries_sorted()) == 2




def test_chain_hover_preview_follows_cursor(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["child task", "parent task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _select_note(controller, "parent task")
    rendered = overlay.last_update()
    assert "⛓↳ child task" in rendered
    # The preview sits directly under the highlighted parent row.
    lines = rendered.splitlines()
    parent_row = next(i for i, line in enumerate(lines) if "parent task" in line)
    assert "⛓↳ child task" in lines[parent_row + 1]




def test_chain_mode_swallows_other_keys(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["child task", "parent task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    # Delete/right/b must not archive, promote, or block while hovering.
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    controller.handle(_event(ecodes.KEY_B), shift_down=set())
    assert sorted(store.read_newest_first()) == ["child task", "parent task"]
    assert controller.in_progress_store.read_newest_first() == []
    assert controller.blocked_store.read_newest_first() == []
    assert controller._chain_pick is not None




def test_chains_stack_behind_blocked_parents(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["leaf", "mid", "root"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Chain mid behind root, then leaf behind the (now blocked) mid.
    _select_note(controller, "mid")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _select_note(controller, "root")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    _select_note(controller, "leaf")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _select_note(controller, "mid")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    blocked = controller.blocked_store.read_entries_sorted()
    by_text = {entry.text: entry for entry in blocked}
    assert set(by_text) == {"mid", "leaf"}
    root = next(
        entry for entry in store.read_entries_sorted() if entry.text == "root"
    )
    assert by_text["mid"].blocked_on == root.id
    assert by_text["leaf"].blocked_on == by_text["mid"].id
    lines = overlay.last_update().splitlines()
    mid_row = next(line for line in lines if "mid" in line and "root" in line)
    leaf_row = next(line for line in lines if "leaf" in line and "mid" in line)
    assert mid_row.index("root") == leaf_row.rindex("mid")




def test_running_agent_timer_hides_age_in_notes_row(tmp_path):
    """A live linked run shows its clock without a competing ``59s ago`` label."""
    import re

    from src.agent_monitor.status import AgentRunPhase, AgentRunStatus
    from src.overlay.notes_display import split_age_suffix

    controller, _, _ = _controller(tmp_path, in_progress=["running task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    entry = controller.in_progress_entries[0]
    now = datetime.now(timezone.utc)
    controller.set_agent_status_provider(
        lambda note_id: AgentRunStatus(
            phase=AgentRunPhase.RUNNING,
            last_activity_at=now - timedelta(seconds=59),
            run_started_at=now - timedelta(minutes=2),
            task_time_estimate_label="~9m left",
            last_worked_at=now - timedelta(seconds=59),
        )
        if note_id == entry.id else None
    )

    row = next(
        line for line in controller._render_view().splitlines()
        if "running task" in line
    )
    assert re.search(r"\d+:\d{2}", row), row
    assert "~9m left" in row
    assert row.index("~9m left") < row.index("running task")
    assert "59s ago" not in row
    assert split_age_suffix(row)[1] == ""




def test_confirmed_paste_moves_cursor_to_the_new_note(tmp_path):
    """The pasted note is selected so it can be edited straight away."""
    clipboard = _PasteClipboardSpy("pasted note")
    controller, overlay, store = _controller(
        tmp_path, notes=["one", "two", "three"], clipboard_manager=clipboard
    )
    assert _arm_paste(controller, clipboard) is not None
    # Browse away from wherever a fresh note happens to land, so the assertion
    # below only passes when the paste actively moves the cursor.
    controller.cursor = len(controller.notes) - 1
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    selected = controller._entry_at_unified_index(controller.cursor)
    assert selected is not None
    assert selected.text == "pasted note"




def test_confirmed_paste_moves_cursor_past_the_in_progress_block(tmp_path):
    """With every active block populated the cursor still lands on the paste.

    Mirrors the live menu, where In Progress sits above the todo list: the
    pasted note is appended to the bottom of the todo block, so a focus that
    silently failed would leave the cursor parked on the first In Progress row.
    """
    clipboard = _PasteClipboardSpy("pasted note")
    controller, overlay, store = _controller(
        tmp_path,
        notes=["one", "two", "three"],
        in_progress=["running"],
        scheduled=["later"],
        blocked=["waiting"],
        clipboard_manager=clipboard,
    )
    assert _arm_paste(controller, clipboard) is not None
    controller.cursor = 0
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.cursor != 0
    selected = controller._entry_at_unified_index(controller.cursor)
    assert selected is not None
    assert selected.text == "pasted note"
    assert controller.revealed > controller.cursor




def test_other_keys_are_swallowed_while_paste_pending(tmp_path):
    clipboard = _PasteClipboardSpy("pasted note")
    controller, overlay, store = _controller(
        tmp_path, notes=["one", "two"], clipboard_manager=clipboard
    )
    assert _arm_paste(controller, clipboard) is not None
    cursor = controller.cursor
    decision = controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    assert decision == (False, None, None)
    assert controller.cursor == cursor
    assert controller._pending_paste is not None




def test_blank_clipboard_does_not_arm_paste(tmp_path):
    clipboard = _PasteClipboardSpy("   \n")
    controller, overlay, store = _controller(
        tmp_path, notes=["existing"], clipboard_manager=clipboard
    )
    assert _arm_paste(controller, clipboard) is None
    assert "paste text from clipboard" not in overlay.last_update()




def test_reset_clears_pending_paste(tmp_path):
    clipboard = _PasteClipboardSpy("pasted note")
    controller, _, store = _controller(
        tmp_path, notes=["existing"], clipboard_manager=clipboard
    )
    assert _arm_paste(controller, clipboard) is not None
    controller.reset(force=True)
    assert controller._pending_paste is None



# -- Scheduled tab ------------------------------------------------------------

def test_setting_schedule_moves_todo_note_into_scheduled_collection(tmp_path):
    """Ctrl+Y on a todo note relocates it into the Scheduled tab, timer intact."""
    controller, overlay, store = _controller(tmp_path, notes=["later"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_Y), shift_down=set(), ctrl_down=True)

    assert store.read_entries_sorted() == []
    scheduled = controller.scheduled_store.read_entries_sorted()
    assert [entry.text for entry in scheduled] == ["later"]
    assert scheduled[0].schedule_duration_value() == timedelta(hours=1)
    assert scheduled[0].schedule_started_at is not None
    # The centered editor stays open on the moved note.
    assert controller.mode == "schedule"
    assert "⏳ schedule" in overlay.last_update()




def test_clearing_schedule_returns_scheduled_note_to_todo(tmp_path):
    """Clearing the timer from the inline editor moves the note back to Todo."""
    controller, _, store = _controller(tmp_path, notes=["later"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_Y), shift_down=set(), ctrl_down=True)
    assert controller.scheduled_store.read_entries_sorted() != []

    controller.handle(_event(ecodes.KEY_Y), shift_down=set(), ctrl_down=True)

    assert controller.scheduled_store.read_entries_sorted() == []
    restored = store.read_entries_sorted()[0]
    assert restored.text == "later"
    assert restored.schedule_duration is None
    assert restored.schedule_started_at is None




def test_not_yet_due_scheduled_note_stays_in_scheduled(tmp_path):
    """A Scheduled note whose timer has not expired must not move anywhere."""
    controller, _, store = _controller(tmp_path)
    controller.scheduled_store.add(
        "wait", schedule_duration="01:00:00", agent_harness="ca", agent_model="m"
    )
    entry = controller.scheduled_store.read_entries_sorted()[0]

    assert controller.run_due_schedules(entry.schedule_due_at() - timedelta(minutes=30)) == 0
    still = controller.scheduled_store.read_entries_sorted()
    assert [value.text for value in still] == ["wait"]
    assert still[0].schedule_duration == "01:00:00"
    assert controller.in_progress_store.read_entries_sorted() == []
    assert store.read_entries_sorted() == []




def test_alt_comma_lowers_effort_on_todo_note(tmp_path):
    """Alt+, steps a todo note's reasoning effort down the canonical ladder."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    # The inline rung only renders alongside a model, so seed one.
    store.update_agent_model_by_id(
        store.read_entries_sorted()[0].id, "gpt-6-astra"
    )
    # Seed a high effort so the down step has somewhere to go.
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_effort == "high"
    # high -> medium.
    controller.handle(_event(ecodes.KEY_COMMA), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_effort == "medium"
    assert "⚡MEDIUM" in overlay.last_update()




def test_effort_indicator_hidden_when_model_absent(tmp_path):
    """A note with an effort but no model shows no reasoning indicator."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)

    assert store.read_entries_sorted()[0].agent_effort == "low"
    assert store.read_entries_sorted()[0].agent_model is None
    assert "⚡LOW" not in overlay.last_update()




def test_alt_comma_from_blank_is_noop_at_bottom(tmp_path):
    """Alt+, on a note with no effort is a silent no-op (already at the floor)."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_COMMA), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_effort is None




def test_alt_comma_clears_low_effort_without_crashing_toast(tmp_path):
    """Clearing the lowest rung keeps the evdev route alive and stays silent."""
    toast_overlay = WorkflowRecordingOverlay()
    notifier = WorkflowNotifier(toast_overlay, hide_seconds=0.2)
    controller, _, store = _controller(
        tmp_path, notes=["task"], workflow_notifier=notifier
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    controller.handle(_event(ecodes.KEY_COMMA), shift_down=set(), alt_down=True)

    assert store.read_entries_sorted()[0].agent_effort is None
    assert not [call for call in toast_overlay.calls if call[0] == "update"]
    assert controller.active is True




def test_ctrl_r_opens_retry_popup_on_configured_in_progress_note(tmp_path):
    controller, overlay, launcher, _root = _retry_ready_controller(tmp_path)
    controller.handle(_event(ecodes.KEY_R), shift_down=set(), ctrl_down=True)
    assert controller.mode == "retry_prompt"
    assert "retry fix login" in overlay.last_update()
    assert "extra context:" in overlay.last_update()
    launcher.assert_not_called()




def test_ctrl_r_skipped_on_unconfigured_in_progress_note(tmp_path):
    """Without a stored agent harness there is nothing to retry: silent no-op."""
    controller, _overlay, _store, launcher, _root = _repo_controller(
        tmp_path, notes=["todo"], in_progress=["fix login"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "in_progress":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_R), shift_down=set(), ctrl_down=True)
    assert controller.mode == "view"
    launcher.assert_not_called()




def test_ctrl_r_skipped_outside_in_progress_section(tmp_path):
    controller, _overlay, launcher, _root = _retry_ready_controller(tmp_path)
    # Move back up to the todo section before pressing the chord.
    while controller._cursor_section() == "in_progress":
        controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_R), shift_down=set(), ctrl_down=True)
    assert controller.mode == "view"
    launcher.assert_not_called()




def test_alt_k_steps_backward_and_wraps(tmp_path):
    """Alt+K steps the model backward and wraps around the cycle."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Step forward once to a concrete model, then back should return toward
    # the cleared slot (no model).
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_model is not None
    controller.handle(_event(ecodes.KEY_K), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_model is None




def test_alt_k_ignored_without_alt(tmp_path):
    """Plain K/L (no Alt) must not change the model; night mode/priority stay."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Plain L sets low priority (its existing unmodified binding).
    controller.handle(_event(ecodes.KEY_L), shift_down=set())
    assert store.read_entries_sorted()[0].agent_model is None
    assert store.read_entries_sorted()[0].priority == "low"
    # Plain K still toggles night mode (not swallowed by the Alt+K model binding).
    controller.handle(_event(ecodes.KEY_K), shift_down=set())
    assert store.read_entries_sorted()[0].night_mode is True




def test_alt_o_skips_to_the_next_provider(tmp_path):
    """Alt+O jumps from Codex's models to Claude's first enabled model."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_harness == "ca"
    controller.handle(_event(ecodes.KEY_O), shift_down=set(), alt_down=True)

    entry = store.read_entries_sorted()[0]
    assert entry.agent_harness == "cca"
    assert entry.agent_model == "opus 1m"
    rendered = overlay.last_update()
    assert "OPUS 1M" in rendered
    assert "GPT-6-ASTRA" not in rendered




def test_alt_i_skips_to_the_previous_provider(tmp_path):
    """Alt+I jumps backward to the last model of the previous provider."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    controller.handle(_event(ecodes.KEY_O), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_harness == "cca"
    controller.handle(_event(ecodes.KEY_I), shift_down=set(), alt_down=True)

    entry = store.read_entries_sorted()[0]
    assert entry.agent_harness == "ca"
    assert entry.agent_model == "gpt-5.3-codex-spark"




def test_provider_skip_ignores_a_provider_with_no_enabled_models(tmp_path):
    """Ctrl+M visibility choices are honored by Alt+I/O provider jumps."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.model_catalog_preferences.set_all(
        "cca", False, controller._catalog_options_for("cca")
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    controller.handle(_event(ecodes.KEY_O), shift_down=set(), alt_down=True)

    entry = store.read_entries_sorted()[0]
    assert entry.agent_harness == "ga"
    assert entry.agent_model == "grok-composer-2.5-fast"




def test_alt_i_and_alt_o_do_not_change_plain_key_bindings(tmp_path):
    """The provider shortcuts require Alt and leave plain I's image action intact."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_I), shift_down=set())
    controller.handle(_event(ecodes.KEY_O), shift_down=set())

    assert store.read_entries_sorted()[0].agent_model is None
    assert controller.mode == "images"




def test_closest_effort_for_model_snaps_within_ladder():
    """Closest-rung snapping clamps to the nearest allowed endpoint."""
    # The helper is a method that only reads module-level ladders, so it can be
    # called unbound with a throwaway self (no controller/store needed).
    snap = NotesModeController._closest_effort_for_model
    # ultra on a gpt-5.5 note (stops at xhigh) snaps down to xhigh.
    assert snap(None, "gpt-5.5", "ca", "ultra") == "xhigh"
    # medium on a gpt-5.5 note is supported verbatim.
    assert snap(None, "gpt-5.5", "ca", "medium") == "medium"
    # ultra on GPT-6 Astra is a supported rung and stays put.
    assert snap(None, "gpt-6-astra", "ca", "ultra") == "ultra"
    # A saved GPT-6 Sol assignment resolves to GPT-6.1 Sol and clamps ultra to max.
    assert snap(None, "gpt-6-sol", "ca", "ultra") == "max"
    # None effort stays None.
    assert snap(None, "gpt-5.5", "ca", None) is None
    # cleared model slot falls back to the launcher ladder (ca -> low ok).
    assert snap(None, None, "ca", "low") == "low"




def test_ctrl_m_opens_model_catalog_and_persists_a_toggle(tmp_path):
    """Ctrl+Shift+M configures an enabled model without writing the notes store."""
    save_calls = []
    controller, overlay, _store = _controller(
        tmp_path,
        notes=["task"],
        model_catalog_path=tmp_path / "model-catalog.json",
        model_catalog_save_runner=lambda target: (save_calls.append(True), target()),
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_M), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert controller.mode == "model_catalog"
    assert controller._model_catalog_stage == "harness"
    assert "Cline" in overlay.last_update()
    assert "OpenCode" in overlay.last_update()

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._model_catalog_stage == "models"
    assert "gpt-6-astra" in overlay.last_update()
    assert "gpt-6-astra" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())

    assert not controller.model_catalog_preferences.is_enabled("ca", "gpt-6-astra")
    assert save_calls
    assert controller.mode == "model_catalog"




def test_ctrl_m_sets_medium_priority_in_main_list(tmp_path):
    """Ctrl+M sets the selected note's priority to medium in the main list.

    The model-catalog editor moved to Ctrl+Shift+M so plain Ctrl+M rejoins
    Ctrl+H / Ctrl+L as a priority chord in the browse view, mirroring the
    inline editor's Ctrl+H/M/L behaviour.
    """
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert store.read_entries_sorted()[0].priority is None

    controller.handle(_event(ecodes.KEY_M), shift_down=set(), ctrl_down=True)

    assert store.read_entries_sorted()[0].priority == "medium"
    assert controller.mode == "view"




def test_complete_catalog_models_are_available_to_agent_and_native_launchers(tmp_path):
    """Sonnet, Haiku, GLM, and OpenCode models use their native argv shape.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, _store = _controller(
        tmp_path,
        notes=["task"],
        model_catalog_path=tmp_path / "model-catalog.json",
    )

    controller._agent_cli = "cca"
    controller._agent_stage = "model"
    claude_models = dict(controller._agent_options())
    assert "sonnet 5 1m" in claude_models
    assert "haiku 4.5" in claude_models

    controller._agent_cli = "oca"
    controller._agent_stage = "model"
    opencode_models = dict(controller._agent_options())
    assert any(model.endswith("/glm-5.2") for model in opencode_models)
    assert controller._build_agent_argv(
        "oca", opencode_models["opencode-go/glm-5.2"], "-h", "task"
    ) == ["oca", "--model", "opencode-go/glm-5.2", "-h", "task" + STARTUP_SUFFIX]
    print(None)




# -- Night mode (moon icon + autonomous launch) -----------------------------


def test_k_toggles_night_mode_on_selected_note(tmp_path):
    """Plain K flips the additive night_mode flag and re-renders the list."""
    controller, overlay, store = _controller(tmp_path, notes=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert store.read_entries_sorted()[0].night_mode is False

    controller.handle(_event(ecodes.KEY_K), shift_down=set())

    assert store.read_entries_sorted()[0].night_mode is True
    # Toggling again returns to False.
    controller.handle(_event(ecodes.KEY_K), shift_down=set())
    assert store.read_entries_sorted()[0].night_mode is False




def test_j_toggles_pin_on_selected_note(tmp_path):
    """Plain J flips the additive pin flag via the shipped notes-mode path."""
    controller, overlay, store = _controller(tmp_path, notes=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert store.read_entries_sorted()[0].pinned is False

    controller.handle(_event(ecodes.KEY_J), shift_down=set())

    assert store.read_entries_sorted()[0].pinned is True
    assert PIN_MARKER in overlay.last_update()
    # Toggling again returns to unpinned.
    controller.handle(_event(ecodes.KEY_J), shift_down=set())
    assert store.read_entries_sorted()[0].pinned is False




def test_j_is_inert_when_ctrl_or_alt_held(tmp_path):
    """Ctrl+J / Alt+J must not toggle pin."""
    controller, _overlay, store = _controller(tmp_path, notes=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_J), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_J), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].pinned is False




def test_unpinned_row_has_no_leading_pin_gap(tmp_path):
    """Unpinned rows must not reserve empty space where the pin would sit."""
    from src.overlay.notes_display import format_notes_overlay_text, notes_overlay_markup

    controller, overlay, store = _controller(tmp_path, notes=["loose note"])
    project = store.add_project("web", (10, 20, 30))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    selected = next(
        line for line in overlay.last_update().splitlines() if "loose note" in line and "▶" in line
    )
    plain, _ = notes_overlay_markup(format_notes_overlay_text(selected, 200))
    assert plain.startswith("▶ ■ loose note"), plain
    assert PIN_MARKER not in plain




def test_k_is_inert_when_ctrl_or_alt_held(tmp_path):
    """Ctrl+K / Alt+K must not toggle night mode (that combination is compose)."""
    controller, _overlay, store = _controller(tmp_path, notes=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_K), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_K), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].night_mode is False




def test_compose_night_mode_persists_on_save(tmp_path):
    """Saving a compose with night mode on writes the flag to the store."""
    controller, overlay, store = _controller(tmp_path)
    controller.enter_compose()
    controller.handle(_event(ecodes.KEY_K), shift_down=set(), ctrl_down=True)
    _type(controller, "ship it")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert store.read_entries_sorted()[0].night_mode is True
