"""Public behavior of the public-repository vibe permission."""

import json
from concurrent.futures import ThreadPoolExecutor
import subprocess
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from evdev import ecodes

from src.notes.notes_store import NotesStore


def test_project_permission_probe_does_not_hold_notes_lock(tmp_path, monkeypatch):
    """Let another Notes caller read while the permission check is blocked.

    Parameters: tmp_path - isolated notes directory; monkeypatch - permission hook.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.notes import vibe_auto_push

    path = tmp_path / "notes.json"
    repo = str(tmp_path / "project")
    store = NotesStore(path)
    observer = NotesStore(path)
    project = store.add_project("Public", (30, 60, 90))
    store.set_project_path(project.id, repo)
    monkeypatch.setattr(vibe_auto_push, "public_vibe_blocked", lambda _: False)
    assert store.set_project_vibe(project.id, True).vibe
    assert store.add("Verify keyboard playback", detect_duplicates=False)
    started = threading.Event()
    release = threading.Event()

    def blocked_probe(repo_path):
        """Pause visibility evaluation until the other Notes read returns.

        Parameters: repo_path - checkout checked by the project permission policy.
        Returns: True to suppress vibe mode without public consent.
        """
        print(f"repo_path={repo_path}")
        assert repo_path == repo
        started.set()
        assert release.wait(5)
        print(True)
        return True

    monkeypatch.setattr(vibe_auto_push, "public_vibe_blocked", blocked_probe)
    with ThreadPoolExecutor(max_workers=2) as pool:
        reading = pool.submit(store.read_projects)
        try:
            assert started.wait(2)
            assert pool.submit(observer.read_entries_sorted).result(timeout=0.5)[0].text == "Verify keyboard playback"
        finally:
            release.set()
        assert reading.result(timeout=2)[0].vibe is False
    print(None)


def test_public_repo_needs_its_own_override(tmp_path, monkeypatch):
    """Protect both new and legacy mode flags and honor exact local consent.

    Parameters: tmp_path - isolated notes and Git checkout; monkeypatch - GitHub stub.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.notes import vibe_auto_push

    repo = tmp_path / "project"
    repo.mkdir()
    run = subprocess.run
    run(["git", "init"], cwd=repo, check=True, capture_output=True)
    run(["git", "remote", "add", "origin", "https://github.com/acme/public.git"], cwd=repo, check=True)
    monkeypatch.setattr(vibe_auto_push.subprocess, "run", lambda args, **kw: (
        SimpleNamespace(returncode=0, stdout="PUBLIC\n")
        if args[0] == "gh" else run(args, **kw)
    ))
    notes = tmp_path / "notes.json"
    store = NotesStore(str(notes))
    project = store.add_project("Public", (30, 60, 90))
    store.set_project_path(project.id, str(repo))
    with pytest.raises(ValueError, match="public"):
        store.set_project_vibe(project.id, True)
    assert store.read_projects()[0].vibe is False

    document = json.loads(notes.read_text())
    document["projects"][0]["vibe"] = True
    notes.write_text(json.dumps(document))
    assert store.read_projects()[0].vibe is False
    assert json.loads(notes.read_text())["projects"][0]["vibe"] is True
    run(["git", "config", "--local", "phraseautomation.autoPushPublic", "acme/other"], cwd=repo, check=True)
    with pytest.raises(ValueError, match="public"):
        store.set_project_vibe(project.id, True)
    assert store.set_project_vibe(project.id, True, override_public=True).vibe
    assert store.read_projects()[0].vibe is True
    run(["git", "config", "--local", "--unset", "phraseautomation.autoPushPublic"], cwd=repo, check=True)
    assert store.read_projects()[0].vibe is False
    print(None)


def test_project_menu_shift_v_requests_explicit_override(tmp_path):
    """Send only Shift+V to the selected project's override operation.

    Parameters: tmp_path - isolated notes store.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from src.hotkey.notes_mode import NotesModeController

    store = NotesStore(str(tmp_path / "notes.json"))
    project = store.add_project("Public", (30, 60, 90))
    controller = NotesModeController(store=store, overlay=Mock(), translator=Mock())
    controller.active = True
    controller.mode = "project"
    controller._projects = [project]
    controller._project_cursor = 0
    controller._toggle_project_vibe = Mock(return_value=(False, None, None))
    event = SimpleNamespace(type=ecodes.EV_KEY, code=ecodes.KEY_V, value=1)
    controller.handle(event, shift_down=set(), ctrl_down=False, caps_lock=False)
    controller._toggle_project_vibe.assert_called_once_with(project.id)
    controller._toggle_project_vibe.reset_mock()
    controller.handle(event, shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=False, caps_lock=False)
    controller._toggle_project_vibe.assert_called_once_with(project.id, override_public=True)
    print(None)
