"""Public terminal dispatch checks using temporary notes and no real windows."""

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from src import app
from src.cli import CLIArgumentsParser
from src.hotkey.notes_agent_launch import AGENT_STARTUP_INSTRUCTIONS
from src.notes.notes_store import NotesStore


@pytest.fixture
def launch_case(tmp_path, monkeypatch):
    """Create one AFK note with a stale project login and a terminal spy.

    Parameters: tmp_path - isolated project root; monkeypatch - isolated process dependencies.
    Returns: note store, note, terminal spy and isolated project root.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}")
    root = tmp_path / "project"
    root.mkdir()
    store = NotesStore(tmp_path / "notes.json")
    project = store.add_project("ACC", (1, 2, 3))
    store.set_project_path(project.id, str(root))
    store.set_project_workspace(project.id, 5)
    store.set_project_codex_instance(project.id, 3)
    store.add("Create an afk indicator of the agent statuses.", project=project.id,
              agent_harness="ca", agent_model="gpt-6.1-terra", agent_effort="high")
    entry = store.read_entries_sorted()[0]
    state = tmp_path / "state"
    state.mkdir()
    (state / "codex-instances.json").write_text(json.dumps({"instances": [{"id": 1}, {"id": 2}], "selected": 1}))
    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(state))
    monkeypatch.setenv("PHRASE_AUTOMATION_PROJECT_DIR", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg-state"))
    launcher = MagicMock(return_value=True)
    monkeypatch.setattr("src.hotkey.notes_agent_launch._default_agent_launcher", launcher)
    result = store, entry, launcher, root
    print(result)
    return result


def test_cli_launch_preserves_prompt_model_linkage_and_project(launch_case, monkeypatch, capsys):
    """Dispatch one todo task through the shared Notes launcher and promote it.

    Parameters: launch_case - isolated task; monkeypatch - CLI argv overrides; capsys - output capture.
    Returns: None.
    """
    print(f"launch_case={launch_case}, monkeypatch={monkeypatch}, capsys={capsys}")
    store, entry, launcher, root = launch_case
    capsys.readouterr()
    monkeypatch.setattr("sys.argv", ["pa", "note-launch", "--id", entry.id, "--notes-file", str(store.path), "--model", "gpt-6.1-terra", "--effort", "high"])
    with pytest.raises(SystemExit) as exited:
        app.main()
    assert exited.value.code == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "launched"
    assert result["note_id"] == entry.id
    assert Path(result["backup_file"]).is_file()
    launcher.assert_called_once()
    argv, cwd = launcher.call_args.args[:2]
    env = launcher.call_args.kwargs["extra_env"]
    assert argv == ["ca", "-gpt-6.1-terra", "-h", entry.text + "\n\n" + AGENT_STARTUP_INSTRUCTIONS]
    assert cwd == str(root)
    assert env["PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID"] == entry.id
    assert env["PHRASE_AUTOMATION_NOTES_FILE"] == str(store.path)
    assert env["PHRASE_AUTOMATION_WORKSPACE"] == "5"
    assert "ACC_CODEX_INSTANCE" not in env
    assert store.read_entries_sorted() == []
    progress = NotesStore(store.path, collection="in_progress_notes").read_entries_sorted()
    assert [(row.id, row.text) for row in progress] == [(entry.id, entry.text)]
    assert store.read_projects()[0].agent_codex_instance == 3
    print(None)


@pytest.mark.parametrize("arguments", [["--model", "missing"], ["--effort", "ultra"], ["--codex-instance", "3"], ["--id", "missing"]])
def test_cli_launch_rejects_invalid_selection_without_mutation(launch_case, monkeypatch, capsys, arguments):
    """Reject unknown ids/models/accounts and unsupported reasoning before launch.

    Parameters: launch_case - isolated task; monkeypatch - CLI overrides; capsys - output capture; arguments - invalid selection.
    Returns: None.
    """
    print(f"launch_case={launch_case}, monkeypatch={monkeypatch}, capsys={capsys}, arguments={arguments}")
    store, entry, launcher, _root = launch_case
    before = store.path.read_bytes()
    capsys.readouterr()
    monkeypatch.setattr("sys.argv", ["pa", "note-launch", "--id", entry.id, "--notes-file", str(store.path), *arguments])
    with pytest.raises(SystemExit) as exited:
        app.main()
    assert exited.value.code == 1, arguments
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "error", arguments
    assert store.path.read_bytes() == before, arguments
    launcher.assert_not_called()
    print(None)


def test_cli_launch_failed_terminal_retains_todo(launch_case, monkeypatch, capsys):
    """A failed terminal dispatch returns an error and preserves the task state.

    Parameters: launch_case - isolated task; monkeypatch - CLI overrides; capsys - output capture.
    Returns: None.
    """
    print(f"launch_case={launch_case}, monkeypatch={monkeypatch}, capsys={capsys}")
    store, entry, launcher, _root = launch_case
    launcher.return_value = False
    before = store.path.read_bytes()
    capsys.readouterr()
    monkeypatch.setattr("sys.argv", ["pa", "note-launch", "--id", entry.id, "--notes-file", str(store.path)])
    with pytest.raises(SystemExit) as exited:
        app.main()
    assert exited.value.code == 1
    assert json.loads(capsys.readouterr().out)["status"] == "error"
    assert store.path.read_bytes() == before
    print(None)


def test_note_launch_help_describes_dispatch_without_launch(monkeypatch, capsys):
    """Expose launch operands through the same argparse help catalog as other commands.

    Parameters: monkeypatch - CLI overrides; capsys - output capture.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}, capsys={capsys}")
    capsys.readouterr()
    parser = CLIArgumentsParser()
    assert "note-launch" in parser._parser.format_help()
    monkeypatch.setattr("sys.argv", ["pa", "note-launch", "--help"])
    with pytest.raises(SystemExit) as exited:
        parser.parse()
    assert exited.value.code == 0
    help_text = capsys.readouterr().out
    for operand in ("--id", "--model", "--effort", "--codex-instance", "--notes-file"):
        assert operand in help_text
    print(None)


