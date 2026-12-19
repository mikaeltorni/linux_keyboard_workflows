"""Tests for test_notes_mode: due scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_due_schedule_promotes_and_launches_configured_agent(tmp_path):
    """Verify Notes launch behavior with explicit startup instructions.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, store = _controller(tmp_path)
    store.add(
        "run this",
        schedule_duration="00:00:01",
        agent_harness="ca",
        agent_model="gpt-6-astra",
        agent_effort="high",
    )
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append((argv, cwd, extra_env))
    entry = store.read_entries_sorted()[0]

    assert controller.run_due_schedules(entry.schedule_due_at()) == 1
    assert store.read_entries_sorted() == []
    promoted = controller.in_progress_store.read_entries_sorted()[0]
    assert promoted.schedule_duration is None
    assert promoted.schedule_started_at is None
    assert launched[0][0] == ["ca", "-gpt-6-astra", "-h", "run this" + STARTUP_SUFFIX]
    assert launched[0][2][PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV] == entry.id
    print(None)




def test_due_schedule_without_model_stays_visible_with_warning(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    store.add("needs model", schedule_duration="00:00:01", agent_harness="ca")
    entry = store.read_entries_sorted()[0]

    assert controller.run_due_schedules(entry.schedule_due_at()) == 0
    cleared = store.read_entries_sorted()[0]
    assert cleared.schedule_duration is None
    assert cleared.schedule_started_at is None
    controller.enter_view(from_top=True, paginated=False)
    overlay_text = overlay.last_update()
    assert "Sch:" not in overlay_text
    assert "00:00:00" not in overlay_text




def test_due_notifications_bypass_filters_only_for_todo_and_blocked(tmp_path):
    """Overdue Todo/Blocked cards remain visible through an empty filter."""
    controller, _, store = _controller(
        tmp_path,
        notes=["todo due"],
        in_progress=["in progress due"],
        scheduled=["scheduled due"],
        blocked=["blocked due"],
    )
    for active_store in (
        store,
        controller.in_progress_store,
        controller.scheduled_store,
        controller.blocked_store,
    ):
        assert active_store is not None
        active_store.update_deadline_at(0, "2020-01-01T00:00:00+00:00")
    empty_project = store.add_project("empty", (1, 2, 3))
    assert empty_project is not None
    controller._projects = store.read_projects()
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller._project_filter = {empty_project.id}
    controller._reload_active_lists()

    assert [entry.text for entry in controller.entries] == ["todo due"]
    assert [entry.text for entry in controller.blocked_entries] == ["blocked due"]
    assert controller.in_progress_entries == []
    assert controller.scheduled_entries == []




def test_due_scheduled_note_promotes_to_in_progress_and_launches(tmp_path):
    """An expired Scheduled-tab note lands in In Progress and starts its agent.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, store = _controller(tmp_path)
    controller.scheduled_store.add(
        "run this",
        schedule_duration="00:00:01",
        agent_harness="ca",
        agent_model="gpt-6-astra",
        agent_effort="high",
    )
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append((argv, cwd, extra_env))
    entry = controller.scheduled_store.read_entries_sorted()[0]

    assert controller.run_due_schedules(entry.schedule_due_at()) == 1
    assert controller.scheduled_store.read_entries_sorted() == []
    assert store.read_entries_sorted() == []
    promoted = controller.in_progress_store.read_entries_sorted()[0]
    assert promoted.text == "run this"
    assert promoted.schedule_duration is None
    assert promoted.schedule_started_at is None
    assert launched[0][0] == ["ca", "-gpt-6-astra", "-h", "run this" + STARTUP_SUFFIX]
    assert launched[0][2][PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV] == entry.id
    print(None)




def test_due_done_schedule_types_continue_into_that_notes_own_window(tmp_path):
    controller, _overlay = _done_note_ready_for_continue(tmp_path)
    controller.handle(_event(ecodes.KEY_R), shift_down={ecodes.KEY_LEFTSHIFT})
    entry = controller.done_store.read_entries_sorted()[0]
    continued = []
    controller._continue_agent = lambda note_id, **kw: (
        continued.append((note_id, kw.get("harness"))) or "acc-cca-0001"
    )
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(argv)

    fired = controller.run_due_schedules(entry.schedule_due_at() + timedelta(seconds=1))

    assert fired == 1
    assert continued == [(entry.id, "cca")]
    assert launched == []  # resumed in place, never a fresh agent
    # Schedule is consumed, so a later tick does not re-fire it.
    assert controller.done_store.read_entries_sorted()[0].schedule_due_at() is None
