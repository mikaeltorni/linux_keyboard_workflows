"""Public CLI completion tests with temporary notes and mocked desktop effects."""

import json
from unittest.mock import MagicMock

import pytest

from src.cli import CLIArgumentsParser, handle_mark_in_progress_done
from src.notes.notes_store import NotesStore
from src.notes.workspace_runtime import deactivate_session_by_id


@pytest.fixture
def completion_context(tmp_path, monkeypatch):
    """Seed two tasks and their independent registered sessions.

    Parameters: tmp_path - isolated files; monkeypatch - dependency overrides.
    Returns: notes path, source and done stores, selected id, events and registry rows.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    path = tmp_path / "notes.json"
    source = NotesStore(path, collection="in_progress_notes")
    done = NotesStore(path, collection="done_notes")
    source.add("Selected task")
    selected = source.read_entries_sorted()[0].id
    source.add("Keep sibling")
    rows = [
        {"id": "session-a", "tmux_name": "acc-selected", "launch_env": {
            "KBW_IN_PROGRESS_NOTE_ID": selected,
            "KBW_NOTES_FILE": str(path)}},
        {"id": "session-b", "tmux_name": "acc-sibling", "launch_env": {}},
    ]
    state = tmp_path / "state"
    (state / "sessions").mkdir(parents=True)
    (state / "sessions" / "registry.json").write_text(json.dumps({"sessions": {row["id"]: row for row in rows}}))
    monkeypatch.setenv("ACC_TRACKER_STATE_DIR", str(state))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg-state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-config"))
    events = []

    def cleanup(session_id, **kwargs):
        """Execute the real cleanup rule using detached session and window probes.

        Parameters: session_id - selected registry id; kwargs - owner dependencies.
        Returns: whether cleanup succeeded.
        """
        print(f"session_id={session_id} kwargs={kwargs}")
        assert len(source.read_entries_sorted()) == 1
        assert [note.id for note in done.read_entries_sorted()] == [selected]
        backups = list((tmp_path / "xdg-state" / "phrase-automation" / "note-backups").glob("*.json"))
        assert len(backups) == 1
        assert len(json.loads(backups[0].read_text())["in_progress_notes"]) == 2
        result = deactivate_session_by_id(session_id, session_rows=rows,
            resolve_window=lambda name: events.append(("resolve", name)) or 111,
            kill=lambda name: events.append(("kill", name)) or True,
            close_window=lambda wid: events.append(("close", wid)) or True,
            retile_after_close=lambda wid: events.append(("retile", wid)) or True)
        print(result)
        return result

    monkeypatch.setattr("src.notes.taskbar_completion.deactivate_session_by_id", cleanup)
    result = path, source, done, selected, events, rows
    print(result)
    return result


def run_completion(monkeypatch, arguments):
    """Parse and dispatch the installed CLI's public completion command.

    Parameters: monkeypatch - argv injector; arguments - raw command operands.
    Returns: None after successful command dispatch.
    """
    print(f"monkeypatch={monkeypatch} arguments={arguments}")
    monkeypatch.setattr("sys.argv", ["pa", "mark-in-progress-done", *arguments])
    args = CLIArgumentsParser(logger=MagicMock()).parse()
    handle_mark_in_progress_done(args, logger=MagicMock())
    print(None)


def test_confirmed_task_closes_only_registered_session(completion_context, monkeypatch, capsys):
    """Backup and complete one task before closing its exact window.

    Parameters: completion_context - seeded isolated stores; monkeypatch - argv injector;
        capsys - public stdout observer.
    Returns: None.
    """
    print(f"completion_context={completion_context} monkeypatch={monkeypatch} capsys={capsys}")
    path, source, done, selected, events, _rows = completion_context
    operands = ["--id", selected, "--notes-file", str(path), "--close-session", "session-a"]
    monkeypatch.setattr("sys.argv", ["pa", "mark-in-progress-done", *operands])
    capsys.readouterr()
    args = CLIArgumentsParser(logger=MagicMock()).parse()
    handle_mark_in_progress_done(args, logger=MagicMock())
    assert json.loads(capsys.readouterr().out) == {"moved": True, "note_id": selected}
    assert events == [("resolve", "acc-selected"), ("retile", 111), ("kill", "acc-selected"), ("close", 111)]
    assert [note.text for note in source.read_entries_sorted()] == ["Keep sibling"]
    assert [note.id for note in done.read_entries_sorted()] == [selected]
    with pytest.raises(SystemExit):
        run_completion(monkeypatch, operands)
    assert [note.text for note in source.read_entries_sorted()] == ["Keep sibling"]
    assert [note.id for note in done.read_entries_sorted()] == [selected]
    assert len(events) == 4
    print(None)


@pytest.mark.parametrize("invalid", [
    ["--close-session", "missing"], ["--close-session", "session-b"], ["--close-session", ""],
    ["--close-session"], ["--close-session", "session-a", "extra"], ["--unknown"],
])
def test_rejected_completion_preserves_tasks(completion_context, monkeypatch, invalid):
    """Reject invalid selectors and grammar without mutating either task.

    Parameters: completion_context - seeded isolated stores; monkeypatch - argv injector;
        invalid - invalid completion operands.
    Returns: None.
    """
    print(f"completion_context={completion_context} monkeypatch={monkeypatch} invalid={invalid}")
    path, source, done, selected, events, _rows = completion_context
    original = path.read_bytes()
    with pytest.raises(SystemExit):
        run_completion(monkeypatch, ["--id", selected, "--notes-file", str(path), *invalid])
    assert {note.text for note in source.read_entries_sorted()} == {"Selected task", "Keep sibling"}
    assert done.read_entries_sorted() == []
    assert path.read_bytes() == original
    assert events == []
    print(None)


def test_changed_note_link_is_rejected(completion_context, monkeypatch):
    """An incorrect note or file cannot close the selected session.

    Parameters: completion_context - seeded stores; monkeypatch - argv injector.
    Returns: None.
    """
    print(f"completion_context={completion_context} monkeypatch={monkeypatch}")
    path, source, done, selected, events, _rows = completion_context
    for note_id, file in [("other-note", path), (selected, path.parent / "other.json")]:
        with pytest.raises(SystemExit):
            run_completion(monkeypatch, ["--id", note_id, "--notes-file", str(file), "--close-session", "session-a"])
        assert {note.text for note in source.read_entries_sorted()} == {"Selected task", "Keep sibling"}
        assert done.read_entries_sorted() == []
        assert events == []
    print(None)


def test_completion_help_documents_scoped_close(monkeypatch):
    """Expose the close selector and backup behavior in generated command help.

    Parameters: monkeypatch - available argv injector.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    parser = CLIArgumentsParser(logger=MagicMock())
    help_text = parser.format_help("mark-in-progress-done")
    assert "--close-session" in help_text
    assert "backup" in help_text.lower()
    print(None)


