"""Tests for test_code_review_controller: misc1 scenarios (moved from tests/test_code_review_controller.py)."""
from __future__ import annotations

from tests.test_code_review_controller_support import *  # noqa: F401,F403
from tests.test_code_review_controller_support import _Overlay, _Repository, _State, _archive_controller, _controller, _editor_checkout, _paged_workspace, _workspace, _wrapped_workspace  # noqa: F401



@pytest.mark.parametrize(
    "patch_body,deletions",
    [
        pytest.param(
            "--- a/reports/ignore.md\n+++ /dev/null\n@@ -1,100 +0,0 @@\n"
            + "-old report line\n" * 100,
            100,
            id="long-markdown",
        ),
        pytest.param("", 0, id="empty"),
        pytest.param(
            "Binary files a/reports/ignore.md and /dev/null differ\n", 0, id="binary"
        ),
    ],
)
def test_deleted_report_shows_notice_and_only_one_review_page(tmp_path, patch_body, deletions):
    """A long deleted report must not require visiting its old-content pages."""
    controller, overlay, _, repository, *_ = _controller(tmp_path)
    patch = (
        "diff --git a/reports/ignore.md b/reports/ignore.md\n"
        "deleted file mode 100644\n"
        + patch_body
    )
    repository.workspace = replace(repository.workspace, files=parse_unified_diff(patch))

    controller.open()

    text = overlay.last_text()
    assert "reports/ignore.md" in text
    assert "FILE DELETED — THIS FILE DOES NOT EXIST ANYMORE." in text
    assert "old report line" not in text
    assert "page 1/1" in text
    assert f"+0 -{deletions} · DELETED" in text
    plain, markup = notes_overlay_markup(text)
    assert "FILE DELETED — THIS FILE DOES NOT EXIST ANYMORE." in plain
    assert 'foreground="#ff6b78"' in markup

    controller.handle_key(ecodes.KEY_RIGHT)

    assert "reports/ignore.md" in controller.reviewed_files
    assert controller.confirm_accept




def test_browsing_swaps_text_in_place_without_reopening_the_window(tmp_path):
    """Re-running show() per keystroke blanked the window and read as flashing."""
    controller, overlay, *_ = _controller(tmp_path)
    controller.open()
    shows_after_open = sum(1 for call in overlay.calls if call[0] == "show")

    controller.handle_key(ecodes.KEY_DOWN)
    controller.handle_key(ecodes.KEY_DOWN)
    controller.handle_key(ecodes.KEY_RIGHT)

    assert sum(1 for call in overlay.calls if call[0] == "show") == shows_after_open
    assert overlay.calls[-1][0] == "update"




def test_reopening_after_another_mode_hid_the_shared_overlay_shows_again(tmp_path):
    """The overlay window is shared with notes/command mode, which hide it.

    Without re-showing on open, the "already presented" flag stays stale and the
    fresh review's update() lands in a hidden window, showing nothing.
    """
    controller, overlay, *_ = _controller(tmp_path)
    controller.open()
    controller.handle_key(ecodes.KEY_ESC)
    # Another hotkey mode borrows and then tears down the shared overlay.
    overlay.show("", centered=True)
    overlay.hide()
    overlay.calls.clear()

    controller.open()

    assert ("show", "", True) in overlay.calls
    assert overlay.calls[-1][0] == "update"
    assert "src/a.py" in overlay.last_text()




def test_ctrl_shift_e_saves_position_and_opens_cursor_at_selected_line(tmp_path):
    controller, overlay, state, _repo, cursor_calls, _completed = _controller(tmp_path)
    controller.open()
    controller.handle_key(ecodes.KEY_DOWN)
    controller.handle_key(ecodes.KEY_DOWN)
    controller.handle_key(ecodes.KEY_E, ctrl_down=True, shift_down=True)

    assert overlay.calls[-2:] == [("hide",), ("color", None)]
    assert state.saved[-1].file_path == "src/a.py"
    assert state.saved[-1].visited_pages == (("src/a.py", (0,)),)
    assert cursor_calls == [(tmp_path / "src/a.py", 2)]
    assert controller.active is False




