"""Tests for test_notes_mode: prompt scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_prompt_letters_do_not_reach_the_editor_shortcuts(tmp_path):
    """While typing, ``e``/``m``/``y`` are characters, not editor commands."""
    controller, _overlay, _store = _open_event_popup(tmp_path)
    controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
    _type(controller, "me")

    assert controller._date_editor_popup["prompt_active"] is True
    assert controller._date_editor_popup.get("recurrence") in (None, "")




def test_prompt_reopens_clean_after_a_previous_use(tmp_path):
    """Reopening the popup must not show a stale phrase or status line."""
    controller, _overlay, _store = _open_event_popup(tmp_path)
    controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
    _type(controller, "zzz")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._date_phrase_status

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert controller._date_editor_popup["prompt_active"] is False
    assert controller._date_phrase_status == ""




@pytest.mark.parametrize("field", ["retry", "dispatch", "goal", "split", "rename"])
def test_prompt_fields_route_shared_editing(tmp_path, field):
    """Route word and line deletion through each prompt's public input.

    Parameters: tmp_path - isolated notes directory; field - prompt being exercised.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, field={field}")
    controller, _, _ = _controller(tmp_path, notes=["isolated task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    if field == "retry":
        controller.mode = "retry_prompt"
        editor = controller._retry_editor
        controller._render_retry_prompt = MagicMock(return_value="")
    elif field == "dispatch":
        controller.mode = "dispatch_prompt"
        editor = controller._dispatch_prompt_editor
        controller._dispatch_prompt_row_count = MagicMock(return_value=0)
        controller._render_dispatch_prompt = MagicMock(return_value="")
    elif field == "goal":
        controller.mode = "goal_refinement"
        controller._goal_refinement_result = SimpleNamespace(status="questions")
        editor = controller._goal_answer_editor
        controller._render_goal_refinement = MagicMock(return_value="")
    elif field == "split":
        controller.mode = "task_split_prompt"
        editor = controller._task_split_prompt_editor
        controller._refresh_task_split_prompt = MagicMock()
    else:
        controller.mode = "project_rename"
        editor = controller._project_rename_editor
        controller._render_project_rename = MagicMock(return_value="")
    editor.reset("one two")
    if field in ("goal", "split"):
        controller.handle(_event(ecodes.KEY_LEFT), shift_down=set(), ctrl_down=True)
        assert editor.cursor == 4, field
        editor.reset("one two")
    controller.handle(_event(ecodes.KEY_W), shift_down=set(), ctrl_down=True)
    assert editor.buffer == "one ", field
    controller.handle(_event(ecodes.KEY_A), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_K), shift_down=set(), ctrl_down=True)
    assert editor.buffer == "", field
    print(None)




@pytest.mark.parametrize("field", ["retry", "dispatch", "goal", "split", "rename"])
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
def test_prompt_fields_documented_keys(tmp_path, field, keycode, ctrl, start, expected_text, expected_cursor):
    """Route each documented shared key through every prompt input path.

    Parameters: tmp_path - isolated notes directory; field - prompt; keycode - input key; ctrl - modifier state; start - initial cursor; expected_text - resulting text; expected_cursor - resulting cursor.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, field={field}, keycode={keycode}, ctrl={ctrl}, start={start}, expected_text={expected_text}, expected_cursor={expected_cursor}")
    controller, _, _ = _controller(tmp_path, notes=["isolated task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    if field == "retry":
        controller.mode = "retry_prompt"
        editor = controller._retry_editor
        controller._render_retry_prompt = MagicMock(return_value="")
    elif field == "dispatch":
        controller.mode = "dispatch_prompt"
        editor = controller._dispatch_prompt_editor
        controller._dispatch_prompt_row_count = MagicMock(return_value=0)
        controller._render_dispatch_prompt = MagicMock(return_value="")
    elif field == "goal":
        controller.mode = "goal_refinement"
        controller._goal_refinement_result = SimpleNamespace(status="questions")
        editor = controller._goal_answer_editor
        controller._render_goal_refinement = MagicMock(return_value="")
    elif field == "split":
        controller.mode = "task_split_prompt"
        editor = controller._task_split_prompt_editor
        controller._refresh_task_split_prompt = MagicMock()
    else:
        controller.mode = "project_rename"
        editor = controller._project_rename_editor
        controller._render_project_rename = MagicMock(return_value="")
    editor.reset("one two")
    editor.cursor = start
    controller.handle(_event(keycode), shift_down=set(), ctrl_down=ctrl)
    assert (editor.buffer, editor.cursor) == (expected_text, expected_cursor), (field, keycode, ctrl)
    print(None)