@pytest.fixture
def recovered_context(completion_context, tmp_path, monkeypatch):
    """Reproduce a taskbar session whose stable note link was recovered by the monitor.

    Parameters: completion_context - isolated source and registry; tmp_path - tagged project root;
        monkeypatch - runtime storage selector overrides.
    Returns: the same context with saved title, exact prompt and project corroboration.
    """
    print(f"completion_context={completion_context} tmp_path={tmp_path} monkeypatch={monkeypatch}")
    path, source, _done, selected, _events, rows = completion_context
    project = source.add_project("Agent command center", (25, 75, 125))
    source.set_project_path(project.id, str(tmp_path / "acc"))
    source.set_project_by_id(selected, project.id)
    source.update_agent_task_by_id(selected, "Confirm task close - no worktree")
    rows[0].update(launch_env={}, summary="Confirm task close",
        project_path=str(tmp_path / "acc"), launch_command=["codex", "--", "/goal Selected task"])
    registry = tmp_path / "state" / "sessions" / "registry.json"
    registry.write_text(json.dumps({"sessions": {row["id"]: row for row in rows}}))
    monkeypatch.setenv("KBW_NOTES_SESSION_FILE", str(path))
    monkeypatch.setenv("KBW_PROJECT_DIR", str(tmp_path))
    print(completion_context)
    return completion_context


