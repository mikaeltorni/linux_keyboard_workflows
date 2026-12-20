"""Restart and menu boundary checks with isolated Git storage."""

import json
import subprocess
import threading
from unittest.mock import Mock

import pytest

from src.feature_flags import FeatureFlags, NOTES_OVERLAY
from src.interceptor_builder import HotkeyInterceptorBuilder
from src.notes.git_sync import NotesGitConfig
from src.notes.notes_store import NotesStore
from tests.test_notes_mode_support_1 import _controller


def managed_builder(monkeypatch, session, config):
    """Isolate a sequence of service starts and capture shutdown callbacks.
    Parameters: monkeypatch - pytest overrides; session - temporary working copy; config - disposable Notes settings.
    Returns: store factory and registered exit callbacks.
    """
    print(f"monkeypatch={monkeypatch} session={session} config={config}")
    monkeypatch.delenv("PHRASE_AUTOMATION_NOTES_FILE", raising=False)
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_SESSION_FILE", str(session))
    monkeypatch.setattr(NotesGitConfig, "load", lambda: config)
    exits = []
    monkeypatch.setattr("src.interceptor_builder.atexit", Mock(register=exits.append))
    build = lambda: HotkeyInterceptorBuilder(feature_flags=FeatureFlags({NOTES_OVERLAY}))._build_notes_store()
    print((build, exits))
    return build, exits


def initialize_notes_repo(tmp_path):
    """Commit a disposable notes document as the initial revision.
    Parameters: tmp_path - isolated directory with notes.json.
    Returns: Git command runner scoped to the test repository.
    """
    print(f"tmp_path={tmp_path}")
    git = lambda *args: subprocess.check_output(["git", *args], cwd=tmp_path, text=True)
    git("init", "-q")
    git("config", "user.name", "Notes test")
    git("config", "user.email", "test@example.invalid")
    git("add", "notes.json")
    git("commit", "-qm", "Initial")
    print(git)
    return git


