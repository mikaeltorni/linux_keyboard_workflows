"""Public behavior of the native kitty launchers and the shared folder lookup.

Terminals are only planned with ``--dry-run`` or opened with a stand-in kitty.
"""

import json
import os
import re
import subprocess
import time
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import pytest

from scripts import launcher_common
from src import agent_window_icons
from src.command_variable_expander import CommandVariableExpander
from src.hotkey_binding import HotkeyBinding
from tests.native_tools import tool


def make_repo(path, real=False):
    """Create a project folder.

    Parameters: path - folder; real - initialize Git instead of a bare `.git` folder.
    Returns: the folder.
    """
    print(f"path={path}, real={real}")
    path.mkdir()
    if real:
        subprocess.run(["git", "init", "-q", str(path)], check=True)
    else:
        (path / ".git").mkdir()
    print(path)
    return path


def launch(mode, home, *args, **settings):
    """Run a launcher without desktop access.

    Parameters: mode - single, multi or split; home - isolated home folder;
    args - command-line arguments; settings - extra environment variables.
    Returns: the completed process.
    """
    print(f"mode={mode}, home={home}, args={args}, settings={settings}")
    hidden = ("DISPLAY", "WAYLAND_DISPLAY", "KBW_KITTY_CWD", "XDG_DATA_HOME")
    env = {name: value for name, value in os.environ.items() if name not in hidden}
    program = tool("kitty-launcher").with_name(f"kitty-{mode}-launcher")
    result = subprocess.run(
        [str(program), *args],
        env={**env, "HOME": str(home), **settings},
        capture_output=True,
        text=True,
        timeout=30,
    )
    print(result)
    return result


def plans(mode, cwd, command, *skipped, **settings):
    """List the terminals a command would open.

    Parameters: mode - launcher mode; cwd - starting folder; command - typed text;
    skipped - executables that skip clean repositories; settings - environment.
    Returns: (folder name, command) pairs.
    """
    print(f"mode={mode}, cwd={cwd}, command={command}, skipped={skipped}, settings={settings}")
    filters = [f"--skip-clean-git-command={name}" for name in skipped]
    args = ("--command", command, "--cwd", str(cwd), "--dry-run", *filters)
    completed = launch(mode, cwd, *args, **settings)
    assert completed.returncode == 0, completed.stderr
    result = [(Path(plan["cwd"]).name, plan["command"]) for plan in json.loads(completed.stdout)]
    print(result)
    return result


@pytest.fixture
def projects(tmp_path):
    """Create projects a and b beside folders that must be ignored.

    Parameters: tmp_path - test directory.
    Returns: the parent folder, named work.
    """
    print(f"tmp_path={tmp_path}")
    parent = tmp_path / "work"
    parent.mkdir()
    make_repo(parent / "b")
    make_repo(parent / ".hidden")
    (parent / "a").mkdir()
    (parent / "a" / ".git").write_text("gitdir: /elsewhere", encoding="utf-8")
    (parent / "group").mkdir()
    (parent / "link").symlink_to(parent / "b")
    (parent / "file.txt").write_text("x", encoding="utf-8")
    print(parent)
    return parent


@pytest.mark.parametrize(
    ("mode", "command", "expected"),
    [
        ("single", "ls", [("work", "ls")]),
        ("single", "ls --a", [("work", "ls --a")]),
        ("multi", "ls", [("a", "ls"), ("b", "ls")]),
        ("multi", "cca x -- a", [("b", "cca x")]),
        ("multi", "claude --a", [("b", "claude")]),
        ("multi", "claude --continue", [("a", "claude --continue"), ("b", "claude --continue")]),
        ("multi", "claude --a && git status", [("b", "claude  && git status")]),
        ("multi", "claude -- a b", []),
        ("split", "-l -c scan", [("a", "cca -l -c scan"), ("b", "ca -l -c scan")]),
        ("split", "scan -- a", [("b", "ca scan")]),
    ],
)
def test_commands_are_spread_over_projects(projects, mode, command, expected):
    """Open the right projects with the right command.

    Parameters: projects - parent folder; mode - launcher mode; command - typed
    text; expected - folder and command pairs.
    Returns: None.
    """
    print(f"projects={projects}, mode={mode}, command={command}, expected={expected}")
    assert plans(mode, projects, command) == expected
    print("None")


