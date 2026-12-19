"""Tests for test_code_review_controller: open scenarios (moved from tests/test_code_review_controller.py)."""
from __future__ import annotations

from tests.test_code_review_controller_support import *  # noqa: F401,F403
from tests.test_code_review_controller_support import _Overlay, _Repository, _State, _archive_controller, _controller, _editor_checkout, _paged_workspace, _workspace, _wrapped_workspace  # noqa: F401



def test_open_never_blocks_hotkey_thread_while_git_loads(tmp_path):
    started = threading.Event()
    release = threading.Event()
    controller, *_ = _controller(tmp_path, submit=None)

    def blocking_load(_path):
        started.set()
        release.wait(2)
        return _workspace(tmp_path)

    controller.repository.load_workspace = blocking_load

    controller.open()

    assert started.wait(0.5)
    assert controller.loading is True
    release.set()




def test_open_never_blocks_hotkey_thread_while_saved_state_loads(tmp_path):
    started = threading.Event()
    release = threading.Event()
    controller, _overlay, state, *_ = _controller(tmp_path, submit=None)

    def blocking_state_load():
        started.set()
        release.wait(2)
        return None

    state.load = blocking_state_load

    controller.open()

    assert started.wait(0.5)
    assert controller.loading is True
    release.set()




def test_open_skips_vibe_mode_projects_without_force(tmp_path):
    controller, overlay, *_ = _controller(tmp_path)
    controller.vibe_project_names = {"demo"}

    controller.open(force=False)

    # "Demo" is a vibe-mode project, so its session is filtered out while the
    # non-vibe "Other" session stays reviewable.
    assert [s.project_name for s in controller.sessions] == ["Other"]
    assert controller.active is True




def test_open_reports_vibe_skip_when_every_session_is_vibe(tmp_path):
    controller, overlay, *_ = _controller(tmp_path)
    # Tag both live sessions' projects as vibe so nothing is reviewable.
    controller.vibe_project_names = {"demo", "other"}

    controller.open(force=False)

    # Every session belongs to a vibe-mode project, so the review is empty and
    # the overlay tells the user to hold Ctrl + Right to force a review.
    assert controller.sessions == []
    assert "vibe-mode" in overlay.last_text().lower()
    assert "ctrl" in overlay.last_text().lower()




def test_open_includes_vibe_mode_projects_when_forced(tmp_path):
    controller, overlay, *_ = _controller(tmp_path)
    controller.vibe_project_names = {"demo"}

    controller.open(force=True)

    # Ctrl forces the review, so the vibe-mode "Demo" session is included and
    # ordered after the normal session.
    assert [s.project_name for s in controller.sessions] == ["Other", "Demo"]
    assert "src/a.py" in overlay.last_text()




def test_open_reports_empty_without_vibe_when_nothing_live(tmp_path):
    controller, overlay, *_ = _controller(tmp_path)
    controller.session_provider = lambda: []
    controller.vibe_project_names = set()

    controller.open(force=False)

    assert controller.sessions == []
    assert "No live in-progress agent sessions" in overlay.last_text()




def test_open_classifies_by_project_path_tail(tmp_path):
    controller, overlay, *_ = _controller(tmp_path)
    # The vibe key is the repository path tail, not the display name.
    controller.vibe_project_names = {"session-two"}

    controller.open(force=False)

    # "Other" session lives under <tmp>/session-two, so it is skipped while
    # the "Demo" session (path <tmp>) remains reviewable.
    assert [s.project_name for s in controller.sessions] == ["Demo"]




def test_open_for_title_opens_scoped_review_for_non_vibe_project(tmp_path):
    """§+0 on a non-vibe console opens the title-scoped review UI."""
    controller, overlay, _state, repository, _cursor, completed = _controller(tmp_path)
    controller.vibe_project_names = set()

    decision = controller.open_for_title("first - Demo - feature/review")

    assert decision == (False, None, None)
    assert controller.active is True
    assert [s.project_name for s in controller.sessions] == ["Demo"]
    assert controller.workspace is not None  # review diff loaded (sync submit)
    assert controller._confirm_completion is True
    assert completed == []
    assert "Loading" in overlay.last_text() or "src/a.py" in overlay.last_text()




