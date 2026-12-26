"""Tests for test_notes_mode: in scenarios (moved from tests/test_notes_mode.py)."""
import sys
import json

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401
from tests.agent_monitor_harness import make_runner



def test_in_progress_rows_never_take_the_notifying_wash(tmp_path):
    # The notifier only polls the todo and blocked collections, so a due note
    # promoted into the in-progress block has no toast on screen to mirror.
    controller, overlay, store = _controller(tmp_path, in_progress=["running"])
    controller.in_progress_store.update_text_and_metadata_at(
        0,
        "running",
        deadline="2000-01-02T03:04:00+00:00",
        notify=True,
        priority=None,
    )

    controller.open_for_trigger(ecodes.KEY_DOWN)

    rows = overlay.last_update().splitlines()
    assert any("running" in row for row in rows)
    assert not any(NOTIFYING_BACKGROUND_HEX in row for row in rows)




def test_in_progress_row_places_agent_status_before_task_body(tmp_path):
    """The live status leads the task body when no AI title is available."""
    from datetime import datetime, timedelta, timezone

    from src.agent_monitor.status import AgentRunPhase, AgentRunStatus

    controller, overlay, _ = _controller(
        tmp_path,
        in_progress=["linked task"],
        notes=["todo task"],
    )
    stored = controller.in_progress_store.read_entries_sorted()[0]
    controller.in_progress_store.update_text_and_metadata_at(
        0,
        stored.text,
        deadline=None,
        notify=False,
        priority=None,
        schedule_duration="01:00:00",
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    entry = controller.in_progress_entries[0]

    now = datetime.now(timezone.utc)

    def provider(note_id: str):
        if note_id == entry.id:
            return AgentRunStatus(
                phase=AgentRunPhase.RUNNING,
                last_activity_at=now - timedelta(seconds=12),
                run_started_at=now - timedelta(minutes=12, seconds=34),
            )
        return None

    controller.set_agent_status_provider(provider)
    controller.overlay.update(controller._render_view())
    row = overlay.last_update()
    assert "12:34" in row
    assert "ago" not in row
    assert "RUNNING" not in row
    assert row.index("12:34") < row.index("linked task") < row.index("Sch:")
    assert "🪟" not in row




def test_in_progress_row_live_timer_omits_running_word(tmp_path):
    """A live run with a known start shows the yellow clock, not RUNNING."""
    import re
    from datetime import datetime, timedelta, timezone

    from src.agent_monitor.status import AgentRunPhase, AgentRunStatus

    controller, overlay, _ = _controller(
        tmp_path,
        in_progress=["rename project"],
        notes=["todo task"],
    )
    stored = controller.in_progress_store.read_entries_sorted()[0]
    controller.in_progress_store.update_text_and_metadata_at(
        0,
        stored.text,
        deadline=None,
        notify=False,
        priority=None,
        schedule_duration="01:00:00",
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    entry = controller.in_progress_entries[0]
    now = datetime.now(timezone.utc)
    started = now - timedelta(minutes=12, seconds=34)

    def provider(note_id: str):
        if note_id == entry.id:
            return AgentRunStatus(
                phase=AgentRunPhase.RUNNING,
                last_activity_at=now - timedelta(seconds=12),
                run_started_at=started,
            )
        return None

    controller.set_agent_status_provider(provider)
    controller.overlay.update(controller._render_view())
    row = overlay.last_update()
    assert re.search(r"\d+:\d{2}", row), row
    assert "RUNNING" not in row
    assert "DONE" not in row
    clock = re.search(r"\d+:\d{2}", row).group(0)
    assert "ago" not in row
    assert row.index(clock) < row.index("rename project")




def test_in_progress_age_resets_from_published_agent_work_without_editing_note(tmp_path):
    """The row age follows ACC work activity while stored text age stays intact."""
    from tests.agent_monitor_harness import statuses_from_published_snapshot
    from src.overlay.notes_display import split_age_suffix

    controller, _, _ = _controller(
        tmp_path, in_progress=["rename project"], notes=["untouched todo"]
    )
    notes_path = tmp_path / "notes.json"
    document = json.loads(notes_path.read_text())
    now = datetime.now(timezone.utc)
    old = (now - timedelta(hours=3, minutes=1)).isoformat()
    for collection in ("in_progress_notes", "current_notes"):
        document[collection][0]["created_at"] = old
        document[collection][0]["edited_at"] = None
    notes_path.write_text(json.dumps(document))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    note_id = controller.in_progress_entries[0].id

    def row_age(text, rendered):
        return next(
            split_age_suffix(line)[1]
            for line in rendered.splitlines()
            if text in line
        )

    assert row_age("rename project", controller._render_view()) == "3h"
    snapshot = {
        "by_note_id": {
            note_id: {
                "phase": "DONE",
                "last_activity_at": (now - timedelta(hours=2)).isoformat(),
                "last_worked_at": now.isoformat(),
            }
        }
    }
    statuses = statuses_from_published_snapshot(snapshot, now=now)
    controller.set_agent_status_provider(statuses.get)
    rendered = controller._render_view()
    assert row_age("rename project", rendered) in {"0s", "1s"}
    assert row_age("untouched todo", rendered) == "3h"
    assert json.loads(notes_path.read_text())["in_progress_notes"][0]["edited_at"] is None




def test_in_progress_row_prefers_live_agent_model_over_saved_model(tmp_path):
    """The notes list shows the model currently reported by the live pane."""
    controller, overlay, _ = _controller(tmp_path, in_progress=["linked task"])
    stored = controller.in_progress_store.read_entries_sorted()[0]
    controller.in_progress_store.update_text_and_metadata_at(
        0,
        stored.text,
        deadline=None,
        notify=False,
        priority=None,
        agent_harness="ca",
        agent_model="gpt-5.5",
        agent_effort="high",
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    entry = controller.in_progress_entries[0]
    controller.set_agent_model_provider(
        lambda note_id: "gpt-6-astra" if note_id == entry.id else None
    )

    controller.overlay.update(controller._render_view())
    row = overlay.last_update()

    assert "GPT-6-ASTRA" in row
    assert "GPT-5.5" not in row




def test_in_progress_row_shows_live_ai_title_without_window_icon(tmp_path):
    """The generated terminal task title appears before live agent status."""
    from datetime import datetime, timedelta, timezone

    from src.agent_monitor.status import AgentRunPhase, AgentRunStatus

    controller, overlay, store = _controller(
        tmp_path,
        in_progress=["linked task"],
        notes=["todo task"],
    )
    stored = controller.in_progress_store.read_entries_sorted()[0]
    project = store.add_project("work", (10, 20, 30))
    tag = store.add_tag("focus", (40, 50, 60))
    controller.in_progress_store.update_text_and_metadata_at(
        0,
        stored.text,
        deadline=None,
        notify=False,
        priority=None,
        schedule_duration="01:00:00",
        agent_harness="ca",
        agent_model="gpt-6-astra",
        agent_effort="xhigh",
    )
    controller.in_progress_store.set_project_at(0, project.id)
    controller.in_progress_store.set_tags_at(0, [tag.id])
    controller._projects = store.read_projects()
    controller._tags = store.read_tags()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    entry = controller.in_progress_entries[0]
    now = datetime.now(timezone.utc)
    controller.set_agent_status_provider(
        lambda note_id: AgentRunStatus(
            phase=AgentRunPhase.RUNNING,
            last_activity_at=now - timedelta(seconds=12),
            run_started_at=now - timedelta(minutes=12, seconds=34),
        )
        if note_id == entry.id
        else None
    )
    controller.set_agent_title_provider(
        lambda note_id: "Align task · phrase_automation · feature/align-task"
        if note_id == entry.id
        else None
    )
    controller.overlay.update(controller._render_view())
    row = next(line for line in overlay.last_update().splitlines() if "Align task" in line)
    model_badge = build_agent_config_badge("ca", "gpt-6-astra", "xhigh")
    assert "Align task" in row
    assert "phrase_automation" not in row
    assert "feature/align-task" not in row
    assert "🪟" not in row
    assert row.index(PROJECT_ROW_MARKER) < row.index("Align task")
    assert row.index(PROJECT_ROW_MARKER) < row.index(TAG_ROW_MARKER)
    assert row.index(TAG_ROW_MARKER) < row.index("12:34") < row.index("Align task")
    assert row.index("Align task") < row.index(model_badge)
    assert row.index("12:34") < row.index("Sch:")
    assert "ago" not in row
    assert "RUNNING" not in row




def test_in_progress_row_keeps_selector_arrow_leftmost(tmp_path):
    """Busy in-progress rows (agent prefix + schedule) must NOT push the ``▶``.

    The selection caret stays pinned to the leftmost column even when the row
    also carries the handoff RUNNING/ATTN prefix and a Sch: countdown,
    so the selector arrow never drifts right under prefixes.
    """
    from datetime import datetime, timedelta, timezone

    from src.agent_monitor.status import AgentRunPhase, AgentRunStatus

    from src.overlay.notes_display import format_notes_overlay_text, notes_overlay_markup

    controller, overlay, _ = _controller(
        tmp_path,
        in_progress=["linked task"],
        notes=["todo task"],
    )
    stored = controller.in_progress_store.read_entries_sorted()[0]
    controller.in_progress_store.update_text_and_metadata_at(
        0,
        stored.text,
        deadline=None,
        notify=False,
        priority=None,
        schedule_duration="01:00:00",
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    entry = controller.in_progress_entries[0]

    now = datetime.now(timezone.utc)

    def provider(note_id: str):
        if note_id == entry.id:
            return AgentRunStatus(
                phase=AgentRunPhase.RUNNING,
                last_activity_at=now - timedelta(seconds=12),
            )
        return None

    controller.set_agent_status_provider(provider)
    controller.overlay.update(controller._render_view())
    raw = overlay.last_update()
    # The selected browse row begins with the color/project markers, then the
    # caret, then the prefixes — never a prefix before the caret.
    selected = next(line for line in raw.splitlines() if line[:2] in ("▶ ", "▶⤷"))
    from src.overlay.notes_display import PROJECT_ROW_MARKER

    # Everything before the caret must be a display-layer marker (project/color),
    # not visible text like the agent prefix or Sch:.
    caret_pos = selected.index("▶")
    before_caret = selected[:caret_pos]
    assert "[" not in before_caret  # no RUNNING/ATTN bracket
    assert "Sch:" not in before_caret
    # Shipped/formatted version keeps the caret as the first visible glyph.
    shipped = format_notes_overlay_text(selected, 200)
    plain, _ = notes_overlay_markup(shipped)
    assert plain.startswith("▶ "), plain


def test_in_progress_console_sync_warning(tmp_path, monkeypatch):
    """Show missing consoles only in progress and clear after an offline session arrives.
    Parameters: tmp_path - isolated store, monkeypatch - tracker state override.
    Returns: None
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}", file=sys.stderr)
    from src.agent_monitor.runner import AgentMonitorRunner
    from src.agent_monitor.tracker_state import read_session_registry

    state = tmp_path / "tracker"
    monkeypatch.setenv("ACC_TRACKER_STATE_DIR", str(state))
    registry = state / "sessions/registry.json"
    registry.parent.mkdir(parents=True)
    controller, overlay, _ = _controller(tmp_path, in_progress=["remote task"], notes=["local todo"])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    monitor = make_runner(
        state_dir=state, list_tmux_sessions=lambda: [], list_tmux_window_titles=lambda: {},
        read_state=lambda: {"agents": {}}, read_registry=read_session_registry,
        read_handoff_notes=lambda: [],
    )
    controller.set_agent_session_provider(monitor.get_attachable_session_id)
    controller.set_live_tmux_provider(monitor.get_live_tmux_session)
    monitor.poll_once()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    first = overlay.last_update().splitlines()
    assert any("! SYNC" in line and "remote task" in line for line in first)
    assert any("local todo" in line and "! SYNC" not in line for line in first)
    registry.write_text(json.dumps({"sessions": {"console": {
        "id": "console", "kind": "codex", "tmux_name": "acc-codex-console",
        "launch_env": {"KBW_IN_PROGRESS_NOTE_ID": entry.id},
    }}}))
    monitor.poll_once()
    assert monitor.get_attachable_session_id(entry.id) == "console"
    assert "! SYNC" not in controller._render_view()
    print(None, file=sys.stderr)
