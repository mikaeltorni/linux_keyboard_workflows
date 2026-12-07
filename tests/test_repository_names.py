"""Verify canonical default shortcuts and reuse of existing checkout directories."""

import json
from pathlib import Path

from src.hotkey.config_loader import HotkeyConfigLoader


def test_linked_owner_bindings_follow_renamed_checkouts(tmp_path, monkeypatch):
    """Keep canonical shortcut names while opening available old checkouts.

    Parameters: tmp_path - isolated home directory; monkeypatch - environment fixture.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}")
    monkeypatch.setenv("HOME", str(tmp_path))
    owner = "linux_agent_command_center"
    former = "agent_command_center"
    settings = Path(__file__).resolve().parents[1] / "default.json"
    config = json.loads(settings.read_text(encoding="utf-8"))
    binding = next(item for item in config["bindings"] if item.get("sequence") == "cac")
    assert binding["project_name"] == owner
    assert binding["path"] == f"~/projects/{owner}"
    projects = tmp_path / "projects"
    (projects / former).mkdir(parents=True)
    loader = HotkeyConfigLoader(projects_root=projects)
    first = next(item for item in loader.load(str(settings)).bindings if item.sequence == "cac")
    assert first.path == f"~/projects/{former}"
    (projects / owner).mkdir()
    renamed = next(item for item in loader.load(str(settings)).bindings if item.sequence == "cac")
    assert renamed.path == f"~/projects/{owner}"
    print(None)