def test_open_for_title_vibe_shows_green_confirm_then_completes_on_enter(tmp_path):
    """§+0 on a vibe console shows green confirm; Enter completes the note."""
    from src.code_review.controller import VIBE_COMPLETE_OVERLAY_COLOR

    controller, overlay, _state, repository, _cursor, completed = _controller(tmp_path)
    controller.vibe_project_names = {"demo"}
    controller.focused_window_center_provider = lambda: (400, 300)

    decision = controller.open_for_title("first - Demo - feature/review")

    assert decision == (False, None, None)
    assert completed == []  # not until confirm
    assert controller.pending_vibe_complete == ("note-1",)
    assert controller.workspace is None
    assert controller.pending_completion is None
    assert controller.active is True
    assert controller._vibe_confirm_ui is True
    assert controller.sessions == []  # no multi-session chrome
    text = overlay.last_text()
    assert "Send" in text and "done" in text.lower()
    assert "src/a.py" not in text
    assert "session 1/" not in text.lower()
    assert "Alt+" not in text
    assert overlay.last_color() == VIBE_COMPLETE_OVERLAY_COLOR
    assert ("center_at", 400, 300) in overlay.calls
    assert repository.commits == []

    controller.handle_key(ecodes.KEY_ENTER)

    assert completed == ["note-1"]
    assert controller.pending_vibe_complete is None
    assert controller.accepting is False
    assert "Moved" in overlay.last_text() or "Done" in overlay.last_text()




def test_open_for_title_vibe_auto_closes_completed_result(monkeypatch, tmp_path):
    """The §+0 completion result closes after its read window without Esc."""
    controller, overlay, _state, _repository, _cursor, completed = _controller(tmp_path)
    controller.vibe_project_names = {"demo"}
    assert controller_module.VIBE_COMPLETE_RESULT_HIDE_SECONDS == 5.0
    monkeypatch.setattr(controller_module, "VIBE_COMPLETE_RESULT_HIDE_SECONDS", 0.05)

    controller.open_for_title("first - Demo - feature/review")
    controller.handle_key(ecodes.KEY_ENTER)

    assert completed == ["note-1"]
    assert "Auto-closes" in overlay.last_text()
    assert "Esc" not in overlay.last_text()
    # The card is a background note: § still reaches the notes menu.
    assert "§ reopens the notes menu" in overlay.last_text()
    assert controller.input_passthrough is True
    assert controller.handle_key(ecodes.KEY_ESC) == (True, None, None)
    assert controller.active is True
    timer = controller._vibe_result_timer
    assert timer is not None
    timer.join(timeout=1.0)

    assert controller.active is False
    assert controller._vibe_confirm_ui is False
    assert overlay.calls[-2:] == [("hide",), ("color", None)]




def test_open_for_title_vibe_cancel_does_not_complete(tmp_path):
    """Esc on the vibe confirm aborts without completing."""
    controller, overlay, _state, repository, _cursor, completed = _controller(tmp_path)
    controller.vibe_project_names = {"demo"}

    controller.open_for_title("first - Demo - feature/review")
    assert controller.pending_vibe_complete == ("note-1",)

    # Alt+↑ must not cycle projects in the green confirm.
    controller.handle_key(ecodes.KEY_UP, alt_down=True)
    assert controller.active is True
    assert controller.pending_vibe_complete == ("note-1",)
    assert completed == []

    controller.handle_key(ecodes.KEY_ESC)

    assert completed == []
    assert controller.active is False
    assert controller.pending_vibe_complete is None
    assert controller._vibe_confirm_ui is False




