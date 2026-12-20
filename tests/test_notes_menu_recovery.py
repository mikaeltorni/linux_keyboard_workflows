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


@pytest.mark.parametrize("shutdown", [False, True], ids=["interrupted", "orderly"])
def test_restart_defers_previous_session_until_menu_open(tmp_path, monkeypatch, shutdown):
    """Recover pending edits without committing changes from the reopened menu.
    Parameters: tmp_path - disposable Git checkout; monkeypatch - isolated app settings; shutdown - invoke exit flush.
    Returns: None
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} shutdown={shutdown}")
    persisted = tmp_path / "notes.json"
    session = tmp_path / ".notes-session" / "notes.json"
    git = lambda *args: subprocess.check_output(["git", *args], cwd=tmp_path, text=True)
    git("init", "-q")
    git("config", "user.name", "Notes test")
    git("config", "user.email", "test@example.invalid")
    NotesStore(path=persisted).add("original")
    document = json.loads(persisted.read_text())
    document.update(version=999, future={"keep": True})
    persisted.write_text(json.dumps(document))
    git("add", "notes.json")
    git("commit", "-qm", "Initial")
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
def test_unfinished_text_is_local_until_accepted(tmp_path, monkeypatch, inline):
    """Resume private editor text after a new builder replaces the running app.
    Parameters: tmp_path - disposable store; monkeypatch - app settings; inline - edit a stable note with F2.
    Returns: None
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} inline={inline}")
    from evdev import ecodes
    from tests.test_notes_mode_support_1 import _event, _type

    session = tmp_path / ".notes-session" / "notes.json"
    persisted = tmp_path / "notes.json"
    NotesStore(path=persisted).add("original")
    build, _ = managed_builder(monkeypatch, session, NotesGitConfig("git", tmp_path))

    def open_editor():
        """Build a fresh Notes controller using the managed store.
        Parameters: none
        Returns: controller displaying the requested editor.
        """
        print("parameters=none")
        controller, _, _ = _controller(tmp_path / "ui")
        controller.store = build()
        controller.open_for_trigger(ecodes.KEY_DOWN if inline else ecodes.KEY_LEFT)
        if inline:
            controller.handle(_event(ecodes.KEY_F2), shift_down=set())
        print(object.__repr__(controller))
        return controller

    first = open_editor()
    if not inline:
        first.handle(_event(ecodes.KEY_H), shift_down=set(), ctrl_down=True)
    _type(first, "hi")
    assert first.store.read_newest_first() == ["original"]
    assert "hi" not in json.loads(persisted.read_text())["current_notes"][0]["text"]
    first.store.drafts.pending.result(timeout=3)
    second = open_editor()
    expected = "originalhi" if inline else "hi"
    assert second._editor.buffer == expected
    second.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert second.store.read_newest_first() == ([expected] if inline else [expected, "original"])
    if not inline:
        assert second.store.read_entries_sorted()[0].priority == "high"
    second.store.drafts.pending.result(timeout=3)
    assert open_editor()._editor.buffer == (expected if inline else "")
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