def test_cli_relaunch_keeps_existing_note_and_uses_explicit_registered_account(launch_case, monkeypatch, capsys):
    """Repeat a dispatch with one stable task and a launch-local account override.

    Parameters: launch_case - isolated task; monkeypatch - CLI overrides; capsys - output capture.
    Returns: None.
    """
    print(f"launch_case={launch_case}, monkeypatch={monkeypatch}, capsys={capsys}")
    store, entry, launcher, _root = launch_case
    store.move_at_to(0, "in_progress_notes")
    before = store.path.read_bytes()
    for _attempt in range(2):
        capsys.readouterr()
        monkeypatch.setattr("sys.argv", ["pa", "note-launch", "--id", entry.id, "--notes-file", str(store.path), "--codex-instance", "2"])
        with pytest.raises(SystemExit) as exited:
            app.main()
        assert exited.value.code == 0
        result = json.loads(capsys.readouterr().out)
        assert result["note_id"] == entry.id
        assert result["backup_file"] is None
        assert launcher.call_args.kwargs["extra_env"]["ACC_CODEX_INSTANCE"] == "2"
    assert store.path.read_bytes() == before
    assert launcher.call_count == 2
    print(None)


def test_cli_launch_rejects_missing_project_without_mutation(launch_case, monkeypatch, capsys):
    """An untagged task needs explicit project assignment before terminal dispatch.

    Parameters: launch_case - isolated task; monkeypatch - CLI overrides; capsys - output capture.
    Returns: None.
    """
    print(f"launch_case={launch_case}, monkeypatch={monkeypatch}, capsys={capsys}")
    store, entry, launcher, _root = launch_case
    store.set_project_at(0, None)
    before = store.path.read_bytes()
    capsys.readouterr()
    monkeypatch.setattr("sys.argv", ["pa", "note-launch", "--id", entry.id, "--notes-file", str(store.path)])
    with pytest.raises(SystemExit) as exited:
        app.main()
    assert exited.value.code == 1
    assert "project" in json.loads(capsys.readouterr().out)["detail"]
    assert store.path.read_bytes() == before
    launcher.assert_not_called()
    print(None)