def test_open_for_title_vibe_does_not_bulk_complete_project_sessions(tmp_path):
    """§+0 must not offer every note on the project when the title is ambiguous."""
    sessions = [
        ReviewSession("a", "note-a", "/repo/phrase_automation", "PA", "codex", 1, "cli-a"),
        ReviewSession("b", "note-b", "/repo/phrase_automation", "PA", "codex", 2, "cli-b"),
    ]
    completed: list[str] = []
    controller = CodeReviewController(
        overlay=_Overlay(),
        session_provider=lambda: sessions,
        repository=_Repository(_workspace(tmp_path)),
        state_store=_State(),
        complete_note=lambda note_id: completed.append(note_id) or True,
        submit=lambda work: work(),
        vibe_project_provider=lambda: {"phrase_automation", "pa"},
        resolve_note_ids_for_title=lambda _title: [],
        focused_window_center_provider=lambda: (10, 10),
    )

    controller.open_for_title("something - phrase_automation - wt")

    assert controller._vibe_confirm_ui is False
    assert controller.pending_vibe_complete is None  # no single focused note
    assert completed == []
    text = controller.overlay.last_text().lower()
    assert "session 1/" not in text
    assert "alt+" not in text
    assert "no live agent session matches" in text




def test_open_for_title_vibe_matches_ai_agent_task_title(tmp_path):
    """AI window titles like “Show ai title for 15 seconds …” resolve the note."""
    from src.code_review.controller import VIBE_COMPLETE_OVERLAY_COLOR

    ai_title = (
        "Show ai title for 15 seconds - phrase_automation - "
        "phrase_automation-wt-feat-done-toast-ai-title"
    )
    # Session lacks note_id (common tracker gap); title resolver supplies it.
    sessions = [
        ReviewSession(
            "tok",
            "",
            "/home/mk/projects/phrase_automation",
            "Phrase automation",
            "codex",
            1,
            "/home/mk/.local/bin/claude --model x",
        )
    ]
    completed: list[str] = []
    centers: list[tuple[int, int]] = []
    controller = CodeReviewController(
        overlay=_Overlay(),
        session_provider=lambda: sessions,
        repository=_Repository(_workspace(tmp_path)),
        state_store=_State(),
        commit_message_generator=type(
            "Generator", (), {"generate": lambda self, path, diff: "unused"}
        )(),
        complete_note=lambda note_id: completed.append(note_id) or True,
        submit=lambda work: work(),
        vibe_project_provider=lambda: {
            "phraseautomation",
            "phrase_automation",
            "/home/mk/projects/phrase_automation",
        },
        resolve_note_ids_for_title=lambda title: (
            ["note-ai-15"]
            if "show ai title for 15 seconds" in title.casefold()
            else []
        ),
        focused_window_center_provider=lambda: centers.append((120, 80)) or (120, 80),
    )

    controller.open_for_title(ai_title)

    assert controller.pending_vibe_complete == ("note-ai-15",)
    assert "Show ai title for 15 seconds" in controller.message
    assert controller.overlay.last_color() == VIBE_COMPLETE_OVERLAY_COLOR
    assert ("center_at", 120, 80) in controller.overlay.calls

    controller.handle_key(ecodes.KEY_RIGHT)
    assert completed == []
    controller.handle_key(ecodes.KEY_ENTER)
    assert completed == ["note-ai-15"]