@pytest.mark.parametrize(("mode", "expected"), [("multi", "ls"), ("split", "cca ls")])
def test_a_folder_without_projects_opens_one_terminal(tmp_path, mode, expected):
    """Fall back to the folder itself, so a command is never dropped.

    Parameters: tmp_path - test directory; mode - launcher mode; expected - command.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, mode={mode}, expected={expected}")
    (tmp_path / "group").mkdir()
    assert plans(mode, tmp_path, "ls") == [(tmp_path.name, expected)]
    print("None")


def test_an_expanded_shortcut_keeps_its_exclusion(projects):
    """Exclude a project from a command typed through a shortcut variable.

    Parameters: projects - parent folder.
    Returns: None.
    """
    print(f"projects={projects}")
    binding = HotkeyBinding(
        sequence="ca", action="type_command", description="Claude", command="claude"
    )
    expanded = CommandVariableExpander(bindings=[binding]).expand("§ca -- a")
    assert plans("multi", projects, expanded) == [("b", "claude")]
    print("None")


def test_configured_commands_skip_clean_repositories(tmp_path):
    """Skip clean repositories only for the configured executables.

    Parameters: tmp_path - test directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    clean = make_repo(tmp_path / "clean", real=True)
    dirty = make_repo(tmp_path / "dirty", real=True)
    (dirty / "new.txt").write_text("change", encoding="utf-8")
    for command in ("cac", "cac -m x", "/opt/tools/cac", "A=1 env -i B=2 cac"):
        assert plans("multi", tmp_path, command, "ccc", "cac") == [("dirty", command)]
    assert len(plans("multi", tmp_path, "pytest", "cac")) == 2
    assert len(plans("split", tmp_path, "cac", "cac")) == 2
    assert plans("single", clean, "cac", "cac") == []
    assert plans("multi", clean, "cac", "cac") == []
    print("None")


def test_a_failed_git_check_keeps_the_project(tmp_path):
    """Open a project whose Git state cannot be read.

    Parameters: tmp_path - test directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    make_repo(tmp_path / "broken")
    assert plans("multi", tmp_path, "cac", "cac") == [("broken", "cac")]
    print("None")


def test_starting_folder_order(tmp_path):
    """Prefer the argument, then the variable, then the home folder.

    Parameters: tmp_path - test directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    for argument, variable, expected in (
        (str(first), str(second), first),
        ("$HOME/first", str(second), first),
        ("${HOME}/first", "", first),
        ("~/first", "", first),
        ("$KBW_UNSET/first", "~/second", second),
        (None, "$HOME/second", second),
        (None, "", tmp_path),
        ("/missing", "/missing", tmp_path),
    ):
        args = ["--command", "ls", "--dry-run"] + (["--cwd", argument] if argument else [])
        result = launch("single", tmp_path, *args, KBW_KITTY_CWD=variable)
        assert json.loads(result.stdout) == [{"cwd": str(expected), "command": "ls"}]
    print("None")


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ([], "--command is required"),
        (["--command"], "--command needs a value"),
        (["--command", "ls", "--bogus"], "unknown argument --bogus"),
        (["--command", "ls", "extra"], "unknown argument extra"),
    ],
)
def test_invalid_arguments_are_explained(tmp_path, args, message):
    """Reject bad command lines with status 2.

    Parameters: tmp_path - test directory; args - arguments; message - explanation.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, args={args}, message={message}")
    result = launch("single", tmp_path, *args)
    assert (result.returncode, message in result.stderr) == (2, True)
    print("None")


def open_terminal(tmp_path, command, **settings):
    """Open one terminal with a stand-in kitty.

    Parameters: tmp_path - home folder; command - typed text; settings - environment.
    Returns: the arguments kitty received.
    """
    print(f"tmp_path={tmp_path}, command={command}, settings={settings}")
    folder = tmp_path / "bin"
    folder.mkdir(exist_ok=True)
    received = tmp_path / "received"
    kitty = folder / "kitty"
    kitty.write_text(
        f'#!/bin/sh\nprintf "%s\\0" "$@" > "{received}.new"\nmv "{received}.new" "{received}"\n',
        encoding="utf-8",
    )
    kitty.chmod(0o755)
    path = f"{folder}:{os.environ['PATH']}"
    args = ("--command", command, "--cwd", str(tmp_path))
    result = launch("single", tmp_path, *args, PATH=path, **settings)
    assert result.returncode == 0, result.stderr
    deadline = time.monotonic() + 10
    while not received.exists() and time.monotonic() < deadline:
        time.sleep(0.01)
    arguments = received.read_text(encoding="utf-8").split("\0")[:-1]
    received.unlink()
    print(arguments)
    return arguments


def test_the_terminal_keeps_an_interactive_shell(tmp_path):
    """Leave a live shell after the command, without agent files.

    Parameters: tmp_path - home folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    expected = ["--detach", "--directory", str(tmp_path), "bash", "-c", "ls -la; exec bash"]
    assert open_terminal(tmp_path, "ls -la") == expected
    assert not (tmp_path / ".local").exists()
    print("None")


