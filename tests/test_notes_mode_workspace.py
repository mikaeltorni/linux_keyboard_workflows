"""Tests for test_notes_mode: workspace scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_workspace_filter_chords_reach_the_f1_help_catalog(tmp_path):
    """Find both workspace filters across the rendered F1 pages.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    _wait_help_render(controller)
    pages = []
    for index in range(controller._help_pages_now()):
        pages.append(overlay.last_update())
        if index + 1 < controller._help_pages_now():
            controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
            _wait_help_render(controller)
    text = "\n".join(pages)
    assert "Ctrl+W" in text and "hide tasks with" in text
    assert "Ctrl+Shift+W" in text and "including tasks" in text
    _assert_help_documents("hide tasks with no project", "including tasks with no project")
    print(None)




def test_workspace_filter_chords_switch_views_and_toggle_off(tmp_path):
    controller, overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=2)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=2
    ):
        controller.handle(
            _event(ecodes.KEY_W), shift_down=set(), ctrl_down=True, right_ctrl_down=False
        )
        assert "unprojected" not in controller.notes
        controller.handle(
            _event(ecodes.KEY_W),
            shift_down={ecodes.KEY_LEFTSHIFT},
            ctrl_down=True,
            right_ctrl_down=False,
        )
        assert controller._workspace_filter_active is True
        assert "unprojected" in controller.notes
        controller.handle(
            _event(ecodes.KEY_W),
            shift_down={ecodes.KEY_LEFTSHIFT},
            ctrl_down=True,
            right_ctrl_down=False,
        )
    assert controller._workspace_filter_active is False
    assert controller._workspace_filter_include_unprojected is False
    assert sorted(controller.notes) == [
        "on-workspace",
        "other-workspace",
        "unprojected",
    ]




def test_workspace_filter_setting_is_remembered_per_workspace(tmp_path):
    # Ctrl+Shift+W on workspace 2 must not follow the user to workspace 5:
    # each desktop keeps whatever it was last set to.
    controller, _overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=2)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _press_ctrl_w(controller, 2, shift=True)
    assert controller._workspace_filter_active is True
    assert controller._workspace_filter_include_unprojected is True

    # Workspace 5 has no remembered setting, so it opens unfiltered.
    _reopen_on(controller, 5)
    assert controller._workspace_filter_active is False
    assert sorted(controller.notes) == [
        "on-workspace",
        "other-workspace",
        "unprojected",
    ]

    # Returning to workspace 2 restores its Ctrl+Shift+W view.
    _reopen_on(controller, 2)
    assert controller._workspace_filter_active is True
    assert controller._workspace_filter_include_unprojected is True




def test_workspace_filter_modes_persist_across_controller_restart(tmp_path):
    """A second controller on the same store restores each saved view."""
    controller, _overlay, _store, _a, _b = _workspace_filter_setup(
        tmp_path, workspace=2
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _press_ctrl_w(controller, 2, shift=False)
    _press_ctrl_w(controller, 5, shift=True)

    document = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    assert document["workspace_filter_modes"] == {"2": False, "5": True}

    restarted, _overlay, _store, _a, _b = _workspace_filter_setup(
        tmp_path, workspace=2
    )
    assert restarted._workspace_filter_modes == {2: False, 5: True}

    restarted.open_for_trigger(ecodes.KEY_DOWN)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=5
    ):
        pass
    # The fresh open above was on the test host desktop; force a reopen on 5.
    _reopen_on(restarted, 5)
    assert restarted._workspace_filter_active is True
    assert restarted._workspace_filter_include_unprojected is True

    _reopen_on(restarted, 2)
    assert restarted._workspace_filter_active is True
    assert restarted._workspace_filter_include_unprojected is False




def test_workspace_filter_toggle_off_persists_the_removal(tmp_path):
    """Turning a view off removes its saved key for the next start too."""
    controller, _overlay, _store, _a, _b = _workspace_filter_setup(
        tmp_path, workspace=2
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _press_ctrl_w(controller, 2, shift=True)
    _press_ctrl_w(controller, 2, shift=True)

    assert controller._workspace_filter_modes == {}
    document = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    assert "workspace_filter_modes" not in document




def test_workspace_is_captured_once_and_reused_for_list_reloads(tmp_path):
    # Capture the desktop on entry for workspace pinning and Trello, then
    # reuse it during CX/model edits instead of blocking the evdev thread.
    controller, _overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=2)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=2
    ) as lookup:
        controller.open_for_trigger(ecodes.KEY_DOWN)
        assert lookup.call_count == 1
        controller._reload_active_lists()
        controller._reload_active_lists()
    assert lookup.call_count == 1
    assert controller._workspace_filter_active is False




def test_workspace_filter_view_draws_no_workspace_top_rule(tmp_path):
    """With Ctrl+W on, every row is already this desktop's — no rule."""
    from src.overlay.notes_display import WORKSPACE_TOP_RULE_MARKER

    controller, _overlay, _store = _workspace_top_setup(tmp_path, workspace=2)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=2
    ):
        controller.open_for_trigger(ecodes.KEY_DOWN)
        controller.handle(
            _event(ecodes.KEY_W),
            shift_down=set(),
            ctrl_down=True,
            right_ctrl_down=False,
        )

    assert controller._workspace_filter_active is True
    assert controller._workspace_top_count == 0
    assert WORKSPACE_TOP_RULE_MARKER not in controller._render_view()




def test_workspace_top_rule_renders_as_a_light_blue_dashed_full_width_line():
    """The helper expands the marker to a dashed rule spanning the window."""
    from src.overlay.notes_display import (
        WORKSPACE_TOP_RULE_MARKER,
        WORKSPACE_TOP_RULE_TEXT_COLOR,
        _MARKER_COLORS,
        format_notes_overlay_text,
    )

    rendered = format_notes_overlay_text(
        f"head\n{WORKSPACE_TOP_RULE_MARKER}\ntail", 40
    )
    rule_line = next(
        line
        for line in rendered.split("\n")
        if line.startswith(WORKSPACE_TOP_RULE_MARKER)
    )
    body = rule_line[len(WORKSPACE_TOP_RULE_MARKER) :]
    assert body.startswith("- - -")
    assert set(body) <= {"-", " "}
    assert 38 <= len(body) <= 40
    assert _MARKER_COLORS[WORKSPACE_TOP_RULE_MARKER] == WORKSPACE_TOP_RULE_TEXT_COLOR
    assert WORKSPACE_TOP_RULE_TEXT_COLOR == "#7fc7ff"




def test_workspace_filter_uses_configured_key(tmp_path, monkeypatch):
    """Route the configured workspace filter through the public controller.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture replacing the key.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_input

    monkeypatch.setattr(notes_mode_input, "WORKSPACE_FILTER_KEYCODE", ecodes.KEY_F13)
    controller, _, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller._toggle_workspace_filter = MagicMock(return_value=(False, None, None))
    controller.handle(_event(ecodes.KEY_F13), shift_down=set(), ctrl_down=True)
    controller._toggle_workspace_filter.assert_called_once_with(include_unprojected=False)
    print(None)
