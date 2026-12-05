"""ACC completion identity matching for notes alerts."""

from src.notes.acc_completion import completed_session_for


def test_completion_requires_the_bound_registry_identity():
    """Reject another launch even when it reuses the bound tmux name.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    payload = {"providers": [{"agents": [
        {"session_id": "new", "tmux_name": "acc-reused", "key": "turn", "phase": "DONE", "ready_completed_at": "2026-11-07T19:00:00+00:00", "title": "wrong"},
        {"session_id": "saved", "tmux_name": "acc-original", "key": "turn-2", "phase": "DONE", "ready_completed_at": "2026-11-07T20:00:00+00:00", "title": "correct"},
    ]}]}
    result = completed_session_for(payload, "saved", "acc-reused", "turn")
    assert result == ("2026-11-07T20:00:00+00:00", "correct")
    print(None)


def test_completion_requires_positive_proof_and_no_active_run():
    """Ignore an idle or still-running session until ACC confirms a finish.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    row = {"session_id": "saved", "phase": "DONE", "ready_completed_at": ""}
    payload = {"providers": [{"agents": [row]}]}
    assert completed_session_for(payload, "saved", "", "") is None
    row.update(ready_completed_at="2026-11-07T20:00:00+00:00", run_active=True)
    assert completed_session_for(payload, "saved", "", "") is None
    row.update(run_active=False, phase="STOPPED")
    assert completed_session_for(payload, "saved", "", "") is None
    print(None)


def test_completion_uses_fallback_identity_only_without_registry_id():
    """Match direct sessions by exact tracker key and reject ambiguous rows.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    row = {"key": "direct", "phase": "DONE", "ready_completed_at": "2026-11-07T20:00:00+00:00", "title": "Direct agent"}
    payload = {"providers": [{"agents": [row]}]}
    assert completed_session_for(payload, "", "", "direct") == ("2026-11-07T20:00:00+00:00", "Direct agent")
    payload["providers"][0]["agents"].append(dict(row))
    assert completed_session_for(payload, "", "", "direct") is None
    print(None)


def test_completion_tracker_only_alerts_new_confirmed_finishes():
    """Arm on a running session and report each later confirmed finish once.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.notes.acc_completion import AccCompletionTracker

    tracker = AccCompletionTracker()
    binding = ("session-a", "acc-a", "tracker-a")
    row = {"session_id": "session-a", "phase": "DONE", "ready_completed_at": "2026-11-07T10:00:00+00:00", "title": "Alpha"}
    payload = {"providers": [{"agents": [row]}]}
    assert tracker.observe("note-a", binding, payload) is None
    row.update(phase="RUNNING", ready_completed_at="")
    assert tracker.observe("note-a", binding, payload) is None
    row.update(phase="DONE", ready_completed_at="2026-11-07T11:00:00+00:00")
    assert tracker.observe("note-a", binding, payload) == ("2026-11-07T11:00:00+00:00", "Alpha")
    assert tracker.observe("note-a", binding, payload) is None
    print(None)


def test_completion_tracker_does_not_borrow_a_previous_binding():
    """Avoid treating a newly selected already-finished session as a new finish.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.notes.acc_completion import AccCompletionTracker

    tracker = AccCompletionTracker()
    rows = [{"session_id": "a", "phase": "RUNNING"},
            {"session_id": "b", "phase": "DONE", "ready_completed_at": "2026-11-07T11:00:00+00:00", "title": "B"}]
    payload = {"providers": [{"agents": rows}]}
    assert tracker.observe("note-a", ("a", "", ""), payload) is None
    assert tracker.observe("note-a", ("b", "", ""), payload) is None
    print(None)


def test_completion_tracker_ignores_missing_or_ambiguous_snapshots():
    """Keep the prior completion baseline across temporary ACC publication gaps.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.notes.acc_completion import AccCompletionTracker

    tracker = AccCompletionTracker()
    binding = ("a", "", "")
    row = {"session_id": "a", "phase": "RUNNING", "ready_completed_at": ""}
    payload = {"providers": [{"agents": [row]}]}
    assert tracker.observe("note", binding, payload) is None
    assert tracker.observe("note", binding, {}) is None
    duplicate = {"providers": [{"agents": [row, dict(row)]}]}
    assert tracker.observe("note", binding, duplicate) is None
    row.update(phase="DONE", ready_completed_at="2026-11-07T11:00:00+00:00", title="Alpha")
    assert tracker.observe("note", binding, payload) == ("2026-11-07T11:00:00+00:00", "Alpha")
    print(None)