@pytest.mark.parametrize("shutdown", [False, True], ids=["interrupted", "orderly"])
def test_restart_defers_previous_session_until_menu_open(tmp_path, monkeypatch, shutdown):
    """Recover pending edits without committing changes from the reopened menu.
    Parameters: tmp_path - disposable Git checkout; monkeypatch - isolated app settings; shutdown - invoke exit flush.
    Returns: None
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} shutdown={shutdown}")
    persisted = tmp_path / "notes.json"
    session = tmp_path / ".notes-session" / "notes.json"
    NotesStore(path=persisted).add("original")
    document = json.loads(persisted.read_text())
    document.update(version=999, future={"keep": True})
    persisted.write_text(json.dumps(document))
    git = initialize_notes_repo(tmp_path)
    config = NotesGitConfig("git", tmp_path, "owner/notes", True, True)
    build, exits = managed_builder(monkeypatch, session, config)
    first = build()
    first.begin_sync_batch()
    first.add("before restart")
    first.add_tag("urgent", (1, 2, 3))
    assert "before restart" in session.read_text() and "urgent" in session.read_text()
    if shutdown:
        exits[-1]()
    second = build()
    assert "before restart" in second.read_newest_first()
    assert json.loads(session.read_text())["future"] == {"keep": True}
    assert git("rev-list", "--count", "HEAD").strip() == "1"
    pushes = []
    pushed = threading.Event()
    release = threading.Event()

    def runner(command, **kwargs):
        """Pause recovery to expose writes from the new session and intercept network calls.
        Parameters: command - Git or visibility command; kwargs - subprocess options.
        Returns: completed command result.
        """
        print(f"command={command} kwargs={kwargs}")
        assert threading.current_thread() is not threading.main_thread()
        assert release.wait(5)
        if command[0] == "gh" or command[:2] == ["git", "push"]:
            result = subprocess.CompletedProcess(command, 0, "PRIVATE", "")
            if command[0] == "git":
                pushes.append(git("show", "HEAD:notes.json"))
                pushed.set()
        else:
            result = subprocess.run(command, **kwargs)
        print(f"returncode={result.returncode} output=<private>")
        return result

    second.sync.runner = runner
    second.add("background change")
    assert git("rev-list", "--count", "HEAD").strip() == "1"
    controller, _, _ = _controller(tmp_path / "ui")
    controller.store = second
    controller.enter_view(from_top=True, paginated=False)
    second.add("after restart")
    release.set()
    assert pushed.wait(3)
    assert len(pushes) == 1 and "before restart" in pushes[0] and "urgent" in pushes[0]
    assert "after restart" not in pushes[0] and "background change" not in pushes[0]
    assert json.loads(pushes[0])["version"] == 999
    pushed.clear()
    controller.reset()
    assert pushed.wait(3)
    assert len(pushes) == 2 and "after restart" in pushes[1] and "background change" in pushes[1]
    assert git("rev-list", "--count", "HEAD").strip() == "3"
    clean = build()
    clean.sync.runner = Mock(side_effect=AssertionError("unexpected clean commit"))
    clean.begin_sync_batch()
    clean.end_sync_batch()
    clean.sync.runner.assert_not_called()
    print(None)


@pytest.mark.parametrize("inline", [False, True], ids=["compose", "inline"])
def test_restart_immediately_after_typing(tmp_path, monkeypatch, inline):
    """Show interrupted edits in the list and keep an unsubmitted new note in Compose.
    Parameters: tmp_path - disposable store; monkeypatch - app settings; inline - edit a stable note with F2.
    Returns: None
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} inline={inline}")
    from evdev import ecodes
    from tests.test_notes_mode_support_1 import _event

    session = tmp_path / ".notes-session" / "notes.json"
    persisted = tmp_path / "notes.json"
    original = "THIS SHOULD BE SAVED"
    NotesStore(path=persisted).add(original)
    build, _ = managed_builder(monkeypatch, session, NotesGitConfig("git", tmp_path))

    def open_menu():
        """Open a fresh Notes controller without entering F2 automatically.
        Parameters: none
        Returns: controller and overlay for the requested entry point.
        """
        print("parameters=none")
        controller, overlay, _ = _controller(tmp_path / "ui")
        controller.store = build()
        controller.open_for_trigger(ecodes.KEY_DOWN if inline else ecodes.KEY_LEFT)
        print((controller, overlay))
        return controller, overlay

    first, _ = open_menu()
    if inline:
        first.handle(_event(ecodes.KEY_F2), shift_down=set())
    else:
        first.handle(_event(ecodes.KEY_H), shift_down=set(), ctrl_down=True)
    first.translator.keycode_to_char.side_effect = {
        ecodes.KEY_SPACE: " ", ecodes.KEY_1: "1", ecodes.KEY_2: "2", ecodes.KEY_3: "3"
    }.get
    before = session.stat()
    if inline:
        first.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    for code in (ecodes.KEY_1, ecodes.KEY_2, ecodes.KEY_3):
        first.handle(_event(code), shift_down=set())
    expected = original + " 123" if inline else "123"
    assert first._editor.buffer == expected
    assert session.stat().st_ino == before.st_ino
    assert session.stat().st_mtime_ns == before.st_mtime_ns
    # No sleep or draft writer join. A new process only has files to read.
    second, overlay = open_menu()
    assert expected in overlay.last_update()
    if inline:
        assert second.store.read_newest_first() == [expected]
        assert json.loads(persisted.read_text())["current_notes"][0]["text"] == expected
        second.handle(_event(ecodes.KEY_F2), shift_down=set())
    else:
        assert second.store.read_newest_first() == [original]
    assert second._editor.buffer == expected
    second.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert second.store.read_newest_first() == ([expected] if inline else [expected, original])
    if not inline:
        assert second.store.read_entries_sorted()[0].priority == "high"
    third, _ = open_menu()
    assert third._editor.buffer == ""
    assert third.store.read_newest_first() == ([expected] if inline else [expected, original])
    print(None)


