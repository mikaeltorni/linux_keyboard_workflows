"""Shortcuts created for projects that the configuration does not name."""

import json

import pytest

from src.hotkey.config_loader import HotkeyConfigLoader
from src.shortcut_tool import sequence_conflicts, suggest_sequence


def discover(root, bindings=(), root_sequence="w"):
    """Load shortcuts for a synthetic projects folder.

    Parameters: root - projects folder; bindings - configured shortcuts; root_sequence - its own keys.
    Returns: sequence, folder name and description of every shortcut.
    """
    print(f"root={root} bindings={bindings} root_sequence={root_sequence}")
    config = root.parent / "config.json"
    config.write_text(json.dumps({"bindings": list(bindings)}), encoding="utf-8")
    loaded = HotkeyConfigLoader(projects_root=root, root_sequence=root_sequence).load(str(config))
    result = [(item.sequence, item.project_name, item.description) for item in loaded.bindings]
    print(result)
    return result


@pytest.fixture
def root(tmp_path):
    """Create two projects, a hidden folder and a file.

    Parameters: tmp_path - isolated files. Returns: the projects folder.
    """
    print(f"tmp_path={tmp_path}")
    result = tmp_path / "projects"
    for name in ("my_project", "Another-project", ".hidden"):
        (result / name).mkdir(parents=True)
    (result / "readme.txt").touch()
    print(result)
    return result


def test_each_visible_folder_gets_a_shortcut(root):
    """The projects folder comes first, then projects by name without regard to case.

    Parameters: root - projects folder. Returns: None.
    """
    print(f"root={root}")
    projects = [("ap", "Another-project", "Open Another Project project"),
                ("mp", "my_project", "Open My Project project")]
    assert discover(root, root_sequence="W") == [("w", "projects", "Open projects directory"), *projects]
    assert discover(root, root_sequence="") == projects
    print(None)


def test_configured_folders_and_keys_are_respected(root):
    """A configured folder is not repeated and its keys are not reused.

    Parameters: root - projects folder. Returns: None.
    """
    print(f"root={root}")
    configured = [{"sequence": "wm", "action": "change_directory", "path": str(root / "my_project")},
                  {"sequence": "ap", "action": "type_command", "command": "x"}]
    assert discover(root, configured) == [
        ("wm", None, "wm"), ("ap", None, "ap"), ("an", "Another-project", "Open Another Project project")]
    print(None)


def test_missing_projects_folder_is_reported(tmp_path, capsys):
    """Configured shortcuts still load when the projects folder is gone.

    Parameters: tmp_path - isolated files; capsys - captured output. Returns: None.
    """
    print(f"tmp_path={tmp_path} capsys={capsys}")
    assert discover(tmp_path / "gone") == []
    assert f"Projects root {tmp_path / 'gone'} does not exist" in capsys.readouterr().out
    print(None)


@pytest.mark.parametrize("name, reserved, expected", [
    ("my_project_v2", [], "mpv"), ("MyProject", [], "my"), ("a", [], "a"), ("....", [], None),
    ("my_project", ["mp"], "my"), ("my_project", ["mp", "my"], None), ("ab", ["abc"], "ab2"), ("ab", ["a"], None),
    ("x-tool", ["xtool", "xt9"], "xt2"), ("x-tool", ["xt1"], "xto"),
])
def test_suggested_keys(name, reserved, expected):
    """Initials come first, then longer prefixes; keys that block each other are never offered.

    Parameters: name - folder; reserved - keys in use; expected - suggestion. Returns: None.
    """
    print(f"name={name} reserved={reserved} expected={expected}")
    assert suggest_sequence(name, reserved) == expected
    print(None)


@pytest.mark.parametrize("keys, reserved, expected", [
    ("ab", {"ab"}, True), ("a", {"ab"}, True), ("abc", {"ab"}, True), ("xy", {"ab"}, False)])
def test_conflicting_keys(keys, reserved, expected):
    """Equal keys and prefixes in either direction conflict.

    Parameters: keys - new keys; reserved - keys in use; expected - answer. Returns: None.
    """
    print(f"keys={keys} reserved={reserved} expected={expected}")
    assert sequence_conflicts(keys, reserved) is expected
    print(None)