def test_alt_and_ctrl_arrows_switch_sessions_and_worktrees(tmp_path):
    controller, overlay, *_ = _controller(tmp_path)
    controller.open()

    controller.handle_key(ecodes.KEY_DOWN, alt_down=True)
    assert controller.session_index == 1
    controller.handle_key(ecodes.KEY_UP, ctrl_down=True, alt_down=True)
    assert controller.worktree_index == 1
    assert "feature/other" in overlay.last_text()




def test_ctrl_arrows_fast_scroll_ten_lines(tmp_path):
    controller, _overlay, *_ = _controller(tmp_path)
    controller.open()

    controller.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
    last_line = len(controller._file().lines) - 1
    assert controller.line_index == min(10, max(last_line, 0))
    controller.handle_key(ecodes.KEY_UP, ctrl_down=True)
    assert controller.line_index == 0




def test_alt_left_right_switch_files_without_marking_them_reviewed(tmp_path):
    controller, overlay, _state, repository, *_ = _controller(tmp_path)
    repository.workspace = _paged_workspace(tmp_path)
    controller.open()

    controller.handle_key(ecodes.KEY_RIGHT, alt_down=True)

    assert controller.file_index == 1
    assert controller.line_index == 0
    assert controller.reviewed_files == set()
    assert "file 2/2" in overlay.last_text()

    controller.handle_key(ecodes.KEY_LEFT, alt_down=True)

    assert controller.file_index == 0
    assert "file 1/2" in overlay.last_text()




def test_shift_page_keys_keep_hunk_navigation_while_plain_keys_page(tmp_path):
    controller, _overlay, _state, repository, *_ = _controller(tmp_path)
    workspace = _paged_workspace(tmp_path)
    lines = list(workspace.files[0].lines)
    lines[10] = DiffLine("hunk", "@@ -10 +10 @@", None, None)
    lines[30] = DiffLine("hunk", "@@ -30 +30 @@", None, None)
    first = workspace.files[0]
    repository.workspace = ReviewWorkspace(
        root=workspace.root,
        branch=workspace.branch,
        files=(
            DiffFile(first.path, first.old_path, first.status, tuple(lines)),
            workspace.files[1],
        ),
        worktrees=workspace.worktrees,
        snapshot=workspace.snapshot,
    )
    controller.open()

    controller.handle_key(ecodes.KEY_PAGEDOWN, shift_down=True)
    assert controller.line_index == 10

    controller.handle_key(ecodes.KEY_PAGEDOWN)
    assert controller.line_index == 24




def test_probe_review_target_caches_primary_height_without_vertical(tmp_path, monkeypatch):
    """The probe caches the target geometry height as the diff row budget.

    Parameters: tmp_path - isolated fixture directory; monkeypatch - pytest
        fixture replacing the module-level probe with a fixed primary target.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    monkeypatch.delenv(REVIEW_MONITOR_ENV, raising=False)
    target = ReviewTarget((0, 0, 3840, 2160), None, "primary", "primary")
    monkeypatch.setattr(controller_module, "probe_review_target", lambda **kwargs: target)
    controller, *_ = _controller(tmp_path)
    controller._probe_review_target()
    with controller._lock:
        assert controller._review_target is target
    assert controller._screen_height_px == 2160
    print(controller._screen_height_px)




def test_probe_review_target_uses_vertical_monitor_height(tmp_path, monkeypatch):
    """A vertical target drives the row budget from the vertical height.

    Parameters: tmp_path - isolated fixture directory; monkeypatch - pytest
        fixture replacing the module-level probe with a fixed vertical target.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    target = ReviewTarget((3840, 120, 1080, 1920), (4380, 1080), "vertical", "vertical")
    monkeypatch.setattr(controller_module, "probe_review_target", lambda **kwargs: target)
    controller, *_ = _controller(tmp_path)
    controller._probe_review_target()
    assert controller._screen_height_px == 1920
    assert controller._visible_diff_rows() == visible_diff_rows_for_height(1920)
    print(controller._visible_diff_rows())




def test_right_reviews_files_then_confirms_commits_and_completes_note(tmp_path):
    controller, overlay, _state, repository, _cursor, completed = _controller(tmp_path)
    controller.open()

    controller.handle_key(ecodes.KEY_RIGHT)
    assert controller.file_index == 1
    controller.handle_key(ecodes.KEY_RIGHT)
    assert "Enter commit all changes" in overlay.last_text()
    controller.handle_key(ecodes.KEY_ENTER)

    assert repository.commits == [
        (tmp_path, "feat(review): generated by qwen", "reviewed-snapshot")
    ]
    assert completed == ["note-1"]
    assert "Committed abc123" in overlay.last_text()




