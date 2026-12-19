"""Tests for test_notes_mode: autorepeat scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



# -- Autorepeat: block data-changing keys, allow navigation -----------------


def test_autorepeat_right_on_todo_promotes_without_repeat_done(tmp_path):
    """Held Right after promote must not keep marking notes done."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["task"]
    assert controller.done_store.read_newest_first() == []
    for _ in range(5):
        controller.handle(_event(ecodes.KEY_RIGHT, value=2), shift_down=set())
    assert controller.in_progress_store.read_newest_first() == ["task"]
    assert controller.done_store.read_newest_first() == []




def test_autorepeat_enter_in_agent_menu_advances_once(tmp_path):
    """Held Enter in the agent selector must not march through every stage."""
    controller, _, store, launcher, root = _repo_controller(tmp_path, notes=["ship it"])
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "agent"
    assert controller._agent_stage == "cli"
    for _ in range(5):
        controller.handle(_event(ecodes.KEY_ENTER, value=2), shift_down=set())
    assert controller._agent_stage == "cli"
    launcher.assert_not_called()




def test_autorepeat_ctrl_enter_paste_binding_fires_once(tmp_path):
    """Held Ctrl+Enter must not emit multiple paste bindings."""
    controller, _, _ = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    bindings = []
    for repeat in range(5):
        _, binding, _ = controller.handle(
            _event(ecodes.KEY_ENTER, value=1 if repeat == 0 else 2),
            shift_down=set(),
            ctrl_down=True,
        )
        if binding is not None:
            bindings.append(binding)
    assert len(bindings) == 1
    assert bindings[0].action == "paste_command"




def test_autorepeat_up_down_moves_browse_cursor(tmp_path):
    """Held ↑/↓ must still move the browse cursor across repeats."""
    controller, _, _ = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.cursor == 0
    for _ in range(2):
        controller.handle(_event(ecodes.KEY_DOWN, value=2), shift_down=set())
    assert controller.cursor == 2




def test_autorepeat_filter_up_down_moves_cursor(tmp_path):
    """Held ↑/↓ in the unified S filter menu must move _filter_cursor."""
    controller, _, *_ = _filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    assert controller.mode == "filter"
    assert controller._filter_cursor == 0
    for _ in range(2):
        controller.handle(_event(ecodes.KEY_DOWN, value=2), shift_down=set())
    assert controller._filter_cursor == 2




def test_autorepeat_sweep_priority_with_held_up_down(tmp_path):
    """Armed priority sweep must still replicate onto neighbors on held ↑/↓."""
    controller, _, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_H), shift_down=set())
    assert store.read_entries_sorted()[0].priority == "high"
    for _ in range(2):
        controller.handle(_event(ecodes.KEY_DOWN, value=2), shift_down=set())
    for entry in store.read_entries_sorted():
        assert entry.priority == "high"




def test_autorepeat_sweep_key_does_not_retoggle(tmp_path):
    """The armed sweep key's own autorepeat must not re-toggle the first note."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_H), shift_down=set())
    assert store.read_entries_sorted()[0].priority == "high"
    for _ in range(5):
        controller.handle(_event(ecodes.KEY_H, value=2), shift_down=set())
    assert store.read_entries_sorted()[0].priority == "high"




def test_autorepeat_compose_enter_saves_once(tmp_path):
    """Held Enter in compose must not save duplicate notes."""
    controller, _, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    for repeat in range(5):
        controller.handle(
            _event(ecodes.KEY_ENTER, value=1 if repeat == 0 else 2),
            shift_down=set(),
        )
    assert store.read_newest_first() == ["hi"]
    assert controller.mode == "view"




def test_autorepeat_compose_typing_repeats(tmp_path):
    """Held typing keys in compose must still insert characters."""
    controller, _, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    controller.handle(_event(ecodes.KEY_H), shift_down=set())
    for _ in range(3):
        controller.handle(_event(ecodes.KEY_H, value=2), shift_down=set())
    assert controller._editor.buffer == "hhhh"




def test_autorepeat_compose_alt_up_adjusts_deadline_repeatedly(tmp_path):
    """Holding Alt+↑ in compose must keep adjusting the deadline field.

    Before this fix Alt+↑/↓ was single-fire inside the compose editor's time
    block, so a held key adjusted the value only once and the user had to tap
    the arrow once per step.
    """
    controller, overlay, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_T), shift_down=set(), ctrl_down=True)
    initial_deadline = controller._deadline_value
    initial_caret = controller._editor.cursor

    for _ in range(5):
        controller.handle(
            _event(ecodes.KEY_UP, value=2), shift_down=set(), alt_down=True
        )
    # Five repeated Alt+Up steps advance the hour field by five hours.
    assert controller._deadline_value != initial_deadline
    hours = (controller._deadline_value - initial_deadline).total_seconds() / 3600
    assert int(hours) % 24 == 5
    # The text caret must not move while adjusting the time block.
    assert controller._editor.cursor == initial_caret




def test_autorepeat_compose_alt_up_blocked_without_time_block(tmp_path):
    """Held Alt+↑ in compose must not browse-from-compose when no time is shown."""
    controller, _, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    assert controller._compose_time_focus is None
    initial = controller._editor.cursor
    for _ in range(5):
        controller.handle(
            _event(ecodes.KEY_UP, value=2), shift_down=set(), alt_down=True
        )
    # With no time block, Alt+Up must stay single-fire and never browse.
    assert controller._editor.cursor == initial
