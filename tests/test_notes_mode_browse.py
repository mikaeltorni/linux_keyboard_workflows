"""Tests for test_notes_mode: browse scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_browse_left_returns_to_preserved_draft(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["a", "b"])
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # browse
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())  # back to draft
    assert controller.mode == "compose"
    assert controller._editor.buffer == "hi"
    assert "hi" in overlay.last_update()




def test_browse_escape_returns_to_preserved_draft(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["a", "b"])
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # browse
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())   # back to draft
    assert controller.mode == "compose"
    assert controller._editor.buffer == "hi"




def test_browse_delete_does_not_arm_project_delete_confirm(tmp_path):
    """Plain Delete outside the project menu must not open project delete."""
    confirm = RecordingOverlay()
    controller, _, store = _controller(
        tmp_path, notes=["a", "b"], confirm_overlay=confirm
    )
    _add_projects(store, "solo")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())

    assert controller._pending_project_delete is None
    assert store.read_projects()  # project definitions untouched
    # Browse Delete archives the note, not project deletion.
    assert controller.mode == "view"
    assert store.read_newest_first() == ["a"]




def test_browse_filters_persist_to_notes_json(tmp_path):
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    ta = store.add_tag("ship", (1, 2, 3))
    store.set_tags_at(0, [ta.id])
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    _switch_filter_category(controller, "tags")
    controller.handle(_event(ecodes.KEY_1), shift_down=set())
    assert controller.notes == ["gamma"]
    saved = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    assert saved["browse_filters"]["tags"] == [ta.id]
    controller.reset()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller._tag_filter == {ta.id}
    assert controller.notes == ["gamma"]




def test_browse_move_latch_resets_when_list_reopens(tmp_path):
    """A latch armed by a lost release must not outlive a browse reopen.

    A collection-move press that hands the session off to another controller
    (Right opening the code reviewer) or closes the overlay delivers its key
    release to the next controller, so notes mode never sees value-0 and the
    single-fire latch stays armed. Reopening the list must re-arm collection
    moves instead of suppressing every later press as hold spam.
    """
    controller, _, _ = _controller(
        tmp_path, in_progress=["first", "second", "third"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.logger = MagicMock()

    controller.handle(_event(ecodes.KEY_RIGHT, value=1), shift_down=set())
    assert len(controller.done_store.read_entries_sorted()) == 1

    # The release is consumed by the handed-off controller; the list later
    # reopens with the latch still holding KEY_RIGHT and depth stuck at 1.
    controller.enter_view(from_top=True, paginated=False)
    _wait_browse_move_cooldown(controller)

    controller.handle(_event(ecodes.KEY_RIGHT, value=1), shift_down=set())
    assert len(controller.done_store.read_entries_sorted()) == 2
    assert not any(
        call.args and call.args[0] == "notes_mode.py:browse_move_hold_suppressed"
        for call in controller.logger.info.call_args_list
    )




@pytest.mark.parametrize("auto_push,auto_commit,disabled", [(False, True, True), (True, True, False), (True, False, True)])
def test_browse_footer_shows_only_effectively_disabled_autopush(tmp_path, monkeypatch, auto_push, auto_commit, disabled):
    """Render the disabled indicator using the effective notes sync configuration.

    Parameters: tmp_path - scratch root; monkeypatch - patch fixture;
        auto_push - push flag; auto_commit - commit gate; disabled - expected badge.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}, auto_push={auto_push}, auto_commit={auto_commit}, disabled={disabled}")
    controller, overlay, config = _autopush_footer_controller(tmp_path, monkeypatch, auto_push, auto_commit)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    text = format_notes_overlay_text(overlay.last_update(), wrap_char_count=240)
    assert ("AUTO-PUSH OFF" in text) is disabled
    assert "unpushed 3 | 2" in text
    assert "off main" not in text.lower()
    controller.active = False
    print(None)




@pytest.mark.parametrize("has_project", [False, True])
def test_browse_i_routes_project_export_or_images(tmp_path, has_project):
    """Choose project export or image management from the public I key.

    Parameters: tmp_path - isolated notes directory; has_project - whether a project resolves.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, has_project={has_project}")
    controller, _, store = _controller(tmp_path, notes=["task"])
    project = store.add_project("alpha", (1, 2, 3)) if has_project else None
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller._resolve_export_project = MagicMock(return_value=project)
    controller._export_project_notes = MagicMock(return_value=(False, None, None))
    controller._open_images_for_selected = MagicMock(return_value=(False, None, None))
    controller.handle(_event(ecodes.KEY_I), shift_down=set())
    if has_project:
        controller._export_project_notes.assert_called_once_with(project, compress=True, full_history=False)
        controller._open_images_for_selected.assert_not_called()
    else:
        controller._open_images_for_selected.assert_called_once_with(False)
        controller._export_project_notes.assert_not_called()
    print(None)
