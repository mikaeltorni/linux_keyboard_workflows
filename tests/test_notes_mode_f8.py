"""Tests for test_notes_mode: f8 scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_f8_refines_text_without_selecting_or_changing_agent_models(tmp_path):
    """Qwen improves Goal text; model selection remains in the later send flow."""
    queued: list[object] = []
    backup = MagicMock(return_value=tmp_path / "backup.json")
    path = tmp_path / "notes.json"
    seed = NotesStore(path, collection="current_notes")
    seed.add(
        "vague auth",
        agent_harness="cca",
        agent_model="fable",
        agent_effort="medium",
    )
    seed.add(
        "tests maybe",
        agent_harness="ca",
        agent_model="gpt-6-astra",
        agent_effort="high",
    )
    selected = seed.read_entries_sorted()
    seed.add_agent_preset("cca", "fable", "high")
    seed.add_agent_preset("ca", "gpt-6-astra", "high")
    questions = GoalRefinementResult(
        "questions",
        questions=("Which auth flow?", "Which failures need tests?"),
    )
    ready = GoalRefinementResult(
        "ready",
        refined_notes=(
            GoalRefinedNote(selected[0].id, "Add regression tests for rejected OAuth state tokens."),
            GoalRefinedNote(selected[1].id, "Replace the password callback with the existing OAuth callback."),
        ),
    )
    service = _QueuedGoalRefinementService(questions, ready)
    controller, overlay, store = _controller(
        tmp_path,
        goal_refinement_service=service,
        goal_refinement_thread_runner=queued.append,
        notes_backup=backup,
    )
    # _controller reused the seeded path and therefore sees both existing notes.
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    preset_reader = MagicMock(wraps=store.read_agent_presets)
    store.read_agent_presets = preset_reader

    controller.handle(_event(ecodes.KEY_F8), shift_down=set())

    assert controller.mode == "goal_refinement"
    assert len(queued) == 1
    assert service.calls == []
    preset_reader.assert_not_called()
    assert "0%" in overlay.last_update()
    queued.pop(0)()
    preset_reader.assert_not_called()
    controller.drain_goal_refinement_progress()
    assert "1. Which auth flow?" in overlay.last_update()
    assert "2. Which failures need tests?" in overlay.last_update()
    assert store.read_newest_first() == ["tests maybe", "vague auth"]

    _type(controller, "oauth state tests")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert len(queued) == 1
    queued.pop(0)()
    controller.drain_goal_refinement_progress()

    rendered = overlay.last_update()
    assert "Agent model is chosen later when sending the note" in rendered
    assert "Selected agent" not in rendered
    assert "RATE LIMITED" not in rendered
    assert "forecast" not in rendered.lower()
    before_alt_model = rendered
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    assert overlay.last_update() == before_alt_model
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert len(queued) == 1
    assert backup.call_count == 0
    queued.pop(0)()
    controller.drain_goal_refinement_progress()

    backup.assert_called_once_with(path)
    assert controller.mode == "view"
    entries = store.read_entries_sorted()
    assert {entry.text for entry in entries} == {
        "Add regression tests for rejected OAuth state tokens.",
        "Replace the password callback with the existing OAuth callback.",
    }
    assert {
        (entry.agent_harness, entry.agent_model, entry.agent_effort)
        for entry in entries
    } == {
        ("cca", "fable", "medium"),
        ("ca", "gpt-6-astra", "high"),
    }




def test_f8_goal_refinement_never_routes_to_model_dependent_reset_schedule(tmp_path):
    """The Goal hotkey stays disjoint from plain-R reset scheduling."""
    queued: list[object] = []
    confirm = RecordingOverlay()
    controller, _overlay, _store = _controller(
        tmp_path,
        notes=["make auth better"],
        confirm_overlay=confirm,
        goal_refinement_thread_runner=queued.append,
    )
    controller.set_reset_schedule_provider(
        _FakeResetProvider(reset_at=datetime.now(timezone.utc) + timedelta(hours=1))
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_F8), shift_down=set())

    assert controller.mode == "goal_refinement"
    assert len(queued) == 1
    assert not any(call[0] == "show" for call in confirm.calls)