def test_scoped_review_enter_finishes_after_every_file_is_reviewed(tmp_path):
    """Enter stays reserved for finishing once every file has been reviewed."""
    controller, overlay, _state, repository, cursor_calls, completed = _controller(
        tmp_path
    )
    controller.vibe_project_names = set()
    controller.open_for_title("first - Demo - feature/review")

    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_RIGHT)

    assert controller.confirm_accept is True
    assert "Enter finish reviewed task" in overlay.last_text()

    controller.handle_key(ecodes.KEY_ENTER)

    assert cursor_calls == []
    assert repository.commits == [
        (tmp_path, "feat(review): generated by qwen", "reviewed-snapshot")
    ]
    assert controller.pending_completion is not None
    assert completed == []

    controller.handle_key(ecodes.KEY_ENTER)

    assert completed == ["note-1"]




def test_non_vibe_completion_reviews_committed_diff_without_empty_commit(tmp_path):
    controller, overlay, _state, repository, _cursor, completed = _controller(tmp_path)
    clean = _workspace(tmp_path)
    repository.load_workspace = lambda _path: ReviewWorkspace(
        root=clean.root,
        branch=clean.branch,
        files=(),
        worktrees=clean.worktrees,
        snapshot=clean.snapshot,
    )
    controller.vibe_project_names = set()

    controller.open_for_title("first - Demo - feature/review")
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_ENTER)

    assert repository.commits == []
    assert controller.pending_completion is not None
    assert "Reviewed abc123" in overlay.last_text()
    assert completed == []

    controller.handle_key(ecodes.KEY_ENTER)

    assert completed == ["note-1"]




def test_right_spam_cannot_finish_review_or_accept_done(tmp_path):
    controller, _overlay, _state, repository, _cursor, completed = _controller(tmp_path)
    controller.open_for_note("note-1")
    for _ in range(10):
        controller.handle_key(ecodes.KEY_RIGHT)
    assert controller.confirm_accept
    assert repository.commits == []
    assert completed == []
    controller.handle_key(ecodes.KEY_ENTER)
    assert controller.pending_completion is not None
    for _ in range(10):
        controller.handle_key(ecodes.KEY_RIGHT)
    assert completed == []
    controller.handle_key(ecodes.KEY_ENTER)
    assert completed == ["note-1"]




