"""Tests for test_notes_mode: notes scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_notes_open_at_top_when_focus_has_no_active_note(tmp_path):
    controller, _overlay, _store = _controller(
        tmp_path, notes=["Todo item"], in_progress=["Agent item"]
    )
    controller.set_focused_note_id_provider(lambda: None)

    controller.enter_view(from_top=False, paginated=False)

    assert controller.cursor == 0
    assert controller._entry_at_unified_index(controller.cursor).text == "Agent item"




def test_notes_row_keeps_age_when_no_timer_runs(tmp_path):
    """A task without an active timer still shows its last-edit age."""
    from src.overlay.notes_display import split_age_suffix

    controller, _, _ = _controller(tmp_path, notes=["untimed task"])
    notes_path = tmp_path / "notes.json"
    document = json.loads(notes_path.read_text())
    document["current_notes"][0]["edited_at"] = (
        datetime.now(timezone.utc) - timedelta(minutes=3)
    ).isoformat()
    notes_path.write_text(json.dumps(document))
    controller.open_for_trigger(ecodes.KEY_DOWN)

    row = next(
        line for line in controller._render_view().splitlines()
        if "untimed task" in line
    )
    assert split_age_suffix(row)[1] == "3m"




def test_notes_menu_displays_published_star_loss(tmp_path, monkeypatch):
    """Show an ACC removal in the Notes footer and hovered project calendar.

    Parameters: tmp_path - isolated ACC snapshot and Notes store; monkeypatch - date and state overrides.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    import json
    import re
    from datetime import date

    from src.notes.acc_activity import AccActivityCache
    from src.overlay import notes_display

    monkeypatch.setattr(notes_display, "date", MagicMock(wraps=date))
    notes_display.date.today.return_value = date(2026, 12, 3)
    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(tmp_path))
    controller, overlay, store = _controller(tmp_path, notes=["Check stars"])
    repo = str(tmp_path / "programming_prompts")
    project = store.add_project("Programming prompts", (10, 20, 30))
    store.set_project_path(project.id, repo)
    store.set_project_at(0, project.id)
    activity = {
        "stars": {"2026-12-01": 2},
        "minus_stars": {"2026-11-24": 1, "2026-12-01": 3, "2026-12-04": 99},
    }
    snapshot = {"daily": activity, "projects": {repo: activity}}
    (tmp_path / "daily_activity.json").write_text(json.dumps(snapshot))
    controller._project_commit_days_cache = AccActivityCache(
        tmp_path, thread_factory=lambda read: read(),
    )
    controller._project_commit_days_cache.prime()

    controller.open_for_trigger(ecodes.KEY_DOWN)
    footer = overlay.last_update()
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.mode == "project"
    project_menu = overlay.last_update()

    for view, payload in (("Notes footer", footer), ("Projects menu", project_menu)):
        rendered = notes_display.format_notes_overlay_text(payload, 200)
        plain, markup = notes_display.notes_overlay_markup(rendered)
        tuesday = next(line for line in plain.splitlines() if "Tue" in line)
        assert "★1" in tuesday and re.search(r"★3 +★2", tuesday), (view, tuesday)
        assert '<span foreground="#ff6b6b">★1</span>' in markup, view
        assert '<span foreground="#ff6b6b">★3</span>' in markup, view
        assert '<span foreground="#f6cf53">★2</span>' in markup, view
        assert "-★" not in plain and "★99" not in plain, view
        assert all(len(line) <= 200 for line in plain.splitlines()), view
    print(None)




@pytest.mark.parametrize("with_project", [False, True])
def test_notes_help_input_does_not_print_synchronously(tmp_path, monkeypatch, with_project):
    """Keep F1 input responsive when the output stream cannot accept writes.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture replacing the output stream; with_project - include a project completion footer.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} with_project={with_project}")
    import builtins
    import threading

    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(tmp_path / "tracker"))
    controller, _, store = _controller(tmp_path, notes=["task"])
    if with_project:
        project = store.add_project("project", (1, 2, 3))
        store.set_project_path(project.id, str(tmp_path / "checkout"))
        store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    original_print = builtins.print
    input_thread = threading.current_thread()

    reject_input_print = lambda *args, **kwargs: (  # noqa: E731
        (_ for _ in ()).throw(AssertionError("F1 input attempted synchronous output"))
        if threading.current_thread() is input_thread else original_print(*args, **kwargs)
    )

    with monkeypatch.context() as patch:
        patch.setattr(builtins, "print", reject_input_print)
        controller.handle(_event(HELP_KEYCODE), shift_down=set())
        assert controller.mode == "help"
        controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
        controller.handle(_event(HELP_SEARCH_KEYCODE), shift_down=set(), ctrl_down=True)
        controller.handle(_event(ecodes.KEY_A), shift_down=set())
        controller.handle(_event(HELP_KEYCODE), shift_down=set())
        assert controller.mode == "view"
    print(None)
