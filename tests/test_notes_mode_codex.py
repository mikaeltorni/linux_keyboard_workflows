"""Tests for test_notes_mode: codex scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



@pytest.mark.parametrize("project_menu", [False, True])
def test_codex_number_shortcut_assigns_project_without_retagging(tmp_path, project_menu):
    """Ctrl+Shift+digits owns neither project slots nor monitor placement."""
    controller, overlay, store = _controller(tmp_path, notes=["ship it"])
    project = store.add_project("web", (10, 20, 30))
    store.set_project_at(0, project.id)
    controller._codex_instance_rows = lambda: [{"id": 1}, {"id": 2}]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    if project_menu:
        controller.handle(_event(ecodes.KEY_P), shift_down=set())
    for key, expected in ((ecodes.KEY_1, 1), (ecodes.KEY_2, 2), (ecodes.KEY_0, None)):
        assert controller.handle(_event(key), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True) == (False, None, None)
        assert store.read_projects()[0].agent_codex_instance == expected
        assert store.read_entries_sorted()[0].project == project.id
        assert controller.mode == ("project" if project_menu else "view")
    controller.handle(_event(ecodes.KEY_9), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert store.read_projects()[0].agent_codex_instance is None
    assert any(e.keys == "Ctrl+Shift+1…9 / 0" for section in HELP_SECTIONS for e in section.entries)




def test_codex_number_shortcut_repeat_and_modifier_release(tmp_path):
    """Repeats never assign twice and OS-visible modifier releases pass through."""
    controller, _, store = _controller(tmp_path, notes=["ship it"])
    controller._codex_instance_rows = lambda: [{"id": 1}, {"id": 2}]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_2, value=2), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert store.read_entries_sorted()[0].agent_codex_instance is None
    forwarded = []
    release = _event(ecodes.KEY_LEFTCTRL, value=0)
    controller.handle(release, shift_down=set(), forwarded_down={ecodes.KEY_LEFTCTRL}, forward=lambda event: forwarded.append(event))
    assert forwarded == [release]




@pytest.mark.parametrize("picker", [False, True])
@pytest.mark.parametrize("harness,model", [(None, None), ("oa", "stealth/ox-alpha"), ("ca", None), ("ca", "gpt-6-astra")])
def test_codex_assignment_selects_first_gpt_only_when_needed(tmp_path, picker, harness, model):
    """CX assignment activates a Codex model without changing other marked rows."""
    controller, overlay, store = _controller(tmp_path)
    store.add("target", agent_harness=harness, agent_model=model, agent_effort="high")
    controller._codex_instance_rows = lambda: [{"id": 1}, {"id": 2}]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    first_gpt = next(o.model_id for o in controller._enabled_catalog_options("ca") if o.model_id.startswith("gpt-"))
    if picker:
        controller.handle(_event(ecodes.KEY_RIGHTBRACE), shift_down=set())
        controller.handle(_event(ecodes.KEY_2), shift_down=set())
    else:
        controller.handle(_event(ecodes.KEY_2), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    entry = store.read_entries_sorted()[0]
    assert entry.agent_harness == "ca"
    assert entry.agent_model == (model if harness == "ca" and model else first_gpt)
    assert entry.agent_effort == "high"
    assert entry.agent_codex_instance == 2
    assert "CX2" in notes_overlay_markup(overlay.last_update())[0]




def test_codex_assignment_no_enabled_gpt_is_noop_and_clear_preserves_model(tmp_path):
    controller, _, store = _controller(tmp_path)
    store.add("target", agent_harness="oa", agent_model="stealth/ox-alpha")
    controller._codex_instance_rows = lambda: [{"id": 2}]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller._enabled_catalog_options = lambda cli: ()
    controller.handle(_event(ecodes.KEY_2), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    entry = store.read_entries_sorted()[0]
    assert entry.agent_codex_instance is None
    assert entry.agent_harness == "oa"
    store.update_agent_codex_instance_by_id(entry.id, 2)
    controller.handle(_event(ecodes.KEY_0), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    entry = store.read_entries_sorted()[0]
    assert entry.agent_codex_instance is None
    assert entry.agent_harness == "oa"




def test_codex_shortcut_does_not_spawn_processes(tmp_path, monkeypatch):
    """The evdev shortcut returns without invoking any external process."""
    controller, _, store = _controller(tmp_path, notes=["target"])
    controller._codex_instance_rows = lambda: [{"id": 2}]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    def forbidden(*args, **kwargs):
        raise AssertionError("CX assignment must not spawn on the input thread")
    monkeypatch.setattr(subprocess, "run", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    controller.handle(_event(ecodes.KEY_2), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert store.read_entries_sorted()[0].agent_codex_instance == 2
