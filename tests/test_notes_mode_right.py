"""Tests for test_notes_mode: right scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_right_promotes_every_selected_todo_note(tmp_path):
    """Right applies the todo-to-in-progress action to the whole selection."""
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=_SHIFT)

    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())

    assert store.read_newest_first() == ["a"]
    assert sorted(controller.in_progress_store.read_newest_first()) == ["b", "c"]
    assert "☑" not in overlay.last_update()




def test_right_on_empty_list_closes_view(tmp_path):
    controller, overlay, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    decision = controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert decision == (False, None, None)
    assert controller.active is False
    assert overlay.calls[-1] == ("hide",)




def test_right_on_in_progress_moves_note_into_done(tmp_path):
    controller, _, store = _controller(
        tmp_path, notes=["a"], in_progress=["working"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert store.read_newest_first() == ["a"]
    assert controller.in_progress_store.read_newest_first() == []
    assert controller.done_store.read_newest_first() == ["working"]




def test_right_on_non_vibe_in_progress_opens_review_before_done(tmp_path):
    review = _CompletionReviewOpener()
    controller, _overlay, store = _controller(
        tmp_path, notes=["todo"], in_progress=["working"], review_controller=review
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    entry = controller._entry_at_unified_index(controller.cursor)
    assert entry is not None

    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())

    assert review.opened == [entry.id]
    assert controller.in_progress_store.read_newest_first() == ["working"]
    assert controller.done_store.read_newest_first() == []
    assert store.read_newest_first() == ["todo"]




def test_right_on_vibe_in_progress_keeps_direct_done_path(tmp_path):
    review = _CompletionReviewOpener()
    controller, _overlay, store = _controller(
        tmp_path, in_progress=["working"], review_controller=review
    )
    project = store.add_project("Fast", (40, 80, 120))
    assert project is not None
    store.set_project_vibe(project.id, True)
    controller.in_progress_store.set_project_at(0, project.id)
    controller.enter_view(from_top=True, paginated=False)

    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())

    assert review.opened == []
    assert controller.in_progress_store.read_newest_first() == []
    assert controller.done_store.read_newest_first() == ["working"]




def test_right_assigns_selected_project_to_note(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "hab")
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert controller.mode == "view"
    tagged = store.read_entries_sorted()[0]
    assert tagged.project == store.read_projects()[0].id
    # The list row now carries the leftmost colored project square marker.
    assert PROJECT_ROW_MARKER in overlay.last_update()




def test_right_assigns_selected_tag_to_note_and_renders_marker(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    _add_tag(controller, "hab")
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert controller.mode == "view"
    tagged = store.read_entries_sorted()[0]
    assert tagged.tags == [store.read_tags()[0].id]
    # The browse row now carries a colored user-named tag token at its tail.
    assert TAG_ROW_MARKER in overlay.last_update()




def test_right_on_todo_moves_to_in_progress(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["start me"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["start me"]
    assert "▶ start me" in overlay.last_update()
    assert overlay.last_update().find("In Progress") < overlay.last_update().find("Todo")




def test_right_on_todo_shows_yellow_workflow_notification(tmp_path):
    notifier = _workflow_notifier()
    controller, _overlay, store = _controller(
        tmp_path, notes=["start me"], workflow_notifier=notifier
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    toast_overlay = notifier.overlay
    assert ("set_color", f"rgba({IN_PROGRESS_RGB[0]}, {IN_PROGRESS_RGB[1]}, {IN_PROGRESS_RGB[2]}, 0.94)") in toast_overlay.calls
    assert ("set_position", CORNER) in toast_overlay.calls
    assert ("update", "start me") in toast_overlay.calls
    assert store.read_newest_first() == []




def test_right_on_in_progress_shows_green_workflow_notification_with_progress(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    project = store.add_project("Ship", color=(40, 80, 120))
    assert project is not None
    store.add("todo left", project=project.id)
    in_progress_store = NotesStore(path=path, collection="in_progress_notes")
    in_progress_store.add("finish me", project=project.id)
    notifier = _workflow_notifier()
    controller = NotesModeController(
        store=store,
        translator=MagicMock(),
        overlay=RecordingOverlay(),
        in_progress_store=in_progress_store,
        done_store=NotesStore(path=path, collection="done_notes", max_entries=200),
        workflow_notifier=notifier,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    completion = store.project_completion()[project.id]
    gauge = format_progress_bar(completion.percent)
    assert len(gauge) == 8
    toast_overlay = notifier.overlay
    update_text = next(call[1] for call in toast_overlay.calls if call[0] == "update")
    assert "finish me" in update_text
    assert f"{gauge} {completion.percent}% {completion.done}/{completion.total}" in update_text
    assert ("set_color", f"rgba({DONE_RGB[0]}, {DONE_RGB[1]}, {DONE_RGB[2]}, 0.94)") in toast_overlay.calls
    assert ("set_position", CORNER) in toast_overlay.calls




def test_right_on_blocked_promotes_to_in_progress(tmp_path):
    """The Blocked tab shares the todo tab's Right key: it promotes to in progress."""
    controller, overlay, store = _controller(tmp_path, blocked=["stuck"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "blocked":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert controller.blocked_store.read_newest_first() == []
    assert store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["stuck"]
    assert "In Progress" in overlay.last_update()
