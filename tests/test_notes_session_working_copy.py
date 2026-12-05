"""Tests for gitignored per-service notes session working copy I/O."""

import json

from src.interceptor_builder import HotkeyInterceptorBuilder
from src.notes.notes_store import NotesStore
from src.notes.session_working_copy import (
    flush_session_working_copy,
    seed_session_working_copy,
    session_working_copy_path,
)


def test_seed_loads_persisted_into_session_and_runtime_mutations_stay_in_session(
    tmp_path, monkeypatch
):
    persisted = tmp_path / "notes.json"
    session = tmp_path / ".notes-session" / "notes.json"
    persisted.write_text(
        json.dumps(
            {
                "version": 11,
                "current_notes": [],
                "in_progress_notes": [],
                "used_notes": [],
                "done_notes": [],
                "projects": [],
                "tags": [],
                "groups": [],
            }
        ),
        encoding="utf-8",
    )
    seed_session_working_copy(persisted, session)
    store = NotesStore(path=session, collection="current_notes")
    store.add("session-only")
    assert json.loads(session.read_text(encoding="utf-8"))["current_notes"][0]["text"] == "session-only"
    assert persisted.read_text(encoding="utf-8") != session.read_text(encoding="utf-8")


def test_shutdown_flush_writes_session_back_to_persisted(tmp_path):
    persisted = tmp_path / "notes.json"
    session = tmp_path / ".notes-session" / "notes.json"
    seed_session_working_copy(persisted, session)
    store = NotesStore(path=session, collection="current_notes")
    store.add("flushed on exit")
    assert not persisted.exists() or "flushed on exit" not in persisted.read_text(encoding="utf-8")
    assert flush_session_working_copy(session, persisted) is True
    assert json.loads(persisted.read_text(encoding="utf-8"))["current_notes"][0]["text"] == "flushed on exit"


def test_interceptor_builder_uses_session_working_copy_when_not_overridden(
    tmp_path, monkeypatch
):
    from unittest.mock import patch

    from src.feature_flags import FeatureFlags, NOTES_OVERLAY

    session = tmp_path / ".notes-session" / "notes.json"
    seed_calls: list[tuple] = []

    def _seed(persisted, session_path, logger=None):
        seed_calls.append((persisted, session_path))

    monkeypatch.setattr(
        "src.interceptor_builder.seed_session_working_copy", _seed
    )
    monkeypatch.setattr(
        "src.interceptor_builder.resolve_session_working_copy_path",
        lambda _root: session,
    )
    monkeypatch.delenv("PHRASE_AUTOMATION_NOTES_FILE", raising=False)

    from src.notes.git_sync import NotesGitConfig

    builder = HotkeyInterceptorBuilder(feature_flags=FeatureFlags({NOTES_OVERLAY}))
    with patch("src.interceptor_builder.NotesGitConfig.load", return_value=NotesGitConfig()):
        notes_path, _, _, _ = builder._resolve_notes_storage()

    assert notes_path == session
    assert seed_calls and seed_calls[0][1] == session
    assert session_working_copy_path(tmp_path) == tmp_path / ".notes-session" / "notes.json"