@pytest.mark.parametrize("local_edit", [False, True], ids=["clean", "both-changed"])
def test_restart_preserves_independent_changes(tmp_path, monkeypatch, local_edit):
    """Distinguish a stale clean copy from an edited one when the source changes.
    Parameters: tmp_path - disposable store; monkeypatch - app settings; local_edit - mutate the session too.
    Returns: None
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} local_edit={local_edit}")
    session = tmp_path / ".notes-session" / "notes.json"
    persisted = tmp_path / "notes.json"
    original = NotesStore(path=persisted)
    original.add("original")
    build, _ = managed_builder(monkeypatch, session, NotesGitConfig("git", tmp_path))
    first = build()
    first.begin_sync_batch()
    if local_edit:
        first.add("local")
    original.add("independent")
    second = build()
    expected = {"original", "independent"}
    if local_edit:
        expected.add("local")
    assert set(second.read_newest_first()) == expected
    second.sync.runner = Mock(side_effect=AssertionError("automatic commits disabled"))
    second.begin_sync_batch()
    second.end_sync_batch()
    second.sync.runner.assert_not_called()
    print(None)


@pytest.mark.parametrize("shutdown", [False, True])
def test_pull_keeps_pending_text_and_peer_additions(tmp_path, monkeypatch, shutdown):
    """Protect unfinished local edits when startup fetches a competing note revision.
    Parameters: tmp_path - isolated repository pair; monkeypatch - app settings; shutdown - flush before restart.
    Returns: None
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} shutdown={shutdown}")
    peer = tmp_path / "peer"
    local = tmp_path / "local"
    session = tmp_path / ".notes-session" / "notes.json"
    git = lambda *args: subprocess.check_output(
        ["git", "-c", "user.name=Notes", "-c", "user.email=test@example.invalid", *args],
        cwd=tmp_path, text=True,
    )
    git("init", "-q", str(peer))
    remote = NotesStore(path=peer / "notes.json")
    remote.add("original")
    note_id = remote.read_entries_sorted()[0].id
    git("-C", str(peer), "add", "notes.json")
    git("-C", str(peer), "commit", "-qm", "Initial")
    git("clone", "-q", str(peer), str(local))
    git("-C", str(local), "config", "user.name", "Notes")
    git("-C", str(local), "config", "user.email", "test@example.invalid")
    config = NotesGitConfig("git", local, auto_commit=True, auto_pull=True)
    build, exits = managed_builder(monkeypatch, session, config)
    first = build()
    first.begin_sync_batch()
    first.update_text_by_id(note_id, "pending")
    if shutdown:
        exits[-1]()
    remote.update_text_by_id(note_id, "remote")
    remote.add("peer addition")
    git("-C", str(peer), "commit", "-qam", "Peer changes")
    second = build()
    assert set(second.read_newest_first()) == {"pending", "peer addition"}
    assert git("-C", str(local), "rev-parse", "HEAD") == git("-C", str(peer), "rev-parse", "HEAD")
    print(None)