@pytest.fixture
def legacy_context(completion_context, tmp_path):
    """Store the selected session link under its pre-rename variable names.

    Parameters: completion_context - isolated source and registry; tmp_path - registry root.
    Returns: the same context with only legacy launch link names.
    """
    print(f"completion_context={completion_context} tmp_path={tmp_path}")
    path, _source, _done, selected, _events, rows = completion_context
    rows[0]["launch_env"] = {
        "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": selected,
        "PHRASE_AUTOMATION_NOTES_FILE": str(path),
    }
    registry = tmp_path / "state" / "sessions" / "registry.json"
    registry.write_text(json.dumps({"sessions": {row["id"]: row for row in rows}}))
    print(completion_context)
    return completion_context


@pytest.mark.parametrize(
    "context_name", ["completion_context", "recovered_context", "legacy_context"]
)
def test_session_only_completion_resolves_exact_task(context_name, request, monkeypatch, capsys):
    """Complete the selected task using its registry id even when note links are absent.

    Parameters: context_name - direct or recovered ownership fixture; request - fixture resolver;
        monkeypatch - public argv injector; capsys - JSON response observer.
    Returns: None.
    """
    print(f"context_name={context_name} request={request} monkeypatch={monkeypatch} capsys={capsys}")
    path, source, done, selected, events, _rows = request.getfixturevalue(context_name)
    from src.interceptor import _open_terminal_review_socket, _read_terminal_review_request

    runtime = str(path.parent / "runtime")
    monkeypatch.setenv("XDG_RUNTIME_DIR", runtime)
    with _open_terminal_review_socket(runtime) as listener:
        listener.settimeout(1)
        monkeypatch.setattr("sys.argv", ["pa", "mark-in-progress-done", "--close-session", "session-a"])
        args = CLIArgumentsParser(logger=MagicMock()).parse()
        capsys.readouterr()
        handle_mark_in_progress_done(args, logger=MagicMock())
        assert json.loads(capsys.readouterr().out) == {"review_requested": True, "note_id": selected}
        assert _read_terminal_review_request(listener) == ("close", "acc-selected")
    assert {note.text for note in source.read_entries_sorted()} == {"Selected task", "Keep sibling"}
    assert done.read_entries_sorted() == []
    assert events == []
    print(None)


@pytest.mark.parametrize("reason", ["summary", "prompt", "project", "ambiguous"])
def test_recovered_completion_rejects_uncorroborated_identity(recovered_context, tmp_path, monkeypatch, reason):
    """Reject wrong or ambiguous recovered ownership before note mutation or session cleanup.

    Parameters: recovered_context - seeded recovery case; tmp_path - registry root;
        monkeypatch - argv injector; reason - broken ownership evidence.
    Returns: None.
    """
    print(f"recovered_context={recovered_context} tmp_path={tmp_path} monkeypatch={monkeypatch} reason={reason}")
    path, source, done, _selected, events, rows = recovered_context
    if reason == "summary":
        rows[0]["summary"] = "Other task"
    elif reason == "prompt":
        rows[0]["launch_command"] = ["codex", "/goal Other task"]
    elif reason == "project":
        rows[0]["project_path"] = str(tmp_path / "other")
    else:
        rows.append({**rows[0], "id": "competing-session", "tmux_name": "acc-competitor"})
    (tmp_path / "state" / "sessions" / "registry.json").write_text(json.dumps({"sessions": {row["id"]: row for row in rows}}))
    original = path.read_bytes()
    with pytest.raises(SystemExit):
        run_completion(monkeypatch, ["--close-session", "session-a"])
    assert {note.text for note in source.read_entries_sorted()} == {"Selected task", "Keep sibling"}
    assert done.read_entries_sorted() == []
    assert path.read_bytes() == original
    assert events == []
    print(None)


