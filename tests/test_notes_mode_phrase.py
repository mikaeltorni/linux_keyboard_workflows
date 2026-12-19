"""Tests for test_notes_mode: phrase scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_phrase_automation_commit_agent_launch_from_in_progress_sets_linkage_env(tmp_path):
    controller, _overlay, _store = _controller(tmp_path, in_progress=["ship it"])
    controller._reload_active_lists()
    launcher = MagicMock()
    controller.agent_launcher = launcher
    entry = controller.in_progress_entries[0]
    controller._agent_note_id = entry.id
    controller._agent_note = entry.text
    controller._agent_cli = "ga"
    controller._agent_path = str(tmp_path)
    controller._launch_agent()
    launcher.assert_called_once()
    extra_env = launcher.call_args.args[2]
    assert extra_env[PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV] == entry.id
    assert extra_env[PHRASE_AUTOMATION_NOTES_FILE_ENV] == str(
        controller.in_progress_store.path
    )




def test_phrase_automation_commit_agent_launch_from_todo_omits_linkage(tmp_path):
    controller, _overlay, store = _controller(tmp_path, notes=["todo only"])
    controller._agent_note_id = store.read_entries_sorted()[0].id
    controller._agent_note = "todo only"
    controller._agent_cli = "ga"
    controller._agent_path = str(tmp_path)
    assert controller._agent_launch_extra_env() == {}




def test_phrase_prompt_fills_a_schedule_duration(tmp_path):
    """Duration editors accept "90 min" style phrases from the same prompt."""
    controller, _overlay, _store = _controller(tmp_path, notes=["sprint"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    assert controller._date_editor_popup["kind"] == "schedule"

    controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
    controller._date_phrase_editor.reset("90 min")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller._schedule_value == timedelta(minutes=90)
    assert controller._date_editor_popup["prompt_active"] is False




def test_phrase_the_grammar_misses_is_resolved_by_the_model_worker(tmp_path):
    """An exotic phrase goes to the worker and lands on the hotkey thread."""
    resolved = datetime.now().astimezone().replace(
        microsecond=0
    ) + timedelta(days=5)
    service = _StubDatePhraseService(
        DatePhraseResult(status=STATUS_OK, start=resolved, source="model")
    )
    controller, _overlay, _store = _open_event_popup(tmp_path)
    controller.date_phrase_service = service
    controller._date_phrase_thread_runner = lambda run: run()

    controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
    _type(controller, "the day after the sprint review")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    # The worker ran synchronously here, but the answer must still be applied
    # by the drain on the hotkey thread, never from the worker itself.
    assert controller._event_value is None or controller._event_value != resolved
    controller.drain_date_phrase_result()
    assert controller._event_value == resolved
    assert [call[2] for call in service.calls] == [False, True]




@pytest.mark.parametrize("field", ["phrase", "owner"])
def test_phrase_and_owner_route_shared_editing_keys(tmp_path, field):
    """Apply word and line deletion through each field's input route.

    Parameters: tmp_path - isolated notes directory; field - editor to exercise.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, field={field}")
    if field == "phrase":
        controller, _, _ = _open_event_popup(tmp_path)
        controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
        editor = controller._date_phrase_editor
    else:
        controller, _, _ = _controller(tmp_path, notes=["isolated task"])
        controller.open_for_trigger(ecodes.KEY_DOWN)
        controller.mode = "clone_owner"
        editor = controller._clone_owner_editor
    editor.reset("one two")
    controller.handle(_event(ecodes.KEY_W), shift_down=set(), ctrl_down=True)
    assert editor.buffer == "one ", field
    controller.handle(_event(ecodes.KEY_A), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_K), shift_down=set(), ctrl_down=True)
    assert editor.buffer == "", field
    print(None)




@pytest.mark.parametrize("field", ["phrase", "owner"])
@pytest.mark.parametrize(
    ("keycode", "ctrl", "start", "expected_text", "expected_cursor"),
    [
        (ecodes.KEY_LEFT, False, 4, "one two", 3),
        (ecodes.KEY_RIGHT, False, 4, "one two", 5),
        (ecodes.KEY_HOME, False, 4, "one two", 0),
        (ecodes.KEY_END, False, 4, "one two", 7),
        (ecodes.KEY_BACKSPACE, False, 4, "onetwo", 3),
        (ecodes.KEY_DELETE, False, 4, "one wo", 4),
        (ecodes.KEY_RIGHT, True, 0, "one two", 3),
        (ecodes.KEY_BACKSPACE, True, 7, "one ", 4),
        (ecodes.KEY_DELETE, True, 0, " two", 0),
        (ecodes.KEY_A, True, 4, "one two", 0),
        (ecodes.KEY_E, True, 4, "one two", 7),
        (ecodes.KEY_B, True, 4, "one two", 3),
        (ecodes.KEY_U, True, 4, "two", 0),
        (ecodes.KEY_K, True, 4, "one ", 4),
        (ecodes.KEY_W, True, 7, "one ", 4),
        (ecodes.KEY_D, True, 4, "one wo", 4),
        (ecodes.KEY_H, True, 4, "onetwo", 3),
    ],
)
def test_phrase_and_owner_documented_editing_keys(tmp_path, field, keycode, ctrl, start, expected_text, expected_cursor):
    """Apply each documented editing key through the real controller route.

    Parameters: tmp_path - isolated notes directory; field - editor; keycode - input key; ctrl - modifier state; start - initial cursor; expected_text - resulting text; expected_cursor - resulting cursor.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, field={field}, keycode={keycode}, ctrl={ctrl}, start={start}, expected_text={expected_text}, expected_cursor={expected_cursor}")
    if field == "phrase":
        controller, _, _ = _open_event_popup(tmp_path)
        controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
        editor = controller._date_phrase_editor
    else:
        controller, _, _ = _controller(tmp_path, notes=["isolated task"])
        controller.open_for_trigger(ecodes.KEY_DOWN)
        controller.mode = "clone_owner"
        editor = controller._clone_owner_editor
    editor.reset("one two")
    editor.cursor = start
    controller.handle(_event(keycode), shift_down=set(), ctrl_down=ctrl)
    assert (editor.buffer, editor.cursor) == (expected_text, expected_cursor), (field, keycode, ctrl)
    print(None)