def test_open_for_title_vibe_completes_via_notes_completion_service(tmp_path):
    """§+0 vibe confirm→Enter drives real backup+move+deactivate completion."""
    from src.code_review.notes_completion import NotesCompletionService
    from src.notes.notes_store import NotesStore

    notes_path = tmp_path / "notes.json"
    backup_dir = tmp_path / "backups"
    in_progress = NotesStore(notes_path, collection="in_progress_notes")
    done = NotesStore(notes_path, collection="done_notes", max_entries=200)
    in_progress.add("Ship vibe feature")
    note_id = in_progress.read_entries_sorted()[0].id
    stopped: list[str] = []
    service = NotesCompletionService(
        in_progress_store=in_progress,
        done_store=done,
        backup_dir=backup_dir,
        deactivate_linked_session=stopped.append,
    )
    workspace = _workspace(tmp_path)
    session = ReviewSession(
        "vibe-token",
        note_id,
        str(tmp_path / "vibe-proj"),
        "VibeProj",
        "codex",
        1,
        "Ship vibe feature",
    )
    controller = CodeReviewController(
        overlay=_Overlay(),
        session_provider=lambda: [session],
        repository=_Repository(workspace),
        state_store=_State(),
        commit_message_generator=type(
            "Generator", (), {"generate": lambda self, path, diff: "unused"}
        )(),
        complete_note=service.complete,
        submit=lambda work: work(),
        vibe_project_provider=lambda: {"vibeproj"},
    )

    controller.open_for_title("Ship vibe feature - VibeProj - main")
    assert in_progress.read_entries_sorted()  # still in progress until confirm
    controller.handle_key(ecodes.KEY_ENTER)

    assert in_progress.read_entries_sorted() == []
    assert [entry.id for entry in done.read_entries_sorted()] == [note_id]
    assert stopped == [note_id]
    assert list(backup_dir.glob("notes-*.json"))
    assert controller.workspace is None
    assert controller.pending_completion is None




def test_open_never_blocks_hotkey_thread_while_overlay_transport_writes(tmp_path):
    started = threading.Event()
    release = threading.Event()
    controller, overlay, *_ = _controller(tmp_path, submit=None)

    def blocking_update(text):
        started.set()
        release.wait(2)
        overlay.calls.append(("update", text))

    overlay.update = blocking_update

    controller.open()

    assert started.wait(0.5)
    assert controller.active is True
    release.set()




def test_open_for_title_respects_saved_monitor(tmp_path, monkeypatch):
    """Check F4 placement before and after a saved primary override.
    Parameters: tmp_path - isolated home and state; monkeypatch - display and environment isolation.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from tests.test_review_monitor import VERTICAL_PRESENT, _fake_run
    from src.code_review.review_monitor import probe_review_target

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv(REVIEW_MONITOR_ENV, raising=False)
    displays = VERTICAL_PRESENT.replace("1080x1920", "2160x3840")
    monkeypatch.setattr(
        controller_module, "probe_review_target",
        lambda **kw: probe_review_target(run=_fake_run(displays), **kw),
    )
    controller, overlay, *_ = _controller(tmp_path)
    assert controller.open_for_title("first - Demo - no worktree") == (False, None, None)
    assert ("center_at", 4920, 2040) in overlay.calls
    assert controller._screen_height_px == 3840
    portrait_rows = controller._visible_diff_rows()
    controller.close()
    env = tmp_path / ".config/phrase-automation/env"
    env.parent.mkdir(parents=True, exist_ok=True)
    env.write_text("OTHER=value\nPHRASE_AUTOMATION_REVIEW_MONITOR=primary\n")
    overlay.calls.clear()
    controller.open_for_title("first - Demo - no worktree")
    assert not any(call[0] == "center_at" for call in overlay.calls)
    assert any(call[0] == "show" for call in overlay.calls)
    assert controller._screen_height_px == 2160
    assert portrait_rows > controller._visible_diff_rows()
    print(None)




def test_open_for_title_uses_vertical_monitor_in_vertical_mode(tmp_path, monkeypatch):
    """With vertical mode enabled, F4 review anchors to the vertical monitor.

    Parameters: tmp_path - isolated fixture directory; monkeypatch - pytest
        fixture setting the env var and stubbing the probe with a vertical target.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    monkeypatch.setenv(REVIEW_MONITOR_ENV, "vertical")
    target = ReviewTarget((3840, 120, 1080, 1920), (4380, 1080), "vertical", "vertical")
    monkeypatch.setattr(controller_module, "probe_review_target", lambda **kwargs: target)
    controller, overlay, *_ = _controller(tmp_path)

    controller.open_for_title("first - Demo - no worktree")

    assert ("center_at", 4380, 1080) in overlay.calls
    print(None)