def test_confirmed_completion_uses_taskbar_job_without_blocking_new_review(tmp_path):
    """Show completion progress while allowing another review to open.

    Parameters: tmp_path - isolated review fixture directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from src.notes.job_panel import JobCoordinator, JobPanel
    from src.notes.job_queue import JobQueue

    workers, frames = [], []
    queue = JobQueue()
    panel = JobPanel(SimpleNamespace(
        update=frames.append,
        hide=lambda: None,
    ), queue)
    jobs = JobCoordinator(queue=queue, panel=panel, thread_runner=workers.append)
    controller, _overlay, _state, _repo, _cursor, completed = _controller(tmp_path)
    controller.job_coordinator = jobs
    restored = []
    controller.open_for_note("note-1", on_close=lambda: restored.append(True))
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_ENTER)
    controller.handle_key(ecodes.KEY_ENTER)
    assert not controller.active
    assert restored == [True]
    assert completed == []
    assert queue.snapshot()[0].kind == "task_complete"
    assert queue.snapshot()[0].status == "running"
    assert "1 running" in frames[-1] and "Complete task:" in frames[-1]

    controller.open_for_note("note-2")
    workspace = controller.workspace
    workers.pop(0)()
    assert completed == ["note-1"]
    assert queue.snapshot()[0].status == "done"
    assert controller.active and controller.workspace is workspace
    assert controller.sessions[0].note_id == "note-2"
    assert "1 done" in frames[-1]
    panel.stop()
    print(None)




def test_vibe_completion_job_reports_failure_without_reopening_overlay(tmp_path):
    from src.notes.job_panel import JobCoordinator

    workers = []
    controller, _overlay, _state, _repo, _cursor, completed = _controller(tmp_path)
    jobs = JobCoordinator(thread_runner=workers.append)
    controller.job_coordinator = jobs
    controller.vibe_project_names = {"demo"}
    controller.complete_note = lambda _note: (_ for _ in ()).throw(RuntimeError("backup failed"))
    controller.open_for_title("first - Demo - feature/review")
    controller.handle_key(ecodes.KEY_ENTER)
    assert not controller.active
    workers.pop(0)()
    assert not controller.active
    assert completed == []
    assert jobs.queue.snapshot()[0].status == "failed"
    assert "backup failed" in jobs.queue.snapshot()[0].message




def test_historyless_task_can_confirm_done_without_claiming_review(tmp_path):
    """Unborn repositories offer explicit Done, but never Push or arrow acceptance."""
    import subprocess
    from src.code_review.repository import GitReviewRepository

    subprocess.run(["git", "init", str(tmp_path)], check=True, capture_output=True)
    controller, overlay, _state, _repo, _cursor, completed = _controller(tmp_path)
    controller.repository = GitReviewRepository()
    jobs = []
    controller.job_coordinator = SimpleNamespace(enqueue=lambda **job: jobs.append(job))
    controller.open_for_title("first - Demo - no worktree")
    assert "No Git review performed" in overlay.last_text()
    assert "Enter = move to Done" in overlay.last_text()
    assert "P = push" not in overlay.last_text()
    assert completed == []
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_P)
    assert jobs == []
    controller.handle_key(ecodes.KEY_ENTER)
    assert not controller.active
    assert len(jobs) == 1
    jobs[0]["work"](lambda percent, message: None)
    assert completed == ["note-1"]




def test_historyless_completion_can_be_cancelled_and_needs_a_note(tmp_path):
    """No-repo completion is opt-in and cannot invent a note association."""
    from dataclasses import replace
    from src.code_review.repository import GitReviewRepository

    controller, overlay, _state, _repo, _cursor, completed = _controller(tmp_path)
    controller.repository = GitReviewRepository()
    controller.open_for_note("note-1")
    assert "No Git review performed" in overlay.last_text()
    controller.handle_key(ecodes.KEY_ESC)
    assert completed == []
    assert not controller.active
    session = replace(controller.session_provider()[0], note_id="")
    controller.session_provider = lambda: [session]
    controller.open_for_title("first - Demo - no worktree")
    assert controller.pending_completion is None
    controller.handle_key(ecodes.KEY_ENTER)
    assert completed == []




def test_worktree_review_keeps_origin_project_vibe_mode(tmp_path):
    """A humanized tracker name must not lose vibe after resolving a worktree."""
    from src.code_review.sessions import build_review_sessions

    controller, overlay, _state, repository, _cursor, completed = _controller(tmp_path)
    origin = str(tmp_path / "agent_command_center")
    worktree = str(tmp_path / ".worktrees" / "acc-task")
    sessions = build_review_sessions(
        [{"token": "acc", "project_path": origin,
          "project_name": "Agent command center", "active_turn": True,
          "phrase_automation_note_id": "note-1", "kind": "claude"}],
        registry=[{"kind": "claude", "project_path": origin, "tmux_name": "acc-session",
                   "summary": "Terminal activity age"}],
        tmux_sessions=["acc-session"],
        resolve_project_path=lambda agent: worktree,
    )
    assert len(sessions) == 1
    assert sessions[0].project_path == worktree
    controller.session_provider = lambda: sessions
    controller.vibe_project_names = {origin.casefold(), "agentcommandcenter"}
    controller.open_for_title("Terminal activity age - acc-task")
    assert controller._vibe_confirm_ui is True
    assert controller.workspace is None
    assert controller.pending_vibe_complete == ("note-1",)
    assert repository.commits == []
    assert completed == []
    controller.close()
    controller.open()
    assert controller.sessions == []
    controller.vibe_project_names = set()
    controller.open_for_title("Terminal activity age - acc-task")
    assert controller._vibe_confirm_ui is False
    assert controller.sessions[0].project_path == worktree




def test_title_note_identity_overrides_wrong_project_match(tmp_path):
    """The focused note wins over a stale title; missing identities fail closed."""
    controller, _overlay, _state, _repo, _cursor, completed = _controller(tmp_path)
    controller.resolve_note_ids_for_title = lambda title: ["note-2"]
    controller.open_for_title("first - Demo - no worktree")
    assert [s.note_id for s in controller.sessions] == ["note-2"]
    controller.resolve_note_ids_for_title = lambda title: ["missing-note"]
    controller.open_for_title("first - Demo - no worktree")
    assert controller.sessions == []
    controller.handle_key(ecodes.KEY_ENTER)
    assert completed == []




def test_accept_refreshes_instead_of_committing_when_worktree_changed(tmp_path):
    controller, overlay, _state, repository, *_ = _controller(tmp_path)
    controller.open()
    current = _workspace(tmp_path)
    repository.workspace = ReviewWorkspace(
        root=current.root,
        branch=current.branch,
        files=current.files,
        worktrees=current.worktrees,
        snapshot="new-snapshot",
    )

    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_ENTER)

    assert repository.commits == []
    assert controller.file_index == 0
    assert controller.reviewed_files == set()
    assert "changed during review" in overlay.last_text()




def test_window_action_falls_through_when_no_in_progress_note_matches(tmp_path):
    """An unresolved window must leave its key to the normal § handling."""
    controller, _overlay, archived = _archive_controller(tmp_path)
    controller.resolve_note_ids_for_title = lambda title: []

    assert controller.open_for_title_action("random terminal", "archive") is None
    assert controller.active is False
    assert archived == []




def test_window_action_gives_the_key_back_when_its_callback_is_unconfigured(tmp_path):
    """Without an archive callback §+Backspace must not fall back to Done."""
    completed: list[str] = []
    controller = CodeReviewController(
        overlay=_Overlay(),
        session_provider=lambda: [],
        repository=_Repository(_workspace(tmp_path)),
        state_store=_State(),
        commit_message_generator=type(
            "Generator", (), {"generate": lambda self, path, diff: "unused"}
        )(),
        complete_note=lambda note_id: completed.append(note_id) or True,
        archive_note=None,
        resolve_note_ids_for_title=lambda title: ["note-1"],
        submit=lambda work: work(),
    )

    assert controller.open_for_title_action("first - Demo - x", "archive") is None
    assert controller.active is False
    assert controller.pending_vibe_complete is None
    assert completed == []




def test_done_confirmation_backspace_keeps_review_open(tmp_path):
    """Keep the task in progress and the review open on Backspace.

    Parameters: tmp_path - isolated review directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _state, _repo, _cursor, completed = _controller(tmp_path)
    controller.open_for_note("note-1")
    controller.pending_completion = ("note-1", "abc123", "subject", "Committed")
    controller.handle_key(ecodes.KEY_BACKSPACE)
    assert controller.pending_completion is None
    assert controller.active
    assert completed == []
    assert "kept in In Progress" in overlay.last_text()
    print(None)