@pytest.mark.parametrize("arguments", [[], ["--id", "task", "--codex-instance", "bad"], ["--id", "task", "--unknown"]])
def test_note_launch_rejects_malformed_cli(monkeypatch, arguments):
    """Require a stable id, a numeric account and supported operand names.

    Parameters: monkeypatch - CLI overrides; arguments - malformed command arguments.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}, arguments={arguments}")
    monkeypatch.setattr("sys.argv", ["pa", "note-launch", *arguments])
    with pytest.raises(SystemExit) as exited:
        CLIArgumentsParser().parse()
    assert exited.value.code == 2, arguments
    print(None)


def test_cli_launch_preserves_future_shared_fields_and_records_one_commit(launch_case, monkeypatch, capsys):
    """Promotion preserves unknown note metadata and requests one notes commit.

    Parameters: launch_case - isolated task; monkeypatch - shared store override; capsys - output capture.
    Returns: None.
    """
    print(f"launch_case={launch_case}, monkeypatch={monkeypatch}, capsys={capsys}")
    store, entry, _launcher, _root = launch_case
    document = json.loads(store.path.read_text())
    document["future"] = {"retain": True}
    document["current_notes"][0]["future_note"] = "keep"
    store.path.write_text(json.dumps(document))
    sync = MagicMock()
    store.sync = sync
    monkeypatch.setattr("src.notes.note_launch_cli._tool_store", lambda **kwargs: (store.path, store))
    capsys.readouterr()
    monkeypatch.setattr("sys.argv", ["pa", "note-launch", "--id", entry.id])
    with pytest.raises(SystemExit) as exited:
        app.main()
    assert exited.value.code == 0
    result = json.loads(capsys.readouterr().out)
    assert result["note_id"] == entry.id
    saved = json.loads(store.path.read_text())
    assert saved["future"] == {"retain": True}
    assert saved["in_progress_notes"][0]["future_note"] == "keep"
    sync.record_change.assert_called_once_with("Move note between collections")
    print(None)


def test_shared_launcher_returns_spawn_failure_and_runs_watchdog_inline(monkeypatch):
    """The CLI can wait for the shared watchdog and observe a missing emulator.

    Parameters: monkeypatch - terminal launch replacement.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    from src.hotkey.notes_agent_launch import _default_agent_launcher
    launch = MagicMock(return_value=False)
    monkeypatch.setattr("src.hotkey.notes_agent_launch.launch_terminal_window", launch)
    runner = lambda target: target()
    assert _default_agent_launcher(["ca", "task"], "/tmp", thread_runner=runner) is False
    assert launch.call_args.kwargs["thread_runner"] is runner
    print(None)


@pytest.mark.parametrize("explicit_account", [None, "2"])
def test_shared_terminal_dispatch_strips_parent_lifecycle_identity(monkeypatch, tmp_path, explicit_account):
    """Create an independent tracked terminal from inside an existing agent session.

    Parameters: monkeypatch - process collaborators; tmp_path - isolated launch directory; explicit_account - optional task login override.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}, tmp_path={tmp_path}, explicit_account={explicit_account}")
    from src.hotkey import notes_agent_launch
    from src.notes import workspace_runtime
    inherited = {
        "AGENT_COMMAND_CENTER_SESSION_RUN": "1",
        "AGENT_COMMAND_CENTER_RAW_LAUNCH": "1",
        "ACC_WORKFLOW_FILE": str(tmp_path / "parent-workflow.md"),
        "CODEX_AGENT_RUN_ID": "parent-run",
        "CODEX_AGENT_FEATURE_KEY": "parent-feature",
        "CODEX_AGENT_LABEL": "Parent agent",
        "ACC_CODEX_INSTANCE": "3",
        "TMUX": "parent-tmux",
        "TMUX_PANE": "%7",
    }
    for key, value in inherited.items():
        monkeypatch.setenv(key, value)
    child = MagicMock(pid=0)
    child.poll.return_value = None
    popen = MagicMock(return_value=child)
    monkeypatch.setattr(notes_agent_launch.subprocess, "Popen", popen)
    monkeypatch.setattr(workspace_runtime, "_terminal_commands", lambda *args, **kwargs: [["kitty", "ca", "task"]])
    monkeypatch.setattr(workspace_runtime, "_watch_terminal_launch", lambda *args, **kwargs: None)
    extra = {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "new-task", "PHRASE_AUTOMATION_NOTES_FILE": str(tmp_path / "notes.json")}
    if explicit_account:
        extra["ACC_CODEX_INSTANCE"] = explicit_account
    assert notes_agent_launch._default_agent_launcher(["ca", "task"], str(tmp_path), extra_env=extra, thread_runner=lambda target: target())
    env = popen.call_args.kwargs["env"]
    for key in inherited:
        if key != "ACC_CODEX_INSTANCE":
            assert key not in env, key
    assert env.get("ACC_CODEX_INSTANCE") == explicit_account
    assert env["PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID"] == "new-task"
    assert env["PHRASE_AUTOMATION_NOTES_FILE"] == str(tmp_path / "notes.json")
    print(None)