def test_completion_watch_keeps_alert_until_acknowledged():
    """Keep a confirmed completion visible across later polls until handled.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.notes.acc_completion import AccCompletionWatch

    watch = AccCompletionWatch()
    bindings = {"note": ("a", "", "")}
    row = {"session_id": "a", "phase": "RUNNING"}
    payload = {"providers": [{"agents": [row]}]}
    assert watch.poll(bindings, payload) == {}
    row.update(phase="DONE", ready_completed_at="2026-11-07T11:00:00+00:00", title="Alpha")
    assert watch.poll(bindings, payload) == {"note": ("2026-11-07T11:00:00+00:00", "Alpha")}
    assert watch.poll(bindings, {}) == {"note": ("2026-11-07T11:00:00+00:00", "Alpha")}
    watch.acknowledge("note")
    assert watch.poll(bindings, payload) == {}
    print(None)


def test_completion_watch_removes_alert_after_note_unbound_or_rebound():
    """Never keep an old session's alert attached after its binding changes.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.notes.acc_completion import AccCompletionWatch

    watch = AccCompletionWatch()
    bindings = {"note": ("a", "", "")}
    row = {"session_id": "a", "phase": "RUNNING"}
    payload = {"providers": [{"agents": [row]}]}
    watch.poll(bindings, payload)
    row.update(phase="DONE", ready_completed_at="2026-11-07T11:00:00+00:00", title="Alpha")
    assert "note" in watch.poll(bindings, payload)
    assert watch.poll({"note": ("b", "", "")}, payload) == {}
    assert watch.poll({}, payload) == {}
    print(None)


def test_completion_watch_clears_observation_on_unbind_and_rebind():
    """Do not replay a completion that occurred while a note was unbound.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.notes.acc_completion import AccCompletionWatch

    watch = AccCompletionWatch()
    binding = {"note": ("a", "", "")}
    row = {"session_id": "a", "phase": "RUNNING"}
    payload = {"providers": [{"agents": [row]}]}
    watch.poll(binding, payload)
    watch.poll({}, payload)
    row.update(phase="DONE", ready_completed_at="2026-11-07T11:00:00+00:00", title="Alpha")
    assert watch.poll(binding, payload) == {}
    print(None)


def test_completion_poller_publishes_changes_and_does_not_repeat_callbacks():
    """Publish a new pending completion and retain it until acknowledged.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.notes.acc_completion import AccCompletionPoller

    row = {"session_id": "a", "phase": "RUNNING"}
    payload = {"providers": [{"agents": [row]}]}
    events = []
    poller = AccCompletionPoller(lambda: {"note": ("a", "", "")}, lambda: payload, events.append)
    assert poller.poll_once() == {}
    assert events == []
    row.update(phase="DONE", ready_completed_at="2026-11-07T11:00:00+00:00", title="Alpha")
    expected = {"note": ("2026-11-07T11:00:00+00:00", "Alpha")}
    assert poller.poll_once() == expected
    assert events == [expected]
    assert poller.poll_once() == expected
    assert events == [expected]
    poller.acknowledge("note")
    assert events == [expected, {}]
    assert poller.poll_once() == {}
    print(None)


