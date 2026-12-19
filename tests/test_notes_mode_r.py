"""Tests for test_notes_mode: r scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_r_arms_selected_note_for_the_minute_after_next_reset(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    store.add("ship it", agent_harness="ca", agent_model="gpt-6-astra", agent_effort="high")
    reset_at = datetime.now(timezone.utc) + timedelta(hours=2, minutes=17, seconds=42)
    controller.set_reset_schedule_provider(_FakeResetProvider(reset_at=reset_at))

    _open_and_press_r(controller)

    scheduled = controller.scheduled_store.read_entries_sorted()
    assert len(scheduled) == 1
    assert store.read_entries_sorted() == []
    due = scheduled[0].schedule_due_at()
    expected = reset_at.replace(second=0, microsecond=0) + timedelta(minutes=1)
    assert abs((due - expected).total_seconds()) < 5




def test_r_arms_from_the_note_cx_instead_of_cx1(tmp_path):
    """A note CX supplies the reset; top-level CX1 windows do not."""
    from src.notes.reset_schedule import ResetScheduleProvider

    controller, _overlay, store = _controller(tmp_path)
    project = store.add_project("web", (10, 20, 30))
    store.set_project_codex_instance(project.id, 2)
    store.add(
        "ship it",
        agent_harness="ca",
        agent_model="gpt-6-astra",
        project=project.id,
    )
    entry = store.read_entries_sorted()[0]
    store.update_agent_codex_instance_by_id(entry.id, 3)
    now = datetime.now(timezone.utc)
    status = tmp_path / "status.json"
    cx3_week = _arming_status(status, now)
    controller.set_reset_schedule_provider(ResetScheduleProvider(status_path=status))

    _open_and_press_r(controller)

    _assert_scheduled_at(controller, cx3_week)




def test_r_arms_from_the_project_cx_when_the_note_has_none(tmp_path):
    from src.notes.reset_schedule import ResetScheduleProvider

    controller, _overlay, store = _controller(tmp_path)
    project = store.add_project("web", (10, 20, 30))
    store.set_project_codex_instance(project.id, 3)
    store.add(
        "ship it",
        agent_harness="ca",
        agent_model="gpt-6-astra",
        project=project.id,
    )
    now = datetime.now(timezone.utc)
    status = tmp_path / "status.json"
    cx3_week = _arming_status(status, now)
    controller.set_reset_schedule_provider(ResetScheduleProvider(status_path=status))

    _open_and_press_r(controller)

    _assert_scheduled_at(controller, cx3_week)




def test_r_without_a_cx_uses_the_account_with_the_most_room(tmp_path):
    from src.notes.reset_schedule import ResetScheduleProvider

    controller, _overlay, store = _controller(tmp_path)
    store.add("ship it", agent_harness="ca", agent_model="gpt-6-astra")
    now = datetime.now(timezone.utc)
    cx1_reset = int(now.timestamp()) + 3600
    cx2_reset = int(now.timestamp()) + 6 * 3600
    status = tmp_path / "status.json"
    status.write_text(
        json.dumps(
            {
                "clis": {
                    "codex": {
                        "selected": 1,
                        "windows": [
                            {"label": "5h", "used_percent": 100, "resets_at": cx1_reset}
                        ],
                        "instances": [
                            {
                                "id": 1,
                                "windows": [
                                    {"label": "5h", "used_percent": 0, "resets_at": cx1_reset},
                                    {
                                        "label": "week",
                                        "used_percent": 90,
                                        "resets_at": cx1_reset + 86400,
                                    },
                                ],
                            },
                            {
                                "id": 2,
                                "windows": [
                                    {"label": "5h", "used_percent": 40, "resets_at": cx2_reset},
                                    {
                                        "label": "week",
                                        "used_percent": 10,
                                        "resets_at": cx2_reset + 86400,
                                    },
                                ],
                            },
                        ],
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    controller.set_reset_schedule_provider(ResetScheduleProvider(status_path=status))

    _open_and_press_r(controller)

    _assert_scheduled_at(controller, cx2_reset)




def test_r_arming_supports_resets_more_than_24_hours_away(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    store.add("weekly", agent_harness="cca", agent_model="opus 1m")
    reset_at = datetime.now(timezone.utc) + timedelta(days=5, hours=3)
    controller.set_reset_schedule_provider(_FakeResetProvider(reset_at=reset_at))

    _open_and_press_r(controller)

    scheduled = controller.scheduled_store.read_entries_sorted()
    assert len(scheduled) == 1
    # A multi-day duration is stored and parses back (no 24h cap on the timer).
    assert scheduled[0].schedule_duration_value() > timedelta(hours=24)
    expected = reset_at.replace(second=0, microsecond=0) + timedelta(minutes=1)
    assert abs((scheduled[0].schedule_due_at() - expected).total_seconds()) < 5




def test_r_without_model_shows_red_warning_and_does_not_arm(tmp_path):
    confirm = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path, notes=["no model here"], confirm_overlay=confirm
    )
    controller.set_reset_schedule_provider(
        _FakeResetProvider(reset_at=datetime.now(timezone.utc) + timedelta(hours=1))
    )

    _open_and_press_r(controller)

    assert "select a model" in confirm.last_update()
    assert confirm.calls[-2][0] == "show"  # centered danger popup was shown
    assert controller.scheduled_store.read_entries_sorted() == []
    # The next key press dismisses the transient warning.
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert ("hide",) in confirm.calls




def test_r_without_reset_data_warns_about_missing_reset_time(tmp_path):
    confirm = RecordingOverlay()
    controller, overlay, store = _controller(tmp_path, confirm_overlay=confirm)
    store.add("codex task", agent_harness="ca", agent_model="gpt-6-astra")
    controller.set_reset_schedule_provider(_FakeResetProvider(reset_at=None))

    _open_and_press_r(controller)

    assert "no rate-limit reset time available for codex" in confirm.last_update()
    assert controller.scheduled_store.read_entries_sorted() == []




def test_r_again_disarms_an_armed_note(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    store.add("toggle me", agent_harness="ca", agent_model="gpt-6-astra")
    controller.set_reset_schedule_provider(
        _FakeResetProvider(reset_at=datetime.now(timezone.utc) + timedelta(hours=1))
    )

    _open_and_press_r(controller)
    assert len(controller.scheduled_store.read_entries_sorted()) == 1

    controller.handle(_event(ecodes.KEY_R), shift_down=set())
    assert controller.scheduled_store.read_entries_sorted() == []
    remaining = store.read_entries_sorted()
    assert len(remaining) == 1
    assert remaining[0].schedule_duration_value() is None




def test_r_reset_schedule_is_documented_in_the_help_catalog(tmp_path):
    """R only acts with a provider wired, and F1 documents what it does.

    The toolbar hint no longer advertises R (the compact line points at F1
    instead), so the discoverability contract lives in the help catalog.
    """
    controller, overlay, store = _controller(tmp_path, notes=["a"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert "r-reset-sched" not in overlay.last_update()

    controller.set_reset_schedule_provider(_FakeResetProvider())
    controller.enter_view(from_top=True, paginated=False)
    assert "r-reset-sched" not in overlay.last_update()
    _assert_help_documents("schedule for this CX, else the fullest CX (CX1 if reset)")




def test_r_is_inert_when_no_provider_is_wired(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    store.add("x", agent_harness="ca", agent_model="gpt-6-astra")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_R), shift_down=set())

    assert controller.scheduled_store.read_entries_sorted() == []
    assert store.read_entries_sorted()[0].schedule_duration_value() is None




def test_r_randomizes_color_on_color_field(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _type(controller, "hab")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # move to label field
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # move to R field
    random.seed(1234)
    controller.handle(_event(ecodes.KEY_R), shift_down=set())
    random.seed(1234)
    expected = tuple(random.randint(0, 255) for _ in range(3))
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_projects()[0].color == expected




def test_r_on_name_field_does_not_randomize(tmp_path):
    # On the name field r must remain a literal character, never a reroll.
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _type(controller, "hab")
    assert controller._project_field == 0  # still on name field
    before = list(controller._project_color)
    controller.handle(_event(ecodes.KEY_R), shift_down=set())
    assert controller._project_color == before




def test_r_randomizes_tag_color_on_color_field(tmp_path):
    # Tags reuse the project color component verbatim, so r rerolls all three
    # channels the same way (seed determinism mirrors the project test).
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _type(controller, "hab")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # move to R field
    random.seed(1234)
    controller.handle(_event(ecodes.KEY_R), shift_down=set())
    random.seed(1234)
    expected = tuple(random.randint(0, 255) for _ in range(3))
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_tags()[0].color == expected
