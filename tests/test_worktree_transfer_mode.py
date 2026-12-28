"""Controller tests for Shift+Enter transfer mode (browse list only)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from evdev import ecodes

from src.hotkey.notes_mode import NotesModeController
from src.notes.notes_store import TRANSFER_NOTE_SYSTEM_TAG, NotesStore
from tests.test_notes_mode import RecordingOverlay, _controller, _event


def test_f1_transfer_shortcuts_match_public_input(tmp_path: Path):
    """Document and exercise transfer entry and compact selection.

    Parameters: tmp_path - isolated notes and project directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from src.hotkey.notes_help import render_help_page
    from tests.help_layout import help_page_count

    pages = "\n".join(
        render_help_page(page, 40, query="transfer")
        for page in range(help_page_count(40, query="transfer"))
    )
    assert "Shift+Enter" in pages
    assert "Tab compact" in pages
    controller, _, _ = _controller(tmp_path, in_progress=["live task"])
    store = controller.in_progress_store
    project = store.add_project("Live", color=(4, 5, 6))
    store.set_project_path(project.id, str(tmp_path / "repo"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down={ecodes.KEY_LEFTSHIFT})
    assert controller.mode == "transfer"
    assert controller._transfer_compact is False
    controller.handle(_event(ecodes.KEY_TAB), shift_down=set())
    assert controller._transfer_compact is True
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"
    print(None)


def test_shift_enter_enters_transfer_mode_on_todo(tmp_path: Path):
    controller, overlay, store = _controller(tmp_path, notes=["todo task"])
    # Tag a project with a fake repo path so worktree list is attempted.
    project = store.add_project("Demo", color=(1, 2, 3))
    store.set_project_path(project.id, str(tmp_path / "repo"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.mode == "view"
    controller.handle(
        _event(ecodes.KEY_ENTER),
        shift_down={ecodes.KEY_LEFTSHIFT},
    )
    assert controller.mode == "transfer"
    text = "\n".join(
        call[1] for call in overlay.calls if call[0] == "update" and isinstance(call[1], str)
    )
    assert "Assign worktree" in text or "Transfer" in text or "worktree" in text.lower()


def test_shift_enter_in_progress_shows_compact_and_token_ui(tmp_path: Path):
    controller, overlay, _store = _controller(
        tmp_path, notes=[], in_progress=["live task"]
    )
    ip = controller.in_progress_store
    assert ip is not None
    project = ip.add_project("Live", color=(4, 5, 6))
    ip.set_project_path(project.id, str(tmp_path / "repo"))
    ip.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Cursor on in-progress section (first rows).
    controller.handle(
        _event(ecodes.KEY_ENTER),
        shift_down={ecodes.KEY_LEFTSHIFT},
    )
    assert controller.mode == "transfer"
    assert controller._transfer_section == "in_progress"
    latest = next(
        call[1]
        for call in reversed(overlay.calls)
        if call[0] == "update" and isinstance(call[1], str)
    )
    assert "COMPACT" in latest or "FULL" in latest or "transcript" in latest.lower()
    assert "prompt:" in latest


def test_transfer_todo_confirm_assigns_worktree_without_transcript(tmp_path: Path):
    controller, _overlay, store = _controller(tmp_path, notes=["assign me"])
    project = store.add_project("P", color=(1, 1, 1))
    store.set_project_path(project.id, str(tmp_path / "repo"))
    store.set_project_at(0, project.id)
    # Fake a worktree list.
    fake_wt = str(tmp_path / "repo-wt")
    Path(fake_wt).mkdir()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(
        _event(ecodes.KEY_ENTER),
        shift_down={ecodes.KEY_LEFTSHIFT},
    )
    assert controller.mode == "transfer"
    controller._worktree_choices = [(fake_wt, "feat/x", 0)]
    controller._worktree_cursor = 0
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"
    entry = store.read_entries_sorted()[0]
    assert entry.agent_worktree == fake_wt


def test_editors_do_not_use_shift_enter_for_transfer(tmp_path: Path):
    """Compose editor keeps Shift+Enter as newline, not transfer mode."""
    controller, _overlay, _ = _controller(tmp_path, notes=["x"])
    controller.enter_compose()
    assert controller.mode == "compose"
    # Shift+Enter in compose should not open transfer.
    controller.handle(
        _event(ecodes.KEY_ENTER),
        shift_down={ecodes.KEY_LEFTSHIFT},
    )
    assert controller.mode != "transfer"


def test_transferred_mark_done_archives(tmp_path: Path):
    controller, _overlay, store = _controller(
        tmp_path, notes=[], in_progress=["shipped transfer"]
    )
    ip = controller.in_progress_store
    assert ip is not None
    ip.set_agent_transferred_at(0, True)
    entry = ip.read_entries_sorted()[0]
    assert entry.agent_transferred is True
    assert entry.system_tags == [TRANSFER_NOTE_SYSTEM_TAG]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    rendered = controller._render_view()
    assert TRANSFER_NOTE_SYSTEM_TAG in rendered
    # In-progress Right marks done.
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert not ip.read_entries_sorted()
    # Should land in used_notes archive, not done_notes.
    history = controller.history_store.read_entries_sorted()
    assert any(e.text == "shipped transfer" for e in history)
    done = controller.done_store.read_entries_sorted() if controller.done_store else []
    assert not any(e.text == "shipped transfer" for e in done)


def test_transfer_mode_types_letter_c_and_tab_toggles_compact(tmp_path: Path):
    """Tab toggles compact; letter c must enter the free-text prompt."""
    controller, overlay, store = _controller(
        tmp_path, notes=[], in_progress=["live task"]
    )
    ip = controller.in_progress_store
    assert ip is not None
    project = ip.add_project("Live", color=(4, 5, 6))
    ip.set_project_path(project.id, str(tmp_path / "repo"))
    ip.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(
        _event(ecodes.KEY_ENTER),
        shift_down={ecodes.KEY_LEFTSHIFT},
    )
    assert controller.mode == "transfer"
    assert controller._transfer_compact is False
    # Type the letter c — must not toggle compact.
    controller.handle(_event(ecodes.KEY_C), shift_down=set())
    assert controller._transfer_compact is False
    assert "c" in controller._transfer_editor.buffer
    # Tab toggles compact.
    controller.handle(_event(ecodes.KEY_TAB), shift_down=set())
    assert controller._transfer_compact is True
    latest = next(
        call[1]
        for call in reversed(overlay.calls)
        if call[0] == "update" and isinstance(call[1], str)
    )
    assert "COMPACT" in latest
    assert "Tab toggles" in latest or "Tab-compact" in latest


def test_transfer_mode_alt_model_cycle_stays_in_transfer(tmp_path: Path):
    """Alt+L model cycle must keep transfer mode open (not bounce to view)."""
    controller, _overlay, store = _controller(
        tmp_path, notes=[], in_progress=["live task"]
    )
    ip = controller.in_progress_store
    assert ip is not None
    project = ip.add_project("Live", color=(4, 5, 6))
    ip.set_project_path(project.id, str(tmp_path / "repo"))
    ip.set_project_at(0, project.id)
    # Seed a harness so model cycle has a starting point.
    entries = ip.read_entries_sorted()
    # Use set via store if available; otherwise agent_harness via update paths.
    if hasattr(ip, "set_agent_config_at"):
        try:
            ip.set_agent_config_at(0, harness="ca", model=None, effort=None)
        except TypeError:
            pass
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(
        _event(ecodes.KEY_ENTER),
        shift_down={ecodes.KEY_LEFTSHIFT},
    )
    assert controller.mode == "transfer"
    # Alt+L steps model forward; mode must remain transfer.
    controller.handle(
        _event(ecodes.KEY_L),
        shift_down=set(),
        alt_down=True,
    )
    assert controller.mode == "transfer"


def test_enter_transfer_does_not_capture_tmux_on_hotkey_thread(tmp_path: Path):
    """Shift+Enter must never call capture-pane (would freeze input)."""
    captures: list[str] = []

    def capturer(session_id: str) -> str | None:
        captures.append(session_id)
        return "should not run on enter"

    controller, _overlay, _store = _controller(
        tmp_path, notes=[], in_progress=["live task"]
    )
    ip = controller.in_progress_store
    assert ip is not None
    project = ip.add_project("Live", color=(4, 5, 6))
    ip.set_project_path(project.id, str(tmp_path / "repo"))
    ip.set_project_at(0, project.id)
    controller._chat_capturer = capturer
    controller._agent_session_provider = lambda _nid: "acc-session-1"
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(
        _event(ecodes.KEY_ENTER),
        shift_down={ecodes.KEY_LEFTSHIFT},
    )
    assert controller.mode == "transfer"
    assert captures == [], f"hotkey thread captured: {captures}"


def test_confirm_transfer_invokes_acc_without_notes_precompact(tmp_path: Path):
    """Empty free-text + compact + session hands --compact to ACC; no local compact."""
    captures: list[str] = []
    compact_calls: list[str] = []
    invokations: list[list[str]] = []

    def capturer(session_id: str) -> str | None:
        captures.append(session_id)
        return "full chat"

    controller, _overlay, _store = _controller(
        tmp_path, notes=[], in_progress=["live task"]
    )
    ip = controller.in_progress_store
    assert ip is not None
    project = ip.add_project("Live", color=(4, 5, 6))
    ip.set_project_path(project.id, str(tmp_path / "repo"))
    ip.set_project_at(0, project.id)
    controller._chat_capturer = capturer
    controller._agent_session_provider = lambda _nid: "acc-session-1"
    # Inline runner so worker executes immediately for assertions.
    controller._handoff_thread_runner = lambda target: target()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(
        _event(ecodes.KEY_ENTER),
        shift_down={ecodes.KEY_LEFTSHIFT},
    )
    assert controller.mode == "transfer"
    controller._worktree_choices = [(str(tmp_path / "wt"), "feat/x", 0)]
    Path(tmp_path / "wt").mkdir(exist_ok=True)
    controller._worktree_cursor = 0
    controller._transfer_compact = True
    # Empty free-text prompt.
    controller._transfer_editor.reset("")

    import src.notes.worktree_transfer as wt
    import src.hotkey.notes_mode_agent_launch as nm

    real_compact = wt.compact_transcript_text

    def tracking_compact(text, **kwargs):
        compact_calls.append(text)
        return real_compact(text, **kwargs)

    def fake_invoke(argv, **kwargs):
        invokations.append(list(argv))
        from src.notes.worktree_transfer import TransferInvokeResult

        return TransferInvokeResult(
            ok=True, returncode=0, stdout="ok", stderr="", argv=list(argv)
        )

    def fake_resolve():
        return "agent-command-center"

    # Patch where the agent-launch mixin bound the names.
    original_invoke = nm.invoke_acc_transfer
    original_resolve = nm.resolve_acc_binary
    original_compact = nm.compact_transcript_text
    nm.invoke_acc_transfer = fake_invoke
    nm.resolve_acc_binary = fake_resolve
    nm.compact_transcript_text = tracking_compact
    try:
        # Confirm: no capture on hotkey path before worker; worker uses ACC.
        captures.clear()
        controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
        # Hotkey path must not capture; worker ACC path also must not local-compact.
        assert invokations, "ACC transfer was not invoked"
        argv = invokations[0]
        assert "--compact" in argv
        assert "--session-id" in argv
        assert "acc-session-1" in argv
        assert compact_calls == [], f"notes pre-compacted: {compact_calls}"
        # ACC path should not have needed local capture either when ACC ok.
        assert captures == [], f"fallback capture ran: {captures}"
    finally:
        nm.invoke_acc_transfer = original_invoke
        nm.resolve_acc_binary = original_resolve
        nm.compact_transcript_text = original_compact


def test_help_organizing_shift_enter_says_tab_not_c():
    from src.hotkey.notes_help import HELP_SECTIONS

    organizing = next(s for s in HELP_SECTIONS if s.title == "ORGANIZING")
    shift_enter = [e for e in organizing.entries if e.keys == "Shift+Enter"]
    assert shift_enter, "ORGANIZING must document Shift+Enter"
    action = shift_enter[0].action
    assert "Tab" in action
    assert "C toggles" not in action


def test_f1_limits_transfer_compact_to_in_progress(tmp_path: Path):
    """Describe the compact toggle's availability and verify both transfer paths.

    Parameters: tmp_path - isolated notes and project directories.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from src.hotkey.notes_help import HELP_SECTIONS

    entries = [entry for section in HELP_SECTIONS for entry in section.entries
               if entry.keys == "Shift+Enter" and "compact" in entry.action]
    for section in ("todo", "in_progress"):
        controller, _, store = _controller(
            tmp_path / section,
            notes=["todo task"] if section == "todo" else [],
            in_progress=["live task"] if section == "in_progress" else [],
        )
        selected_store = store if section == "todo" else controller.in_progress_store
        project = selected_store.add_project("Project", color=(1, 2, 3))
        selected_store.set_project_path(project.id, str(tmp_path / "repo"))
        selected_store.set_project_at(0, project.id)
        controller.open_for_trigger(ecodes.KEY_DOWN)
        controller.handle(_event(ecodes.KEY_ENTER), shift_down={ecodes.KEY_LEFTSHIFT})
        assert controller.mode == "transfer", section
        assert controller._transfer_section == section
        controller.handle(_event(ecodes.KEY_TAB), shift_down=set())
        assert controller._transfer_compact is (section == "in_progress"), section
    assert len(entries) == 2
    assert all("in-progress" in entry.action for entry in entries)
    print(None)


def test_rebound_compact_key_routes_and_updates_transfer_hint(tmp_path, monkeypatch):
    """Use the configured compact key in transfer input and its on-screen hint.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture replacing the compact binding and label.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_input, notes_mode_rendering

    monkeypatch.setattr(notes_mode_input, "TRANSFER_COMPACT_TOGGLE_KEYCODE", ecodes.KEY_F13, raising=False)
    monkeypatch.setattr(notes_mode_rendering, "TRANSFER_COMPACT_KEY_LABEL", "F13", raising=False)
    controller, overlay, _ = _controller(tmp_path, in_progress=["live task"])
    store = controller.in_progress_store
    project = store.add_project("Live", color=(4, 5, 6))
    store.set_project_path(project.id, str(tmp_path / "repo"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down={ecodes.KEY_LEFTSHIFT})
    assert controller.mode == "transfer"
    controller.handle(_event(ecodes.KEY_F13), shift_down=set())
    assert controller._transfer_compact is True
    controller.handle(_event(ecodes.KEY_TAB), shift_down=set())
    assert controller._transfer_compact is True
    assert "F13 toggles" in overlay.last_update()
    print(None)


def test_rebound_transfer_opener_uses_configured_key(tmp_path, monkeypatch):
    """Open transfer with its configured chord while preserving plain Enter.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture replacing the opener key.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_input

    monkeypatch.setattr(notes_mode_input, "TRANSFER_CONTINUE_KEYCODE", ecodes.KEY_F13, raising=False)
    controller, _, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller._select = MagicMock(return_value=(False, None, None))
    controller.handle(_event(ecodes.KEY_ENTER), shift_down={ecodes.KEY_LEFTSHIFT})
    assert controller.mode == "view"
    controller._select.assert_not_called()
    controller.handle(_event(ecodes.KEY_F13), shift_down={ecodes.KEY_LEFTSHIFT})
    assert controller.mode == "transfer"
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True)
    controller._select.assert_called_once_with(keep=True)
    print(None)


def test_missing_acc_sends_transfer_to_local_launcher(tmp_path: Path, monkeypatch):
    """Continue in the selected checkout when ACC is missing.
    Parameters: tmp_path - isolated store and checkout; monkeypatch - replace external callbacks.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    import src.hotkey.notes_mode_agent_launch as launch

    controller, _, store = _controller(tmp_path, notes=[], in_progress=["continue task"])
    project = store.add_project("Demo", color=(4, 5, 6))
    store.set_project_path(project.id, str(tmp_path / "repo"))
    controller.in_progress_store.set_project_at(0, project.id)
    controller._handoff_thread_runner = lambda target: target()
    controller._agent_session_provider = lambda note_id: None
    controller.agent_launcher = MagicMock()
    monkeypatch.setattr(launch, "resolve_acc_binary", lambda: None)
    monkeypatch.setattr(
        launch, "invoke_acc_transfer", lambda argv: MagicMock(ok=False, detail="acc_binary_missing")
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down={ecodes.KEY_LEFTSHIFT})
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    controller._worktree_choices = [(str(checkout), "feature", 0)]
    controller._worktree_cursor = 0
    controller._transfer_compact = False
    controller._transfer_editor.reset("keep going")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.agent_launcher.assert_called_once()
    argv, directory, env = controller.agent_launcher.call_args.args
    assert directory == str(checkout)
    assert "keep going" in argv[-1] and "continue task" in argv[-1]
    entry = controller.in_progress_store.read_entries_sorted()[0]
    assert env[launch.KBW_IN_PROGRESS_NOTE_ID_ENV] == entry.id
    assert TRANSFER_NOTE_SYSTEM_TAG in entry.system_tags
    print(None)