def test_f4_published_patch_is_read_only_and_returns_to_close_confirmation(tmp_path):
    """Browse historical files without approving a push or closing the session.

    Parameters: tmp_path - isolated worktree identity.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _, repository, cursor_calls, completed = _controller(tmp_path)
    controller.session_provider = lambda: [
        ReviewSession("one", "note-1", str(tmp_path), "Demo", "vibe", 1, "First",
                      tmux_name="acc-selected")
    ]
    repository.workspace = replace(
        repository.workspace, files=(), published_ref="origin/main",
        published_files=repository.workspace.files,
    )
    controller.open_for_title("First", tmux_name="acc-selected")
    assert "Already published on origin/main" in overlay.last_text()
    assert "H = view published diff" in overlay.last_text()

    controller.handle_key(ecodes.KEY_H)
    assert "Published task diff (read-only)" in overlay.last_text()
    assert "src/a.py" in overlay.last_text()
    controller.handle_key(ecodes.KEY_RIGHT, alt_down=True)
    assert "src/b.py" in overlay.last_text()
    for key in (ecodes.KEY_ENTER, ecodes.KEY_RIGHT, ecodes.KEY_P, ecodes.KEY_C):
        controller.handle_key(key)
    controller.handle_key(ecodes.KEY_ENTER, ctrl_down=True)
    controller.handle_key(ecodes.KEY_E, ctrl_down=True, shift_down=True)
    assert not repository.commits and not completed and not cursor_calls
    assert controller.pending_completion is None
    assert not controller.reviewed_files

    controller.handle_key(ecodes.KEY_ESC)
    assert controller.active
    assert "Already published on origin/main" in overlay.last_text()
    controller.handle_key(ecodes.KEY_ENTER)
    assert controller.pending_completion is not None
    assert not repository.commits
    print(None)




def test_repository_button_hands_off_selected_file(tmp_path):
    """The visible editor action opens only the active selection.
    Parameters: tmp_path - checkout fixture.
    Returns: None.
    """
    print(f"{tmp_path=}")
    review, overlay, _, _, calls, _ = _controller(tmp_path)
    review.open()
    assert "[ Open repository" in overlay.last_text()
    review.handle_key(ecodes.KEY_RIGHT, alt_down=True)
    review.open_editor()
    review.open_editor()
    assert [path for path, _ in calls] == [tmp_path / "src/b.py"]
    assert not review.active
    print(None)




def test_return_to_exact_suspended_review(tmp_path):
    """Preserve selection, review progress and session identity across an editor visit.
    Parameters: tmp_path - checkout fixture.
    Returns: None.
    """
    print(f"{tmp_path=}")
    review, overlay, *_ = _controller(tmp_path)
    assert not review.return_to_review()
    review.open()
    review.handle_key(ecodes.KEY_RIGHT)
    assert "Ctrl+Super+J" in overlay.last_text()
    review.open_editor()
    assert review.return_to_review()
    assert review.active and review.file_index == 1
    assert review.reviewed_files == {"src/a.py"}
    assert "src/b.py" in overlay.last_text()
    assert not review.return_to_review()
    review.open_editor()
    review.open()
    review.close()
    assert not review.return_to_review()
    print(None)




def test_overlapping_edit_and_late_drift_need_new_approval(tmp_path, monkeypatch):
    """Require explicit review of overlapping edits and reject stale acceptance.
    Parameters: tmp_path - checkout; monkeypatch - message prompt.
    Returns: None.
    """
    print(f"{tmp_path=} {monkeypatch=}")
    git = _editor_checkout(tmp_path)
    git("reset", "HEAD", "--", "existing")
    review, overlay, *_ = _controller(tmp_path)
    review.repository = controller_module.GitReviewRepository()
    review.open()
    review.open_editor()
    (tmp_path / "existing").write_text("new version\n")
    monkeypatch.setattr("src.code_review.editor_changes.prompt_subject", lambda root, paths: "fix: update")
    assert review.return_to_review()
    assert "-pending" in overlay.last_text()
    review.handle_key(ecodes.KEY_RIGHT)
    review.handle_key(ecodes.KEY_ENTER)
    assert "-base" in overlay.last_text() and "earlier" in overlay.last_text()
    review.handle_key(ecodes.KEY_RIGHT)
    (tmp_path / "existing").write_text("later\n")
    review.handle_key(ecodes.KEY_ENTER)
    assert git("log", "-1", "--format=%s") == "base"
    assert "+later" in overlay.last_text() and not review.confirm_accept
    print(None)




def test_edits_without_handoff_are_reviewed_at_acceptance(tmp_path, monkeypatch):
    """Catch concurrent saves even if the user reached the editor independently.
    Parameters: tmp_path - checkout; monkeypatch - message prompt.
    Returns: None.
    """
    print(f"{tmp_path=} {monkeypatch=}")
    git = _editor_checkout(tmp_path)
    review, overlay, *_ = _controller(tmp_path)
    review.repository = controller_module.GitReviewRepository()
    monkeypatch.setattr("src.code_review.editor_changes.prompt_subject", lambda root, paths: "fix: deletion")
    review.open()
    (tmp_path / "file").unlink()
    review.handle_key(ecodes.KEY_RIGHT)
    review.handle_key(ecodes.KEY_ENTER)
    assert "fix: deletion" in overlay.last_text() and "FILE DELETED" in overlay.last_text()
    assert git("log", "-1", "--format=%s") == "base"
    print(None)




def test_staged_editor_change_and_hook_failure(tmp_path, monkeypatch):
    """Retry a rejected hook without disturbing unrelated changes in the real index.
    Parameters: tmp_path - checkout; monkeypatch - message prompt.
    Returns: None.
    """
    print(f"{tmp_path=} {monkeypatch=}")
    git = _editor_checkout(tmp_path)
    review, overlay, *_ = _controller(tmp_path)
    review.repository = controller_module.GitReviewRepository()
    monkeypatch.setattr("src.code_review.editor_changes.prompt_subject", lambda root, paths: "fix: staged")
    review.open()
    review.open_editor()
    (tmp_path / "file").write_text("update\n")
    git("add", "file")
    hook = tmp_path / ".git/hooks/pre-commit"
    hook.write_text("#!/bin/sh\necho rejected >&2\nexit 1\n")
    hook.chmod(0o755)
    assert review.return_to_review()
    review.handle_key(ecodes.KEY_RIGHT)
    review.handle_key(ecodes.KEY_ENTER)
    assert "rejected" in overlay.last_text()
    assert git("log", "-1", "--format=%s") == "base"
    assert git("diff", "--cached", "--name-only") == "existing\nfile"
    hook.unlink()
    review.handle_key(ecodes.KEY_RIGHT)
    review.handle_key(ecodes.KEY_ENTER)
    assert git("log", "-1", "--format=%s") == "fix: staged"
    assert git("diff", "--cached", "--name-only") == "existing"
    print(None)




def test_full_diff_restarts_and_keeps_multiple_editor_commits(tmp_path, monkeypatch):
    """Restart at page one and retain all edits on subsequent editor visits.
    Parameters: tmp_path - checkout; monkeypatch - subject prompt.
    Returns: None.
    """
    print(f"{tmp_path=} {monkeypatch=}")
    git = _editor_checkout(tmp_path)
    review, overlay, _, _, _, completed = _controller(tmp_path)
    review.repository = controller_module.GitReviewRepository()
    monkeypatch.setattr("src.code_review.editor_changes.prompt_subject", lambda root, paths: "fix: edit")
    review.open()
    for name in ("file", "third"):
        review.open_editor()
        (tmp_path / name).write_text("revised\n")
        assert review.return_to_review()
        review.handle_key(ecodes.KEY_RIGHT)
        review.handle_key(ecodes.KEY_ENTER)
        assert review.active and review.file_index == 0 and not review.confirm_accept
        assert not review.reviewed_files and not completed
        assert "pending" in overlay.last_text()
    assert [item.path for item in review.workspace.files] == ["existing", "file", "third"]
    assert git("rev-list", "--count", "HEAD") == "3"
    for _ in range(3):
        review.handle_key(ecodes.KEY_RIGHT)
    assert review.confirm_accept
    review.handle_key(ecodes.KEY_ENTER)
    assert git("show", "HEAD:existing") == "pending"
    assert completed == ["note-1"]
    print(None)




def test_task_review_keeps_base_when_editor_commit_cleans_checkout(tmp_path, monkeypatch):
    """Continue a scoped review without generating a redundant commit for a clean tree.
    Parameters: tmp_path - checkout; monkeypatch - message prompt.
    Returns: None.
    """
    print(f"{tmp_path=} {monkeypatch=}")
    git = _editor_checkout(tmp_path)
    base = git("rev-parse", "HEAD")
    git("commit", "-qm", "task")
    git("update-ref", "refs/remotes/origin/main", base)
    git("remote", "add", "origin", str(tmp_path))
    git("branch", "--set-upstream-to=origin/main")
    review, overlay, _, _, _, completed = _controller(tmp_path)
    review.repository = controller_module.GitReviewRepository()
    monkeypatch.setattr("src.code_review.editor_changes.prompt_subject", lambda root, paths: "fix: scoped")
    review.open_for_note("note-1")
    review.handle_key(ecodes.KEY_E, ctrl_down=True, shift_down=True)
    (tmp_path / "file").write_text("revised\n")
    assert review.return_to_review()
    review.handle_key(ecodes.KEY_RIGHT)
    review.handle_key(ecodes.KEY_ENTER)
    assert review.active and [item.path for item in review.workspace.files] == ["existing", "file"]
    assert not review.pending_completion
    review.handle_key(ecodes.KEY_RIGHT)
    review.handle_key(ecodes.KEY_RIGHT)
    review.handle_key(ecodes.KEY_ENTER)
    assert review.pending_completion and not completed
    assert git("log", "-1", "--format=%s") == "fix: scoped"
    assert git("rev-list", "--count", "HEAD") == "3"
    print(None)