def test_previous_app_draft_recovers_once_on_open(tmp_path, monkeypatch):
    """Recover a pre-upgrade append by ID and defer its Git commit until opening.
    Parameters: tmp_path - disposable Git repo; monkeypatch - app settings.
    Returns: None
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    import hashlib
    from evdev import ecodes

    session = tmp_path / ".notes-session" / "notes.json"
    persisted = tmp_path / "notes.json"
    store = NotesStore(path=persisted)
    store.add("THIS SHOULD BE SAVED")
    target = store.read_entries_sorted()[0]
    store.add("unrelated")
    document = json.loads(persisted.read_text())
    document["current_notes"][0]["future_field"] = {"retain": True}
    persisted.write_text(json.dumps(document))
    git = initialize_notes_repo(tmp_path)
    owner = hashlib.sha256(bytes(persisted.resolve())).hexdigest()
    session.parent.mkdir()
    legacy = session.with_name(f".notes.json.{owner}.drafts")
    expected = "THIS SHOULD BE SAVED\n123"
    legacy.write_text(json.dumps({f"edit:{target.id}": {"text": expected}}))
    build, _ = managed_builder(monkeypatch, session, NotesGitConfig("git", tmp_path, auto_commit=True))
    controller, _, _ = _controller(tmp_path / "ui")
    controller.store = build()
    assert controller.store.read_newest_first() == ["unrelated", expected]
    assert git("rev-list", "--count", "HEAD").strip() == "1"
    controller.open_for_trigger(ecodes.KEY_DOWN)
    for worker in threading.enumerate():
        if worker.name == "notes-session-recovery":
            worker.join(timeout=5)
    assert git("rev-list", "--count", "HEAD").strip() == "2"
    assert git("diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD").strip() == "notes.json"
    saved = json.loads(git("show", "HEAD:notes.json"))["current_notes"][0]
    assert saved["id"] == target.id and saved["text"] == expected
    assert saved["future_field"] == {"retain": True}
    store.update_text_by_id(target.id, "later edit")
    assert build().read_newest_first() == ["unrelated", "later edit"]
    print(None)


def test_hard_exit_keeps_latest_edit_without_disk_flush_per_key(tmp_path, monkeypatch):
    """Kill a separate app immediately after a mid-text edit and retain a competing change.
    Parameters: tmp_path - disposable store; monkeypatch - isolated app settings.
    Returns: None
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    import sys
    from pathlib import Path
    from evdev import ecodes
    from tests.test_notes_mode_support_1 import _event

    session = tmp_path / ".notes-session" / "notes.json"
    persisted = tmp_path / "notes.json"
    store = NotesStore(path=persisted)
    store.add("middle")
    target = store.read_entries_sorted()[0]
    build, _ = managed_builder(monkeypatch, session, NotesGitConfig("git", tmp_path))
    result = subprocess.run(
        [sys.executable, "-c", """
import os, sys
from pathlib import Path
from unittest.mock import patch
from evdev import ecodes
from src.feature_flags import FeatureFlags, NOTES_OVERLAY
from src.interceptor_builder import HotkeyInterceptorBuilder
from src.notes.git_sync import NotesGitConfig
from tests.test_notes_mode_support_1 import _controller, _event, _type

root = Path(sys.argv[1])
controller, _, _ = _controller(root / "ui")
with patch.object(NotesGitConfig, "load", return_value=NotesGitConfig("git", root)):
    controller.store = HotkeyInterceptorBuilder(feature_flags=FeatureFlags({NOTES_OVERLAY}))._build_notes_store()
assert controller.store.path == root / ".notes-session" / "notes.json"
controller.enter_view(True, False)
controller.handle(_event(ecodes.KEY_F2), shift_down=set())
controller.handle(_event(ecodes.KEY_HOME), shift_down=set())
with patch("os.fsync", side_effect=AssertionError("per-key flush")), patch(
    "os.replace", side_effect=AssertionError("per-key rewrite")
):
    _type(controller, "edited ")
    os._exit(37)
""", str(tmp_path)],
        cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=15,
    )
    assert result.returncode == 37, result.stderr[-500:]
    assert build().read_newest_first() == ["edited middle"]
    controller, _, _ = _controller(tmp_path / "ui")
    controller.store = build()
    controller.enter_view(True, False)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    store.update_text_by_id(target.id, "concurrent edit")
    controller.store = build()
    assert controller.store.read_newest_first() == ["concurrent edit"]
    controller.enter_view(True, False)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    assert controller._editor.buffer == "edited middlea"
    print(None)


def test_interrupted_linked_summary_stays_local_until_confirmed(tmp_path, monkeypatch):
    """Resume a linked task's F2 summary without changing its body or sending it.
    Parameters: tmp_path - isolated document; monkeypatch - app settings.
    Returns: None
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from evdev import ecodes
    from tests.test_notes_mode_support_1 import _event, _type

    session = tmp_path / ".notes-session" / "notes.json"
    store = NotesStore(path=tmp_path / "notes.json", collection="in_progress_notes")
    store.add("Task body")
    entry = store.read_entries_sorted()[0]
    store.update_agent_task_by_id(entry.id, "Original - no worktree")
    build, _ = managed_builder(monkeypatch, session, NotesGitConfig("git", tmp_path))

    def open_summary():
        """Open the linked summary on a new app instance.
        Parameters: none
        Returns: Notes controller editing the linked title.
        """
        print("parameters=none")
        controller, _, _ = _controller(tmp_path / "ui")
        controller.store = build()
        controller.in_progress_store = NotesStore(path=session, collection="in_progress_notes")
        controller.set_agent_session_provider(lambda note_id: "session-one")
        controller._save_summary_async = Mock()
        controller.open_for_trigger(ecodes.KEY_DOWN)
        controller.handle(_event(ecodes.KEY_F2), shift_down=set())
        assert controller.mode == "summary_edit"
        print(controller)
        return controller

    first = open_summary()
    original = first._editor.buffer
    _type(first, "abc")
    second = open_summary()
    assert second._editor.buffer == original + "abc"
    assert second.in_progress_store.read_newest_first() == ["Task body"]
    second.handle(_event(ecodes.KEY_ESC), shift_down=set())
    second._save_summary_async.assert_not_called()
    assert open_summary()._editor.buffer == original
    print(None)
