"""Tests for test_notes_mode: scheduled scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_scheduled_priority_row_keeps_its_priority_color(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    store.add("important", schedule_duration="01:00:00", priority="high")

    controller.enter_view(from_top=True, paginated=False)
    _plain, markup = notes_overlay_markup(overlay.last_update())
    assert PRIORITY_TEXT_COLORS["high"] in markup




def test_scheduled_note_cannot_join_multi_selection(tmp_path):
    """Schedule rows remain single-note time controls, never batch targets."""
    controller, overlay, _ = _controller(
        tmp_path, notes=["todo"], scheduled=["scheduled"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=_SHIFT)

    assert controller._marked_ids == set()
    assert "☑" not in overlay.last_update()




def test_scheduled_task_timer_hides_notes_row_age(tmp_path):
    """A ticking schedule countdown replaces the row's stale edit age."""
    from src.overlay.notes_display import split_age_suffix

    controller, _, _ = _controller(tmp_path)
    controller.scheduled_store.add("scheduled task", schedule_duration="01:00:00")
    notes_path = tmp_path / "notes.json"
    document = json.loads(notes_path.read_text())
    document["scheduled_notes"][0]["edited_at"] = (
        datetime.now(timezone.utc) - timedelta(seconds=59)
    ).isoformat()
    notes_path.write_text(json.dumps(document))

    controller.enter_view(from_top=True, paginated=False)

    row = next(
        line for line in controller._render_view().splitlines()
        if "scheduled task" in line
    )
    assert "Sch:" in row
    assert split_age_suffix(row)[1] == ""




def test_scheduled_section_renders_between_in_progress_and_todo(tmp_path):
    """The active browse view shows In Progress, Scheduled, Todo, Blocked in order."""
    controller, overlay, _ = _controller(
        tmp_path, notes=["todo task"], in_progress=["busy task"], blocked=["stuck task"]
    )
    controller.scheduled_store.add("timed task", schedule_duration="01:00:00")

    controller.enter_view(from_top=True, paginated=False)
    text = overlay.last_update()
    ip = text.index("⚡ In Progress")
    scheduled = text.index("⏳ Scheduled")
    todo = text.index("📋 Todo")
    blocked = text.index("⛔ Blocked")
    assert ip < scheduled < todo < blocked
    assert "timed task" in text[scheduled:todo]




@pytest.mark.parametrize("model,expected_flag,effort", [
    ("gpt-6.2-sol", "-gpt-6.2-sol", "ultra"),
    ("gpt-6.2-astra", "-gpt-6.2-astra", "xhigh"),
    ("GPT-6.1-Sol", "-gpt-6.1-sol", "xhigh"),
])
def test_scheduled_codex_model_variants_launch_with_effort(tmp_path, model, expected_flag, effort):
    """Launch scheduled Notes with current and legacy Codex model settings.

    Parameters: tmp_path - isolated notes; model - saved model label;
        expected_flag - canonical launcher flag; effort - requested reasoning tier.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} model={model} expected_flag={expected_flag} effort={effort}")
    controller, _, store = _controller(tmp_path)
    store.add("run this", schedule_duration="00:00:01", agent_harness="ca", agent_model=model, agent_effort=effort)
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(argv)
    entry = store.read_entries_sorted()[0]
    assert controller.run_due_schedules(entry.schedule_due_at()) == 1
    assert launched == [["ca", expected_flag, "-ultra" if effort == "ultra" else "-xh", "run this" + STARTUP_SUFFIX]], model
    print(None)




def test_scheduled_legacy_nvidia_gpt_assignment_preserves_ultra(tmp_path):
    """Route legacy NVIDIA GPT assignments to Codex with their model effort.

    Parameters: tmp_path - isolated notes storage.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, store = _controller(tmp_path)
    store.add("run this", schedule_duration="00:00:01", agent_harness="na", agent_model="gpt-6.2-sol", agent_effort="ultra")
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(argv)
    entry = store.read_entries_sorted()[0]
    assert controller.run_due_schedules(entry.schedule_due_at()) == 1
    assert launched == [["ca", "-gpt-6.2-sol", "-ultra", "run this" + STARTUP_SUFFIX]]
    print(None)