@pytest.mark.parametrize("key", sorted(agent_window_icons.AGENT_BRANDS))
def test_agent_terminals_get_the_same_icon_as_the_notes_overlay(tmp_path, key):
    """Install the icon and entry the Python application would write.

    Parameters: tmp_path - home folder; key - agent launcher name.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, key={key}")
    arguments = open_terminal(tmp_path, f"{key} -m 'fix it'")
    assert arguments[1:3] == ["--class", f"kitty-agent-{key}"]
    data = tmp_path / ".local" / "share"
    icon = data / "phrase-automation" / "agent-icons" / f"{key}.svg"
    entry = data / "applications" / f"phrase-automation-agent-{key}.desktop"
    ElementTree.parse(icon)
    assert icon.read_text(encoding="utf-8") == agent_window_icons.build_agent_icon_svg(key)
    expected = agent_window_icons.build_desktop_entry(key, icon)
    assert entry.read_text(encoding="utf-8") == expected
    print("None")


def test_resumed_sessions_get_their_agent_icon(tmp_path):
    """Look up the agent of a stored Agent Command Center session.

    Parameters: tmp_path - home folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    registry = tmp_path / "state" / "sessions" / "registry.json"
    registry.parent.mkdir(parents=True)
    sessions = {
        "one": {"kind": "claude"},
        "two": {"kind": "other", "launch_command": ["/opt/codex", "resume"]},
        "three": {"kind": "opencode"},
    }
    registry.write_text(json.dumps({"sessions": sessions}), encoding="utf-8")
    state = str(tmp_path / "state")
    for command, expected in (
        ("acc n one", "kitty-agent-cca"),
        ("agent-command-center sessions attach two", "kitty-agent-ca"),
        ("acc n three", None),
        ("acc n missing", None),
    ):
        arguments = open_terminal(tmp_path, command, ACC_TRACKER_STATE_DIR=state)
        actual = arguments[2] if arguments[1] == "--class" else None
        assert actual == expected, command
    print("None")


def test_a_missing_kitty_is_reported(tmp_path):
    """Fail when no terminal could be opened.

    Parameters: tmp_path - test directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    result = launch("single", tmp_path, "--command", "ls", "--cwd", str(tmp_path), PATH=str(tmp_path))
    assert result.returncode == 1
    assert "could not start kitty" in result.stderr
    print("None")


def test_every_default_launcher_is_built():
    """Match the launcher files in default.json with the build's output.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    project = Path(__file__).resolve().parents[1]
    config = json.loads((project / "default.json").read_text(encoding="utf-8"))
    overlays = [item for item in config["bindings"] if item.get("action") == "command_overlay"]
    names = [item["script"] for item in overlays]
    assert sorted(names) == [f"dist/kitty-{mode}-launcher" for mode in ("multi", "single", "split")]
    folder = tool("kitty-launcher").parent
    for name in names:
        assert re.fullmatch(r"dist/[\w-]+", name)
        assert os.access(folder / Path(name).name, os.X_OK)
    print("None")


def test_directory_hotkeys_resolve_the_same_folder(tmp_path, monkeypatch):
    """Resolve the argument, the variable and the home folder in Python too.

    Parameters: tmp_path - test directory; monkeypatch - environment override.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={object.__repr__(monkeypatch)}")
    monkeypatch.setattr(launcher_common, "_active_window_cwd", lambda logger=None: None)
    monkeypatch.setenv("HOME", str(tmp_path))
    folder = tmp_path / "work"
    folder.mkdir()
    monkeypatch.setenv("KBW_KITTY_CWD", "$HOME/work")
    assert launcher_common.resolve_target_cwd("~") == str(tmp_path)
    assert launcher_common.resolve_target_cwd(None) == str(folder)
    monkeypatch.delenv("KBW_KITTY_CWD")
    assert launcher_common.resolve_target_cwd(None) == str(tmp_path)
    print("None")
