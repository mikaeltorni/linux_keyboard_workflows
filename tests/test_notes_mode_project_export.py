"""Tests for test_notes_mode: project_export scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_project_export_and_prompt_enqueue_on_shared_llm_panel(tmp_path):
    """Queue the second LLM job on the taskbar while the first runs.

    Parameters: tmp_path - isolated notes and output directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from src.notes.job_panel import JobCoordinator, JobPanel
    from src.notes.job_queue import (
        KIND_EXPORT_COMPRESS,
        KIND_PROJECT_PROMPT,
        STATUS_DONE,
        STATUS_QUEUED,
        STATUS_RUNNING,
        JobQueue,
        format_job_panel,
    )
    from src.notes.project_export import (
        ProjectExportCompressProgress,
        ProjectExportCompressResult,
    )

    release = []
    order: list[str] = []
    threads: list = []

    def thread_runner(target):
        import threading

        t = threading.Thread(target=target, daemon=True)
        threads.append(t)
        t.start()

    queue = JobQueue()
    overlay_panel = type("O", (), {"calls": []})()
    overlay_panel.update = overlay_panel.calls.append
    overlay_panel.hide = lambda: None
    coordinator = JobCoordinator(
        queue=queue,
        panel=JobPanel(overlay_panel, queue, dismiss_seconds=60.0),
        thread_runner=thread_runner,
    )
    clipboard = MagicMock()
    clipboard.write_text.return_value = True
    compress = MagicMock()

    def _compress(project_arg, stores_arg, *, progress_callback=None):
        order.append("compress-start")
        if progress_callback is not None:
            progress_callback(ProjectExportCompressProgress(20, "Compressing…"))
        # Block until second job is enqueued so we observe queued state.
        import time

        for _ in range(50):
            if len(queue.snapshot()) >= 2:
                break
            time.sleep(0.02)
        if progress_callback is not None:
            progress_callback(ProjectExportCompressProgress(100, "Copied."))
        order.append("compress-end")
        return ProjectExportCompressResult(
            "ok",
            "# Features\n",
            note_count=1,
            status_counts=[("Done", 1)],
        )

    compress.compress.side_effect = _compress
    prompt_service = MagicMock()
    prompt_service.available = True

    def _generate(project, stores, *, progress_callback=None):
        order.append("prompt-start")
        if progress_callback is not None:
            progress_callback(
                type("P", (), {"percent": 50, "message": "Analyzing…"})()
            )
        order.append("prompt-end")
        return MagicMock(
            status="created",
            path=tmp_path / "p.md",
            characters=10,
            detail="",
        )

    prompt_service.generate.side_effect = _generate

    controller, overlay, store = _controller(
        tmp_path,
        notes=["task"],
        clipboard_manager=clipboard,
        project_export_compress_service=compress,
        project_prompt_service=prompt_service,
        job_coordinator=coordinator,
    )
    project = store.add_project("Web", (10, 20, 30))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Stay on main list: I starts compress without stealing notes overlay.
    controller.handle(_event(ecodes.KEY_I), shift_down=set())
    assert controller.mode == "view"
    # Immediately start a system prompt for another project while compress runs.
    other = store.add_project("Other", (1, 2, 3))
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    # Move cursor to Other if needed — prompt starts for highlighted project.
    controller._project_cursor = next(
        i for i, p in enumerate(controller._projects) if p.id == other.id
    )
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.mode == "project"  # panel path does not force modal

    import time

    for _ in range(100):
        if any(j.status == STATUS_QUEUED for j in queue.snapshot()):
            break
        time.sleep(0.02)
    snap = queue.snapshot()
    kinds = [j.kind for j in snap]
    assert KIND_EXPORT_COMPRESS in kinds
    assert KIND_PROJECT_PROMPT in kinds
    assert any(j.status == STATUS_RUNNING for j in snap)
    assert any(j.status == STATUS_QUEUED for j in snap)
    body = format_job_panel(snap)
    assert "Features:" in body and "System prompt:" in body
    # Hotkey path only enqueues — no sync model work on this thread.
    assert compress.compress.call_count <= 1

    for t in threads:
        t.join(timeout=3.0)
    final = queue.snapshot()
    assert all(j.status == STATUS_DONE for j in final)
    assert "compress-start" in order and "prompt-start" in order
    # Compress completes before prompt starts (serial pump).
    assert order.index("compress-end") < order.index("prompt-start")
    print(None)
