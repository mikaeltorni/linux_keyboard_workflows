"""Tests for test_notes_mode: completion scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_completion_review_close_refreshes_notes_after_confirmed_done(tmp_path):
    review = _CompletionReviewOpener()
    controller, overlay, _store = _controller(
        tmp_path, notes=["todo"], in_progress=["working"], review_controller=review
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert review.on_close is not None
    moved = controller.in_progress_store.move_at_to(0, "done_notes")
    assert moved is not None

    review.on_close()

    assert controller.in_progress_store.read_newest_first() == []
    assert controller.notes == ["todo"]
    assert ("set_color", NOTES_OVERLAY_COLOR) in overlay.calls
    assert ("show", "", True) in overlay.calls
    assert overlay.calls[-1][0] == "update"




def test_completion_footer_shows_project_label(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_labeled_project(controller, "hab", "acc")
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())  # tag the note
    plain, _ = notes_overlay_markup(
        format_notes_overlay_text(overlay.last_update(), 200)
    )
    footer_line = [ln for ln in plain.split("\n") if "hab" in ln and "%" in ln][0]
    assert "acc ■" in footer_line




def test_completion_footer_shows_unpushed_count_for_tagged_repo(tmp_path):
    """Verify the project completion footer.

    Parameters: tmp_path - temporary test directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    bare = tmp_path / "remote.git"
    local = tmp_path / "proj"
    subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True)
    subprocess.run(
        ["git", "clone", str(bare), str(local)], check=True, capture_output=True
    )
    for key, value in (
        ("user.email", "test@example.com"),
        ("user.name", "Test"),
    ):
        subprocess.run(
            ["git", "config", key, value],
            cwd=local,
            check=True,
            capture_output=True,
        )
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "base"],
        cwd=local,
        check=True,
        capture_output=True,
    )
    branch = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"],
        cwd=local,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    subprocess.run(
        ["git", "push", "-u", "origin", branch],
        cwd=local,
        check=True,
        capture_output=True,
    )
    for index in range(2):
        subprocess.run(
            ["git", "commit", "--allow-empty", "-m", f"local-{index}"],
            cwd=local,
            check=True,
            capture_output=True,
        )

    controller, overlay, store = _controller(tmp_path, notes=["task a"])
    alpha = store.add_project("alpha", (10, 20, 30))
    store.set_project_path(alpha.id, str(local))
    # Pathless sibling must not invent brackets.
    store.add_project("plain", (40, 50, 60))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # First browse paint primes Git asynchronously. Wait boundedly for the
    # worker instead of calling get() while its in-flight placeholder is still
    # None, then repaint so the assertion cannot race the optimized path.
    deadline = time.monotonic() + 2.0
    while (
        (controller._project_unpushed_cache.peek(local) is None
         or controller._footer_primary_unpushed_cache().peek(local) is None)
        and time.monotonic() < deadline
    ):
        time.sleep(0.01)
    assert controller._project_unpushed_cache.peek(local) == 2
    controller.overlay.update(controller._render_view())
    text = overlay.last_update()
    assert "alpha" in text
    # The (2) counter rides inside the red-foreground marker run after alpha
    # (the raw pre-markup payload carries RED_FG_MARKER/END). Empty 0/0
    # gauges are omitted so hollow bars no longer pad the packed strip.
    assert "0% 0/0" not in text
    assert "(2)" in text
    assert RED_FG_MARKER in text
    assert RED_FG_END in text
    # The footer also gains the centered top header: a red unpushed
    # counter (summed across visible projects). alpha has 2 unpushed and plain
    # has none, so the total is 2. TOTAL progress is omitted while no project
    # has tagged notes (no hollow 0% 0/0 aggregate bar).
    assert "unpushed 2 | 0" in text
    assert "TOTAL " not in text
    # plain project has no path → no trailing (N) and no hollow gauge.
    assert "plain" in text
    assert "2 - plain" in text
    plain_idx = text.index("2 - plain")
    plain_tail = text[plain_idx : plain_idx + 80]
    assert "0% 0/0" not in plain_tail
    assert "(2)" not in plain_tail
    print(None)