def test_completion_poller_runs_readers_off_the_calling_thread():
    """Run ACC and note reads on a worker and stop it cleanly.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import threading
    from src.notes.acc_completion import AccCompletionPoller

    seen = []
    finished = threading.Event()
    caller = threading.get_ident()
    def read_bindings():
        """Capture the polling thread identity.

        Parameters: none.
        Returns: no bindings.
        """
        print("parameters=none")
        seen.append(threading.get_ident())
        finished.set()
        result = {}
        print(result)
        return result
    poller = AccCompletionPoller(read_bindings, lambda: {}, lambda _alerts: None, interval=0.1)
    poller.start()
    assert finished.wait(2)
    poller.stop()
    assert seen and all(identifier != caller for identifier in seen)
    assert poller._thread is None
    print(None)


def test_completion_poller_ticks_while_an_alert_is_visible():
    """Request animation frames while alerts remain pending without new completions.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.notes.acc_completion import AccCompletionPoller

    row = {"session_id": "a", "phase": "RUNNING"}
    payload = {"providers": [{"agents": [row]}]}
    frames = []
    poller = AccCompletionPoller(lambda: {"note": ("a", "", "")}, lambda: payload,
                                 lambda alerts: None, on_tick=frames.append)
    poller.poll_once()
    assert frames == []
    row.update(phase="DONE", ready_completed_at="2026-11-07T11:00:00+00:00", title="Alpha")
    poller.poll_once()
    poller.poll_once()
    assert len(frames) == 2
    assert frames[-1]["note"][1] == "Alpha"
    poller.acknowledge("note")
    poller.poll_once()
    assert len(frames) == 2
    print(None)


def test_completion_poller_recovers_after_temporary_reader_failure():
    """Keep monitoring after a transient ACC or notes read failure.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import threading
    from src.notes.acc_completion import AccCompletionPoller

    calls = []
    recovered = threading.Event()
    def read_bindings():
        """Fail the first read and signal the next successful read.

        Parameters: none.
        Returns: an empty binding map after recovery.
        """
        print("parameters=none")
        calls.append(1)
        if len(calls) == 1:
            raise OSError("temporary failure")
        recovered.set()
        result = {}
        print(result)
        return result
    poller = AccCompletionPoller(read_bindings, lambda: {}, lambda _alerts: None, interval=0.1)
    poller.start()
    try:
        assert recovered.wait(2)
    finally:
        poller.stop()
    assert len(calls) >= 2
    print(None)


def test_done_session_snapshot_requires_matching_notes_document(tmp_path):
    """Only accept session ownership from the same shared notes document.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from src.notes.acc_completion import read_done_session_snapshot
    from src.notes.notes_store import NotesStore

    store = NotesStore(path=tmp_path / "notes.json", collection="done_notes")
    store.add("done source")
    source = store.read_entries_sorted()[0]
    entries = [
        {"id": "ours", "launch_env": {"PHRASE_AUTOMATION_NOTES_FILE": str(store.path),
                                        "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": source.id}},
        {"id": "other", "launch_env": {"PHRASE_AUTOMATION_NOTES_FILE": str(tmp_path / "other.json"),
                                         "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": source.id}},
        {"id": "unknown", "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": source.id}},
    ]
    matched, done_ids = read_done_session_snapshot(store, lambda: entries)
    assert [entry["id"] for entry in matched] == ["ours"]
    assert done_ids == {source.id}
    print(None)


def test_done_evidence_requires_unique_session_and_done_source():
    """Reject missing, unrelated, and ambiguous session ownership.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.notes.acc_completion import merge_done_session_rows, completed_session_for

    entry = {"id": "a", "summary": "Source", "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "source"}}
    assert completed_session_for(merge_done_session_rows({}, [entry], {"different"}), "a", "", "") is None
    assert completed_session_for(merge_done_session_rows({}, [entry, dict(entry)], {"source"}), "a", "", "") is None
    assert completed_session_for(merge_done_session_rows({}, [entry], {"source"}), "a", "", "") == ("notes-done:source", "Source")
    print(None)
