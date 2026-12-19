"""Tests for test_notes_mode: compose_ctrl scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_compose_ctrl_priority_is_inline_and_persisted(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(_event(ecodes.KEY_H), shift_down=set(), ctrl_down=True)
    high_line = overlay.last_update().splitlines()[0]
    assert high_line.startswith(PRIORITY_ROW_MARKERS["high"])
    plain, markup = notes_overlay_markup(high_line)
    assert "HIGH" not in plain
    assert f'foreground="{PRIORITY_TEXT_COLORS["high"]}"' in markup
    assert controller._editor.buffer == "hi"

    controller.handle(_event(ecodes.KEY_M), shift_down=set(), ctrl_down=True)
    assert overlay.last_update().splitlines()[0].startswith(
        PRIORITY_ROW_MARKERS["medium"]
    )
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), ctrl_down=True)
    assert overlay.last_update().splitlines()[0].startswith(
        PRIORITY_ROW_MARKERS["low"]
    )
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), ctrl_down=True)
    assert not overlay.last_update().splitlines()[0].startswith(
        tuple(PRIORITY_ROW_MARKERS.values())
    )
    controller.handle(_event(ecodes.KEY_H), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_entries_sorted()[0].priority == "high"




def test_compose_ctrl_j_toggles_pin_and_saves_it(tmp_path):
    """Ctrl+J toggles the pin on a draft without inserting or losing text."""
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "ship it")

    controller.handle(
        _event(ecodes.KEY_J), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True
    )
    assert controller._compose_pinned is False
    controller.handle(_event(ecodes.KEY_J), shift_down=set())
    assert controller._editor.buffer == "ship itj"
    controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set())

    controller.handle(_event(ecodes.KEY_J), shift_down=set(), ctrl_down=True)
    assert controller._compose_pinned is True
    assert PIN_MARKER in overlay.last_update().splitlines()[0]
    assert controller._editor.buffer == "ship it"

    controller.handle(_event(ecodes.KEY_J), shift_down=set(), ctrl_down=True)
    assert controller._compose_pinned is False
    controller.handle(_event(ecodes.KEY_J), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    saved = store.read_entries_sorted()[0]
    assert saved.text == "ship it"
    assert saved.pinned is True




def test_compose_ctrl_t_adds_time_without_leaving_text_editor(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(_event(ecodes.KEY_T), shift_down=set(), ctrl_down=True)

    assert controller.mode == "compose"
    assert controller._editor.buffer == "hi"
    assert controller._date_editor_popup["kind"] == "deadline"
    assert "deadline" in overlay.last_update().lower()
    assert "Alt+" not in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    # Close the metadata popup, then submit the compose draft.
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_entries_sorted()[0].deadline is not None




def test_compose_ctrl_digit_tags_first_project_by_slot(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    _add_projects(store, "alpha", "beta")
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), ctrl_down=True)

    assert controller.mode == "compose"
    assert controller._compose_project == store.read_projects()[0].id
    # The colored project square appears at the row's left edge.
    assert PROJECT_ROW_MARKER in overlay.last_update()
    # No literal digit is inserted into the note text.
    assert controller._editor.buffer == "hi"
    # The compose legend advertises Left/Right Ctrl project banks.
    footer = overlay.last_update().splitlines()[-1]
    assert "LCtrl+1-0" in footer or "Ctrl+1-0" in footer




def test_compose_ctrl_digit_selects_second_slot(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    _add_projects(store, "alpha", "beta")
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(_event(ecodes.KEY_2), shift_down=set(), ctrl_down=True)

    assert controller._compose_project == store.read_projects()[1].id




def test_compose_ctrl_digit_toggle_clears_project(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    _add_projects(store, "alpha")
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_1), shift_down=set(), ctrl_down=True)
    assert controller._compose_project is not None

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), ctrl_down=True)

    assert controller._compose_project is None
    # Only the draft line is checked: the compose catalog below it always
    # renders a color square per project, tagged or not.
    assert PROJECT_ROW_MARKER not in overlay.last_update().splitlines()[0]
    assert controller._editor.buffer == "hi"




def test_compose_ctrl_digit_persists_project_on_save(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    _add_projects(store, "alpha", "beta")
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_1), shift_down=set(), ctrl_down=True)

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert store.read_entries_sorted()[0].project == store.read_projects()[0].id
    assert controller.active is False




def test_compose_ctrl_digit_out_of_range_is_noop(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    _add_projects(store, "alpha")  # only one project
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(_event(ecodes.KEY_2), shift_down=set(), ctrl_down=True)

    assert controller._compose_project is None
    assert controller.mode == "compose"
    assert controller._editor.buffer == "hi"




def test_compose_ctrl_zero_selects_tenth_slot(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    _add_projects(store, *(f"p{i}" for i in range(10)))
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(_event(ecodes.KEY_0), shift_down=set(), ctrl_down=True)

    assert controller._compose_project == store.read_projects()[9].id




def test_compose_ctrl_digit_without_projects_is_noop(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), ctrl_down=True)

    assert controller._compose_project is None
    assert controller._editor.buffer == "hi"
    assert controller.mode == "compose"




def test_compose_ctrl_n_toggles_notification_and_ctrl_b_keeps_readline_behavior(
    tmp_path,
):
    controller, overlay, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(_event(ecodes.KEY_B), shift_down=set(), ctrl_down=True)
    assert "🔕" not in overlay.last_update()
    assert controller._editor.cursor == 1  # Existing readline Ctrl+B behavior.
    controller.handle(_event(ecodes.KEY_T), shift_down=set(), ctrl_down=True)
    assert "deadline" in overlay.last_update().lower()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_B), shift_down=set(), ctrl_down=True)
    assert controller._editor.cursor == 0
    assert "🔔" in overlay.last_update().splitlines()[0]
    controller.handle(_event(ecodes.KEY_N), shift_down=set(), ctrl_down=True)
    assert "🔕" in overlay.last_update().splitlines()[0]
    controller.handle(_event(ecodes.KEY_N), shift_down=set(), ctrl_down=True)
    assert "🔔" in overlay.last_update().splitlines()[0]




# -- Compose event date (Ctrl+V) --------------------------------------------


def test_compose_ctrl_v_adds_event_date(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(_event(ecodes.KEY_V), shift_down=set(), ctrl_down=True)

    assert controller.mode == "compose"
    assert controller._event_value is not None
    assert controller._compose_time_focus == "event"
    assert controller._date_editor_popup["kind"] == "event"
    assert "📅" in overlay.last_update()
    assert "Alt+" not in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    entry = store.read_entries_sorted()[0]
    assert entry.event_date is not None
    assert entry.is_event() is True




def test_compose_ctrl_v_plain_arrows_adjust_event_hour(tmp_path):
    controller, overlay, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_V), shift_down=set(), ctrl_down=True)
    initial_hour = controller._event_value.hour

    controller.handle(_event(ecodes.KEY_UP), shift_down=set())

    assert controller._event_value.hour != initial_hour
    assert "[" in overlay.last_update()




def test_compose_ctrl_t_adds_notify_before_when_event_set(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_V), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    controller.handle(_event(ecodes.KEY_T), shift_down=set(), ctrl_down=True)

    assert controller._notify_before_value is not None
    assert controller._deadline_value is None
    assert "🔔" in overlay.last_update().splitlines()[0]
    hint = overlay.last_update().splitlines()[-1]
    assert "clear notify-before" in hint
    assert "↑/↓" in hint
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    entry = store.read_entries_sorted()[0]
    assert entry.notify_before == "01:00:00"
    assert entry.deadline is None




def test_compose_ctrl_v_toggles_event_date_off(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_V), shift_down=set(), ctrl_down=True)
    assert controller._event_value is not None
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    controller.handle(_event(ecodes.KEY_V), shift_down=set(), ctrl_down=True)
    assert controller._event_value is None
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_entries_sorted()[0].event_date is None




def test_compose_ctrl_shift_d_flags_daily(tmp_path):
    # The daily flag moved from bare Ctrl+D to Ctrl+Shift+D so Ctrl+D can
    # duplicate in the browse list; verify the compose badge now toggles on
    # Ctrl+Shift+D.
    controller, overlay, store = _controller(tmp_path, notes=[])
    controller.open_for_trigger(ecodes.KEY_LEFT)  # enter compose
    controller.handle(
        _event(ecodes.KEY_D, 1), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True
    )
    assert "[DAILY]" in overlay.last_update()




def test_compose_ctrl_d_is_noop_not_literal_d(tmp_path):
    # Bare Ctrl+D must not type "d" into the editor (which would also trigger
    # the line editor's delete-forward); it is a silent swallow.
    controller, overlay, store = _controller(tmp_path, notes=[])
    controller.open_for_trigger(ecodes.KEY_LEFT)  # enter compose
    forward, binding, flush = controller.handle(
        _event(ecodes.KEY_D, 1), shift_down=set(), ctrl_down=True
    )
    assert (forward, binding, flush) == (False, None, None)
    # No literal "d" was inserted into the editor buffer (the buffer stays
    # empty; the only "d" on screen now is the updated hint legend).
    assert controller._editor.buffer == ""




def test_compose_ctrl_k_toggles_night_mode_badge(tmp_path):
    """Ctrl+K in compose flips the compose night-mode flag and shows the moon."""
    controller, overlay, _store = _controller(tmp_path)
    controller.enter_compose()
    assert controller._compose_night_mode is False

    controller.handle(_event(ecodes.KEY_K), shift_down=set(), ctrl_down=True)

    assert controller._compose_night_mode is True
    assert NIGHT_MODE_MARKER in overlay.last_update()
    # The hint mentions the binding.
    assert "Ctrl+K night mode" in overlay.last_update()