def test_completion_footer_empty_when_no_projects(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # With no projects there is no completion footer at all (no gauge blocks).
    assert "█" not in overlay.last_update()




def test_completion_footer_omits_off_main_count_for_saved_branches(tmp_path):
    """Verify the project completion footer.

    Parameters: tmp_path - temporary test directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    first = store.add_project("first", (10, 20, 30))
    duplicate = store.add_project("duplicate", (40, 50, 60))
    assert first is not None and duplicate is not None
    store.set_project_path(first.id, str(repo))
    store.set_project_path(duplicate.id, str(repo))
    controller._project_unpushed_cache.put(repo, 2)
    controller._footer_primary_unpushed_cache().put(repo, 2)
    controller._project_off_main_cache.put(repo, 3)

    controller.open_for_trigger(ecodes.KEY_DOWN)
    text = overlay.last_update()

    assert "unpushed 2 | 0" in text
    assert "off main" not in text.lower()
    assert "OFF MAIN/MASTER: 6" not in text
    print(None)




def test_completion_footer_not_shown_in_done_view(tmp_path):
    controller, overlay, store = _controller(
        tmp_path, notes=["task a"], done=["done task"]
    )
    alpha = store.add_project("alpha", (10, 20, 30))
    store.set_project_at(0, alpha.id)
    controller.done_store.add("done task", project=alpha.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Home surfaces the done view when a done store is configured; the
    # per-project completion strip is only on the main list, so the footer bar
    # must not be present there.
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())
    text = overlay.last_update()
    assert "✔ done" in text
    assert "█" not in text




def test_completion_footer_stable_across_block_and_unblock(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task a"])
    alpha = store.add_project("alpha", (10, 20, 30))
    store.set_project_at(0, alpha.id)
    controller.done_store.add("task done", project=alpha.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    gauge_before = _completion_gauge_in_overlay(overlay)
    assert gauge_before == "50% 1/2"

    controller.handle(_event(ecodes.KEY_B), shift_down=set())
    assert _completion_gauge_in_overlay(overlay) == gauge_before

    while controller._cursor_section() != "blocked":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_B), shift_down=set())
    assert _completion_gauge_in_overlay(overlay) == gauge_before




def test_completion_footer_stable_across_shift_left_unblock(tmp_path):
    controller, overlay, store = _controller(tmp_path, blocked=["blocked task"])
    alpha = store.add_project("alpha", (10, 20, 30))
    controller.blocked_store.set_project_at(0, alpha.id)
    controller.done_store.add("task done", project=alpha.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    gauge_before = _completion_gauge_in_overlay(overlay)
    assert gauge_before == "50% 1/2"

    while controller._cursor_section() != "blocked":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=_SHIFT)
    assert _completion_gauge_in_overlay(overlay) == gauge_before




def test_completion_footer_stable_when_in_progress_blocked_via_b(tmp_path):
    controller, overlay, store = _controller(tmp_path, in_progress=["active task"])
    alpha = store.add_project("alpha", (10, 20, 30))
    controller.in_progress_store.set_project_at(0, alpha.id)
    controller.done_store.add("task done", project=alpha.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    gauge_before = _completion_gauge_in_overlay(overlay)
    assert gauge_before == "50% 1/2"

    controller.handle(_event(ecodes.KEY_B), shift_down=set())
    assert _completion_gauge_in_overlay(overlay) == gauge_before




def test_completion_footer_stable_when_blocked_promoted_to_in_progress(tmp_path):
    controller, overlay, store = _controller(tmp_path, blocked=["blocked task"])
    alpha = store.add_project("alpha", (10, 20, 30))
    controller.blocked_store.set_project_at(0, alpha.id)
    controller.done_store.add("task done", project=alpha.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    gauge_before = _completion_gauge_in_overlay(overlay)
    assert gauge_before == "50% 1/2"

    while controller._cursor_section() != "blocked":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert _completion_gauge_in_overlay(overlay) == gauge_before
