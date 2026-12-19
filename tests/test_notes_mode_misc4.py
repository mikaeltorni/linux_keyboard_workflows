"""Tests for test_notes_mode: misc4 scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_parked_session_resumed_on_another_workspace_re_resolves_the_filter(tmp_path):
    # Reported live: Ctrl+W on workspace 4, park, reopen on workspace 5 -> the
    # workspace 4 wall was still in force there because the resume path
    # restored the snapshot verbatim and never re-resolved it.
    controller, _overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=4)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _press_ctrl_w(controller, 4, shift=False)
    assert controller._workspace_filter_active is True

    _park_and_resume_on(controller, 5)
    assert controller._workspace_filter_active is False
    assert sorted(controller.notes) == [
        "on-workspace",
        "other-workspace",
        "unprojected",
    ]

    _park_and_resume_on(controller, 4)
    assert controller._workspace_filter_active is True
    assert controller._workspace_filter_workspace == 4




def test_turning_the_filter_off_on_a_resumed_workspace_leaves_the_original_on(tmp_path):
    # The second half of the live report: turning it off on workspace 5 also
    # turned it off back on workspace 4, because the toggle forgot whichever
    # workspace the stale resolved view pointed at instead of the live desktop.
    controller, _overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=4)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _press_ctrl_w(controller, 4, shift=False)
    _park_and_resume_on(controller, 5)

    # Press Ctrl+W twice on workspace 5: on, then off again.
    _press_ctrl_w(controller, 5, shift=False)
    assert controller._workspace_filter_modes.get(5) is False
    _press_ctrl_w(controller, 5, shift=False)
    assert 5 not in controller._workspace_filter_modes

    # Workspace 4 must be untouched by all of that.
    assert controller._workspace_filter_modes.get(4) is False
    _park_and_resume_on(controller, 4)
    assert controller._workspace_filter_active is True




def test_toggle_reads_the_live_desktop_not_the_resolved_view(tmp_path):
    # Even without a park, a press must act on the desktop the user is on now.
    controller, _overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=4)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _press_ctrl_w(controller, 4, shift=False)
    # Same chord, but the desktop moved under the still-open session: this is
    # workspace 5's first press, so it arms 5 rather than disarming 4.
    _press_ctrl_w(controller, 5, shift=False)
    assert controller._workspace_filter_modes == {4: False, 5: False}
    assert controller._workspace_filter_workspace == 5




def test_each_workspace_remembers_its_own_filter_variant(tmp_path):
    # Workspace 2 on plain Ctrl+W, workspace 5 on Ctrl+Shift+W: reopening on
    # either restores that workspace's own variant, not the other's.
    controller, _overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=2)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _press_ctrl_w(controller, 2, shift=False)
    _reopen_on(controller, 5)
    _press_ctrl_w(controller, 5, shift=True)

    _reopen_on(controller, 2)
    assert controller._workspace_filter_active is True
    assert controller._workspace_filter_include_unprojected is False

    _reopen_on(controller, 5)
    assert controller._workspace_filter_active is True
    assert controller._workspace_filter_include_unprojected is True




def test_toggling_off_only_forgets_the_current_workspace(tmp_path):
    controller, _overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=2)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _press_ctrl_w(controller, 2, shift=False)
    _reopen_on(controller, 5)
    _press_ctrl_w(controller, 5, shift=False)

    # Turn it back off on workspace 5 only.
    _press_ctrl_w(controller, 5, shift=False)
    assert controller._workspace_filter_active is False

    _reopen_on(controller, 5)
    assert controller._workspace_filter_active is False
    # Workspace 2 kept its own setting.
    _reopen_on(controller, 2)
    assert controller._workspace_filter_active is True




def test_unknown_desktop_falls_back_to_no_filter_but_keeps_the_memory(tmp_path):
    # A failing desktop lookup must not filter against a stale workspace, and
    # must not wipe the remembered setting either — it returns with the desktop.
    controller, _overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=2)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _press_ctrl_w(controller, 2, shift=False)

    _reopen_on(controller, None)
    assert controller._workspace_filter_active is False
    assert sorted(controller.notes) == [
        "on-workspace",
        "other-workspace",
        "unprojected",
    ]

    _reopen_on(controller, 2)
    assert controller._workspace_filter_active is True




def test_persisting_workspace_filter_mode_failure_keeps_toggle_working(tmp_path):
    """A failed best-effort write must not break the chord or lose state."""
    controller, _overlay, store, _a, _b = _workspace_filter_setup(
        tmp_path, workspace=2
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    with patch.object(
        store,
        "write_workspace_filter_modes",
        side_effect=OSError("disk unavailable"),
    ):
        _press_ctrl_w(controller, 2, shift=True)

    assert controller._workspace_filter_modes == {2: True}
    assert controller._workspace_filter_active is True




def test_project_cycle_default_follows_the_reopened_workspace(tmp_path):
    # The Ctrl+Alt+←/→ scope and the new-note default read the resolved view,
    # so they follow the workspace the overlay was reopened on.
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    on_two = store.add_project("aa", (10, 20, 30))
    on_five = store.add_project("bb", (40, 50, 60))
    store.set_project_workspace(on_two.id, 2)
    store.set_project_workspace(on_five.id, 5)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _press_ctrl_w(controller, 2, shift=True)
    # Reopen before arming workspace 5: pressing the same chord twice inside
    # one session is the toggle-off path (the desktop cannot change while the
    # overlay holds its grab, so a second press is always a deliberate toggle).
    _reopen_on(controller, 5)
    _press_ctrl_w(controller, 5, shift=True)

    _reopen_on(controller, 5)
    controller.enter_compose()
    assert controller._compose_project == on_five.id

    _reopen_on(controller, 2)
    controller.enter_compose()
    assert controller._compose_project == on_two.id




def test_compose_model_cycle_snaps_effort_and_persists_on_save(tmp_path):
    controller, _overlay, store = _controller(tmp_path)
    controller.enter_compose()
    cycle = controller._model_cycle()
    expected_model, expected_cli = cycle[1]

    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    expected_effort = controller._closest_effort_for_model(
        expected_model, expected_cli, _REASONING_EFFORT_LEVELS[0]
    )
    assert controller._compose_agent_effort == expected_effort

    _type(controller, "agent task")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    entry = store.read_entries_sorted()[0]
    assert entry.text == "agent task"
    assert entry.agent_harness == expected_cli
    assert entry.agent_model == expected_model
    assert entry.agent_effort == expected_effort




def test_compose_hint_advertises_model_and_effort_hotkeys(tmp_path):
    controller, overlay, _store = _controller(tmp_path)
    controller.enter_compose()

    hint = controller._compose_hint()
    assert "Alt+K/L model" in hint
    assert "Alt+I/O provider" in hint
    assert "Alt+,/. effort" in hint




def test_compose_provider_skip_forward_and_back(tmp_path):
    controller, _overlay, store = _controller(tmp_path)
    controller.enter_compose()
    groups = controller._model_provider_groups()
    assert groups, "expected at least one enabled provider group"

    # Unconfigured draft + Alt+O lands on the first model of the first group.
    controller.handle(_event(ecodes.KEY_O), shift_down=set(), alt_down=True)
    first_cli, first_models = groups[0]
    assert controller._compose_agent_harness == first_cli
    assert controller._compose_agent_model == first_models[0][0]

    # Alt+I from the first group wraps back to the last model of the
    # previous (wrapping) group, mirroring the browse-list behavior.
    controller.handle(_event(ecodes.KEY_I), shift_down=set(), alt_down=True)
    prev_cli, prev_models = groups[-1 if len(groups) > 1 else 0]
    assert controller._compose_agent_harness == prev_cli
    assert controller._compose_agent_model == prev_models[-1][0]

    # Draft state persists on save like the model-cycle hotkey.
    _type(controller, "provider task")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    entry = store.read_entries_sorted()[0]
    assert entry.text == "provider task"
    assert entry.agent_harness == prev_cli
    assert entry.agent_model == prev_models[-1][0]




def test_compose_provider_skip_without_alt_types_text(tmp_path):
    controller, _overlay, _store = _controller(tmp_path)
    controller.enter_compose()

    controller.handle(_event(ecodes.KEY_I), shift_down=set())
    controller.handle(_event(ecodes.KEY_O), shift_down=set())

    assert controller._editor.buffer == "io"
    assert controller._compose_agent_harness is None
    assert controller._compose_agent_model is None




def test_missing_original_flash_never_closes_a_newer_popup(tmp_path, monkeypatch):
    from src.hotkey import notes_mode as notes_mode_module
    from src.hotkey.notes_mode import ORIGINAL_RESTORE_KEYCODE

    monkeypatch.setattr(notes_mode_module, "MISSING_ORIGINAL_FLASH_SECONDS", 0.05)
    confirm = RecordingOverlay()
    controller, _, _ = _controller(
        tmp_path, notes=["never rewritten"], confirm_overlay=confirm
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ORIGINAL_RESTORE_KEYCODE), shift_down=set())

    # A real confirmation takes over the popup surface before the tick fires.
    controller._show_confirmation_popup("delete this note?")
    hides_after_takeover = confirm.calls.count(("hide",))
    time.sleep(0.3)

    assert confirm.calls.count(("hide",)) == hides_after_takeover
    assert confirm.last_update() == "delete this note?"




def test_new_note_defaults_to_first_workspace_project(tmp_path):
    # With Ctrl+W on, a fresh compose starts pre-tagged with the workspace's
    # first assigned project instead of "no project".
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    first = store.add_project("aa", (10, 20, 30))
    second = store.add_project("bb", (40, 50, 60))
    store.set_project_workspace(first.id, 2)
    store.set_project_workspace(second.id, 2)
    store.set_project_at(0, first.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _enable_workspace_filter(controller, workspace=2)

    controller.enter_compose()

    assert controller._compose_project == first.id




def test_new_note_has_no_project_without_workspace_filter(tmp_path):
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    project = store.add_project("aa", (10, 20, 30))
    store.set_project_workspace(project.id, 2)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.enter_compose()

    assert controller._compose_project is None




def test_alt_s_arm_refused_without_agents(tmp_path):
    controller, overlay, _ = _controller(tmp_path, in_progress=["work"])
    shutdown, _fired = _shutdown_controller()
    controller.set_auto_shutdown_controller(shutdown)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.list_kind == "active"

    controller.handle(_event(ecodes.KEY_S), shift_down=set(), alt_down=True)

    assert shutdown.is_armed is False
    assert "start an agent first" in overlay.last_update()




def test_alt_s_arms_and_pins_countdown_banner(tmp_path):
    controller, overlay, _ = _controller(tmp_path, in_progress=["work"])
    shutdown, _fired = _shutdown_controller()
    controller.set_auto_shutdown_controller(shutdown)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # A live agent session is observed, so arming is now allowed.
    shutdown.observe(
        live_sessions=["acc-codex-demo"],
        last_writes={},
        now=datetime.now(timezone.utc),
    )

    controller.handle(_event(ecodes.KEY_S), shift_down=set(), alt_down=True)
    assert shutdown.is_armed is True
    assert "AUTO-SHUTDOWN IN" in overlay.last_update()

    # Pressing Alt+S again disarms and removes the banner.
    controller.handle(_event(ecodes.KEY_S), shift_down=set(), alt_down=True)
    assert shutdown.is_armed is False
    assert "AUTO-SHUTDOWN IN" not in overlay.last_update()






def test_compose_save_shows_no_similarity_toast(tmp_path):
    """Saving a duplicate stays toast-free: the live preview already showed it.

    Regression: the post-save amber similarity toast covered the notes list on
    every write; the always-visible compose preview replaced it.
    """
    notifier = _copy_notifier()
    controller, overlay, store = _controller(
        tmp_path, notes=["Add"], copy_notifier=notifier
    )
    controller.open_for_trigger(ecodes.KEY_LEFT)  # compose
    _type(controller, "add")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    notifier.wait_for_dismiss()
    assert not [call for call in notifier.overlay.calls if call[0] == "toast"]
    # The note itself is still stored — dropping the toast changed nothing else.
    assert len(store.read_newest_first()) == 2




def test_compose_initial_delay_starts_when_typing_starts(tmp_path):
    """Opening compose and idling does not consume the initial delay."""
    controller, _overlay, _store = _controller(tmp_path, notes=["Add"])
    controller._dupecheck_interval = 0.0
    controller._dupecheck_initial_delay = 5.0
    controller.open_for_trigger(ecodes.KEY_LEFT)
    # Empty buffer: the clock has not started yet.
    controller._render_compose()
    assert controller._live_dupe_typing_started_at is None
    before = time.monotonic()
    _type(controller, "a")
    controller._render_compose()
    assert controller._live_dupe_typing_started_at is not None
    assert controller._live_dupe_typing_started_at >= before




def test_unreachable_window_consumes_the_schedule_without_relaunching(tmp_path):
    controller, _overlay = _done_note_ready_for_continue(tmp_path)
    controller.handle(_event(ecodes.KEY_R), shift_down={ecodes.KEY_LEFTSHIFT})
    entry = controller.done_store.read_entries_sorted()[0]
    controller._continue_agent = lambda note_id, **kw: None
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(argv)

    fired = controller.run_due_schedules(entry.schedule_due_at() + timedelta(seconds=1))

    assert fired == 0
    assert launched == []
    assert controller.done_store.read_entries_sorted()[0].schedule_due_at() is None




def test_f3_from_browse_still_opens_recurring_tab(tmp_path):
    """Outside event edit, F3 keeps its existing recurring-tab meaning."""
    controller, overlay, store = _controller(tmp_path, notes=["meeting"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    store.update_recurrence_at(0, "weekly:MO")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.mode == "view"

    controller.handle(_event(ecodes.KEY_F3), shift_down=set())
    assert controller.mode == "recurring"
    assert controller._inline_edit_help_visible is False




def test_f3_in_event_popup_is_swallowed_without_changing_the_screen(tmp_path):
    """The recurring-tab key cannot break the modal date editor."""
    controller, overlay, store = _controller(tmp_path, notes=["meeting"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert controller.mode == "event"

    controller.handle(_event(ecodes.KEY_F3), shift_down=set())
    assert controller.mode == "event"
    assert controller._date_editor_popup is not None




def test_recurrence_survives_leaving_and_reopening_the_event_editor(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["standup"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    controller.handle(_event(ecodes.KEY_5), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    # Confirming a fresh rule now asks for its optional from/until days; Esc
    # skips that question and leaves the rule unbounded.
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].recurrence == "weekly:FR"

    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert "Fri" in overlay.last_update()




@pytest.mark.parametrize(
    ("open_key", "kind"),
    ((ecodes.KEY_T, "deadline"), (ecodes.KEY_Y, "schedule")),
)
def test_other_time_hotkeys_use_the_plain_arrow_popup(tmp_path, open_key, kind):
    """Deadline and schedule editing use the same popup interaction model."""
    popup = RecordingOverlay()
    controller, _overlay, store = _controller(
        tmp_path, notes=["task"], confirm_overlay=popup
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(open_key), shift_down=set())

    assert controller._date_editor_popup["kind"] == kind
    assert "alt+" not in popup.last_update().lower()
    selected = controller._entry_at_unified_index(0)
    before = (
        selected.deadline_datetime()
        if kind == "deadline"
        else selected.schedule_duration_value()
    )
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    selected = controller._entry_at_unified_index(0)
    after = (
        selected.deadline_datetime()
        if kind == "deadline"
        else selected.schedule_duration_value()
    )
    assert after != before




def test_removing_the_event_also_clears_its_recurrence(tmp_path):
    """A repeat rule without an event date is meaningless, so Ctrl+E drops it."""
    controller, _, store = _controller(tmp_path, notes=["standup"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    controller.handle(_event(ecodes.KEY_1), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence == "weekly:MO"

    controller.handle(_event(ecodes.KEY_E), shift_down=set(), ctrl_down=True)
    entry = store.read_entries_sorted()[0]
    assert entry.event_date is None
    assert entry.recurrence is None
    assert controller.mode == "view"




def test_f3_opens_the_recurring_tab(tmp_path):
    controller, overlay, _ = _recurring_controller(tmp_path)

    controller.handle(_event(ecodes.KEY_F3), shift_down=set())

    assert controller.mode == "recurring"
    rendered = overlay.last_update()
    assert "🔁" in rendered
    assert "Mon, Wed" in rendered
    assert "standup" in rendered




def test_creating_a_rule_asks_for_the_window_on_confirm(tmp_path):
    """Finishing the editor after creating a rule opens the bounds popup."""
    controller, _, _, popup = _rule_editor(tmp_path)
    assert controller.mode == "event"

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller.mode == "recurrence_window"
    rendered = popup.last_update()
    assert "from" in rendered and "until" in rendered
    assert "esc-skip" in rendered




def test_picking_more_weekdays_does_not_interrupt_with_the_popup(tmp_path):
    """The prompt waits for the whole rule; mid-pick the editor stays put."""
    controller, _, store, popup = _rule_editor(tmp_path)

    controller.handle(_event(ecodes.KEY_3), shift_down=set())

    assert controller.mode == "event"
    assert store.read_entries_sorted()[0].recurrence == "weekly:MO,WE"
    assert "from" not in popup.last_update().lower()
    assert "event date" in popup.last_update().lower()




def test_skipping_the_window_leaves_the_rule_unbounded(tmp_path):
    """Esc answers "no bounds" — the historical always-on rule."""
    controller, _, store, _ = _rule_editor(tmp_path)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller.mode == "view"
    entry = store.read_entries_sorted()[0]
    assert entry.recurrence == "weekly:MO"
    assert entry.recurrence_start is None and entry.recurrence_end is None




def test_clearing_the_rule_cancels_the_pending_window_prompt(tmp_path):
    """No rule, no bounds to ask about."""
    controller, _, store, popup = _rule_editor(tmp_path)

    controller.handle(_event(ecodes.KEY_0), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].recurrence is None




def test_w_reopens_the_window_prompt_for_an_existing_rule(tmp_path):
    """The bounds stay editable later — W in the event editor reopens them."""
    popup = RecordingOverlay()
    controller, _, store = _controller(
        tmp_path, notes=["standup"], confirm_overlay=popup
    )
    store.update_event_date_at(0, "2030-05-06T09:00:00+00:00")
    store.update_recurrence_at(0, "weekly:MO")
    store.update_recurrence_window_at(0, "2030-05-06", "2030-06-24")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())

    controller.handle(_event(ecodes.KEY_W), shift_down=set())

    assert controller.mode == "recurrence_window"
    rendered = popup.last_update().replace("[", "").replace("]", "")
    assert "06.05.2030" in rendered and "24.06.2030" in rendered




def test_w_is_ignored_when_the_note_does_not_repeat(tmp_path):
    popup = RecordingOverlay()
    controller, _, store = _controller(
        tmp_path, notes=["one off"], confirm_overlay=popup
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())

    controller.handle(_event(ecodes.KEY_W), shift_down=set())

    assert controller.mode == "event"




def test_revealed_benched_row_gets_a_grey_background(tmp_path):
    """A benched note shown by F7 carries the grey row-background prefix."""
    # The newest note ("bench me") is the selected top row when the list opens.
    controller, _, _ = _controller(tmp_path, notes=["keep", "bench me"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F6), shift_down=set())
    controller.handle(_event(ecodes.KEY_F7), shift_down=set())

    grey_prefix = DEADLINE_BG_ROW_MARKER + BENCHED_BACKGROUND_HEX
    rows = [line for line in controller._render_view().split("\n") if grey_prefix in line]
    assert rows, controller._render_view()
    assert all("bench me" in row for row in rows)

    # Hiding the bench again removes the washed row entirely.
    controller.handle(_event(ecodes.KEY_F7), shift_down=set())
    assert grey_prefix not in controller._render_view()




def test_f7_bench_reveal_survives_a_restart(tmp_path):
    """F7 persists to the store so a new controller opens with the bench shown."""
    controller, _, store = _controller(tmp_path, notes=["keep", "bench me"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F6), shift_down=set())
    assert controller.bench_revealed is False
    controller.handle(_event(ecodes.KEY_F7), shift_down=set())
    assert controller.bench_revealed is True
    assert store.read_bench_revealed() is True

    restarted, _, _ = _controller(tmp_path)
    restarted.open_for_trigger(ecodes.KEY_DOWN)
    assert restarted.bench_revealed is True
    assert "bench me" in "\n".join(restarted.notes)

    restarted.handle(_event(ecodes.KEY_F7), shift_down=set())
    assert restarted.bench_revealed is False
    again, _, _ = _controller(tmp_path)
    again.open_for_trigger(ecodes.KEY_DOWN)
    assert again.bench_revealed is False




def test_monthly_and_yearly_replace_each_other_and_the_weekly_rule(tmp_path):
    """One event carries one frequency: the newest choice wins."""
    controller, _, store = _controller(tmp_path, notes=["rent"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())

    controller.handle(_event(ecodes.KEY_1), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence == "weekly:MO"
    controller.handle(_event(ecodes.KEY_M), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence.startswith("monthly:")
    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence.startswith("yearly:")
    # A weekday key switches the event back to a weekly rule from scratch.
    controller.handle(_event(ecodes.KEY_3), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence == "weekly:WE"
    controller.handle(_event(ecodes.KEY_0), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence is None




def test_monthly_and_yearly_keys_are_documented(tmp_path):
    """The hint row and the F3 panel both advertise the new frequencies."""
    from src.hotkey.notes_help import render_event_edit_help_lines

    controller, overlay, store = _controller(tmp_path, notes=["rent"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    rendered = overlay.last_update()
    assert "m/y monthly/yearly" in rendered
    panel = "\n".join(render_event_edit_help_lines())
    assert "repeat monthly on this day" in panel
    assert "repeat yearly on this date" in panel




def test_park_in_compose_resumed_on_another_workspace_keeps_the_draft(tmp_path):
    # The resume-time filter re-resolve reloads browse lists; a session parked
    # mid-compose must still come back with its draft and mode intact.
    controller, _overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=4)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _press_ctrl_w(controller, 4, shift=False)
    controller.enter_compose()
    _type(controller, "hello")
    parked_text = controller._editor.buffer

    _park_and_resume_on(controller, 5)
    assert controller.mode == "compose"
    assert controller._editor.buffer == parked_text
    assert controller._workspace_filter_active is False




def test_worktree_merge_hotkey_documented_in_the_help_catalog(tmp_path):
    """O / Shift+O are discoverable on the F1 sheet, not the compact hint."""
    controller, overlay, _store = _controller(tmp_path, notes=["a"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    hint = overlay.last_update() or ""
    assert "o-merge" not in hint.lower()
    _assert_help_documents(
        "merge primary/master into the highlighted in-progress worktree",
        "merge primary/master into every in-progress worktree",
    )




def test_p_opens_the_date_phrase_prompt_inside_the_event_popup(tmp_path):
    """``p`` swaps the field row for a free-text line instead of adjusting."""
    controller, overlay, _ = _open_event_popup(tmp_path)
    assert controller._date_editor_popup.get("prompt_active") is False

    controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
    assert controller._date_editor_popup["prompt_active"] is True
    assert controller.mode == "event"
    assert "tuesday" in overlay.last_update().lower()




def test_typed_phrase_fills_the_event_start_and_end(tmp_path):
    """A locally understood phrase is applied without touching the network."""
    controller, _overlay, _store = _open_event_popup(tmp_path)
    controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
    _type(controller, "tomorrow")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller._date_editor_popup["prompt_active"] is False
    expected = (datetime.now() + timedelta(days=1)).date()
    assert controller._event_value is not None
    assert controller._event_value.date() == expected




def test_typed_phrase_survives_into_the_saved_note(tmp_path):
    """Enter on the popup persists the phrase-filled datetime to the store."""
    controller, _overlay, store = _open_event_popup(tmp_path)
    controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
    _type(controller, "tomorrow")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    stored = store.read_entries_sorted()[0].event_date_datetime()
    assert stored is not None
    assert stored.date() == (datetime.now() + timedelta(days=1)).date()




def test_unparsable_phrase_keeps_the_prompt_open_with_a_status(tmp_path):
    """Nonsense text must not close the prompt or wipe the note's date."""
    controller, overlay, _store = _open_event_popup(tmp_path)
    controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
    _type(controller, "zzz qqq")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller._date_editor_popup["prompt_active"] is True
    assert controller._date_phrase_status
    assert controller._date_editor_popup is not None
    assert "zzz" in overlay.last_update() or controller._date_phrase_status
