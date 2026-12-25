"""Background polls reuse decoded files, yet notice every change on disk."""

import json
import os
from datetime import datetime, timedelta, timezone

import pytest

from src import json_document_cache
from src.agent_monitor import attention_log_watcher, tracker_state
from src.json_document_cache import read_json_document
from src.lazy_facade import facade_loader
from src.notes import acc_completion
from src.notes.notes_store import NotesStore


def replace_file(path, text):
    """Replace a file atomically, as ACC does.

    Parameters: path - target file; text - new contents.
    Returns: None.
    """
    print(f"path={path} text={text}")
    temporary = path.with_suffix(".new")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)
    print(None)


def test_json_document_is_decoded_once_until_replaced(tmp_path, monkeypatch):
    """A same-sized replacement with the same modification time is still read.

    Parameters: tmp_path - isolated directory; monkeypatch - patches the decoder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    path = tmp_path / "state.json"
    path.write_text('{"a": 1}', encoding="utf-8")
    decoded = []
    loads = json.loads
    monkeypatch.setattr(json_document_cache.json, "loads", lambda text: decoded.append(text) or loads(text))

    assert read_json_document(path) == {"a": 1}
    assert read_json_document(path) is read_json_document(path)
    assert len(decoded) == 1

    times = path.stat()
    replace_file(path, '{"a": 2}')
    os.utime(path, ns=(times.st_atime_ns, times.st_mtime_ns))
    assert read_json_document(path) == {"a": 2}
    print(None)


def test_json_document_failures_are_raised_and_not_remembered(tmp_path):
    """Missing and malformed files raise, then a repaired file is read.

    Parameters: tmp_path - isolated directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    path = tmp_path / "state.json"
    with pytest.raises(OSError):
        read_json_document(path)
    path.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError):
        read_json_document(path)
    replace_file(path, "[1]")
    assert read_json_document(path) == [1]
    path.unlink()
    with pytest.raises(OSError):
        read_json_document(path)
    print(None)


def test_tracker_state_with_invalid_agents_leaves_shared_document_alone(tmp_path):
    """The repaired agents field is a copy, not a change to the cached file.

    Parameters: tmp_path - isolated directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    path = tmp_path / "state.json"
    path.write_text('{"agents": [], "other": 1}', encoding="utf-8")
    assert tracker_state.read_tracker_state(path) == {"agents": {}, "other": 1}
    assert read_json_document(path) == {"agents": [], "other": 1}
    print(None)


def test_log_watcher_reads_appended_and_truncated_logs(tmp_path, monkeypatch):
    """Offsets follow bytes, so only new lines are parsed, also after truncation.

    Parameters: tmp_path - isolated directory; monkeypatch - records parsed lines.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    log = tmp_path / "notify.log"
    lines = []
    monkeypatch.setattr(
        attention_log_watcher, "payload_from_notify_log_line", lambda line: lines.append(line)
    )
    state = attention_log_watcher.NotifyLogTailState()

    def poll():
        """Ingest the log once.

        Parameters: none.
        Returns: the lines parsed by this poll.
        """
        print("parameters=none")
        lines.clear()
        attention_log_watcher.ingest_attention_from_notify_logs(
            [], state=state, log_paths=[log], pulses_path=tmp_path / "pulses.json"
        )
        print(lines)
        return list(lines)

    log.write_text("först\nsecond\n", encoding="utf-8")
    assert poll() == ["först", "second"]
    assert poll() == []
    with log.open("a", encoding="utf-8") as stream:
        stream.write("third\n")
    assert poll() == ["third"]
    log.write_text("new\n", encoding="utf-8")
    assert poll() == ["new"]
    assert state.offsets[str(log)] == log.stat().st_size
    print(None)


def test_note_polling_reads_the_store_only_after_a_change(tmp_path, monkeypatch):
    """Bindings and Done ids are derived again when the notes file changes.

    Parameters: tmp_path - isolated directory; monkeypatch - counts store reads.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    store = NotesStore(tmp_path / "notes.json", collection="done_notes")
    first = store.add("first note", detect_duplicates=False)
    reads = []
    original = NotesStore.read_entries_sorted
    monkeypatch.setattr(
        NotesStore, "read_entries_sorted", lambda self: reads.append(1) or original(self)
    )
    registry = [
        {"id": "ours", "launch_env": {"KBW_NOTES_FILE": str(store.path)}},
        {"id": "other", "launch_env": {"KBW_NOTES_FILE": str(tmp_path / "x.json")}},
        {"id": "unlinked"},
    ]

    for _ in range(3):
        rows, ids = acc_completion.read_done_session_snapshot(store, lambda: registry)
        assert [row["id"] for row in rows] == ["ours"]
        assert ids == {entry.id for entry in original(store)}
        assert acc_completion.read_note_bindings((store, None)) == {}
    assert len(reads) == 2

    store.add("second note", detect_duplicates=False)
    reads.clear()
    _rows, ids = acc_completion.read_done_session_snapshot(store, lambda: registry)
    assert len(ids) == 2 and len(reads) == 1
    assert first is not None
    print(None)


def test_merge_replaces_only_uniquely_owned_done_sessions():
    """Live rows keep their order and confirmed Done rows follow them.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    env = {"KBW_IN_PROGRESS_NOTE_ID": "done"}
    registry = [
        {"id": "a", "tmux_name": "acc-a", "launch_env": env},
        {"id": "twice", "launch_env": env},
        {"id": "twice", "launch_env": env},
        {"id": "b", "launch_env": env},
        {"id": "open", "launch_env": {"KBW_IN_PROGRESS_NOTE_ID": "open"}},
    ]
    payload = {"providers": [{"agents": [
        {"session_id": name} for name in ("b", "open", " a ", "twice", "live")
    ]}]}
    result = acc_completion.merge_done_session_rows(payload, registry, {"done"})
    rows = result["providers"][0]["agents"]
    assert [row["session_id"] for row in rows] == ["open", "twice", "live", "a", "b"]
    assert [row.get("_notes_done") for row in rows] == [None, None, None, True, True]
    print(None)


def test_facade_loader_imports_once_and_follows_replacement(monkeypatch):
    """The loader returns whichever module object is currently registered.

    Parameters: monkeypatch - replaces the registered module.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    import sys
    from types import ModuleType

    load = facade_loader("json", "tool")
    monkeypatch.delitem(sys.modules, "json.tool", raising=False)
    module = load()
    assert module is sys.modules["json.tool"] is load()
    other = ModuleType("json.tool")
    monkeypatch.setitem(sys.modules, "json.tool", other)
    assert load() is other
    print(None)


def test_repeated_timestamps_parse_to_the_same_utc_instant():
    """Cached parsing keeps zone, blank and malformed handling.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.agent_monitor.iso_timestamps import parse_iso_utc

    assert parse_iso_utc("2026-01-02T03:04:05Z") == datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    assert parse_iso_utc(" 2026-01-02T03:04:05+02:00 ").utcoffset() == timedelta(0)
    assert parse_iso_utc(None) is None and parse_iso_utc({"a": 1}) is None
    print(None)