@pytest.mark.parametrize("operands", [[], ["--id", "other"], ["--notes-file", "other.json"],
    ["--close-session"], ["--close-session", "missing"], ["--close-session", ""],
    ["--close-session", "session-a", "extra"],
    ["--close-session", "session-a", "--id", "other"],
    ["--close-session", "session-a", "--notes-file", "other.json"]])
def test_completion_retains_required_forms_and_rejection_state(completion_context, monkeypatch, operands):
    """Reject incomplete explicit forms and invalid session selectors without changing tasks.

    Parameters: completion_context - seeded tasks; monkeypatch - public argv injector;
        operands - incomplete or invalid CLI operands.
    Returns: None.
    """
    print(f"completion_context={completion_context} monkeypatch={monkeypatch} operands={operands}")
    path, source, done, _selected, events, _rows = completion_context
    original = path.read_bytes()
    with pytest.raises(SystemExit):
        run_completion(monkeypatch, operands)
    assert {note.text for note in source.read_entries_sorted()} == {"Selected task", "Keep sibling"}
    assert done.read_entries_sorted() == []
    assert path.read_bytes() == original
    assert events == []
    print(None)


def test_native_cli_recovered_task_waits_for_review(recovered_context, monkeypatch):
    """Run the native entrypoint and verify both isolated terminals stay live.

    Parameters: recovered_context - temporary recovered task and registry;
        monkeypatch - isolated tmux socket environment injector.
    Returns: None after the exact close review request is received.
    """
    print(f"recovered_context={recovered_context} monkeypatch={monkeypatch}")
    import os
    from pathlib import Path
    import subprocess
    import sys
    import tempfile
    from src.interceptor import _open_terminal_review_socket, _read_terminal_review_request

    path, source, done, selected, _events, _rows = recovered_context
    with tempfile.TemporaryDirectory(prefix="acc-close-") as socket_root:
        monkeypatch.setenv("TMUX_TMPDIR", socket_root)
        monkeypatch.delenv("TMUX", raising=False)
        monkeypatch.delenv("KBW_NOTES_FILE", raising=False)
        for name in ("acc-selected", "acc-sibling"):
            subprocess.run(["tmux", "-f", "/dev/null", "new-session", "-d", "-s", name, "sleep 60"], check=True)
        try:
            root = Path(__file__).resolve().parents[1]
            runtime = str(path.parent / "runtime")
            monkeypatch.setenv("XDG_RUNTIME_DIR", runtime)
            with _open_terminal_review_socket(runtime) as listener:
                listener.settimeout(1)
                process = subprocess.run([sys.executable, str(root / "main.py"),
                    "mark-in-progress-done", "--close-session", "session-a"],
                    cwd=root, env=os.environ.copy(), text=True, capture_output=True, timeout=20)
                assert process.returncode == 0, process.stdout + process.stderr
                assert json.loads(process.stdout.splitlines()[-1]) == {"review_requested": True, "note_id": selected}
                assert _read_terminal_review_request(listener) == ("close", "acc-selected")
            assert {note.text for note in source.read_entries_sorted()} == {"Selected task", "Keep sibling"}
            assert done.read_entries_sorted() == []
            for name in ("acc-selected", "acc-sibling"):
                assert subprocess.run(["tmux", "has-session", "-t", name], capture_output=True).returncode == 0
        finally:
            subprocess.run(["tmux", "kill-server"], check=False, capture_output=True)
    print(None)


def test_legacy_link_reaches_every_registry_loader(legacy_context):
    """Both registry loaders expose the selected legacy note and its file.

    Parameters: legacy_context - registry whose selected row uses pre-rename names.
    Returns: None.
    """
    print(f"legacy_context={legacy_context}")
    from src.agent_monitor.tracker_state import read_session_registry
    from src.notes.workspace_runtime import _default_session_rows

    path, _source, _done, selected, _events, _rows = legacy_context
    for load in (read_session_registry, _default_session_rows):
        env = load()[0]["launch_env"]
        assert env["KBW_IN_PROGRESS_NOTE_ID"] == selected, load
        assert env["KBW_NOTES_FILE"] == str(path), load
    print(None)
