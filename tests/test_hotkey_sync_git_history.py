"""Git-history checks for per-binding default.json sync commits."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SYNC_BASE = "b240f75"


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _linux_bindings(config_data: dict) -> dict[str, str]:
    return {
        item["project_name"]: item["sequence"]
        for item in config_data["bindings"]
        if item.get("group") == "LINUX_INSTALLATION_SCRIPTS"
        and item.get("action") == "change_directory"
        and item.get("project_name")
    }


def _sync_commits() -> list[str]:
    lines = _git(
        "log", "--reverse", "--format=%H", f"{SYNC_BASE}..HEAD", "--", "default.json"
    ).splitlines()
    return [line for line in lines if line]


def test_default_json_sync_uses_additions_then_per_binding_commits() -> None:
    """First commit adds projects; follow-ups rename one binding each in default.json."""
    commits = _sync_commits()
    # Later master changes may append additional legitimate default.json sync
    # commits; the contract below validates the original twelve-step sequence.
    assert len(commits) >= 12

    first = json.loads(_git("show", f"{commits[0]}:default.json"))
    first_bindings = _linux_bindings(first)
    assert len(first_bindings) == 21
    assert first_bindings["linux_luks_configuration"] == "culk"
    assert first_bindings["linux_lmstudio_local_agents"] == "lma"
    assert first_bindings["linux_whisper_speech_to_text"] == "lst"
    assert first_bindings["claude_code_status_bar"] == "cl"

    second = _linux_bindings(json.loads(_git("show", f"{commits[1]}:default.json")))
    assert second["claude_code_status_bar"] == "clsb"
    assert second["linux_lmstudio_local_agents"] == "lma"

    third = _linux_bindings(json.loads(_git("show", f"{commits[2]}:default.json")))
    assert third["linux_lmstudio_local_agents"] == "cla"
    assert third["linux_whisper_speech_to_text"] == "lst"

    fourth = _linux_bindings(json.loads(_git("show", f"{commits[3]}:default.json")))
    assert fourth["linux_whisper_speech_to_text"] == "cwhs"
    assert fourth["linux_lmstudio_local_agents"] == "cla"
    assert fourth["claude_code_status_bar"] == "clsb"
    assert fourth["linux_luks_configuration"] == "culk"

    fifth = _linux_bindings(json.loads(_git("show", f"{commits[4]}:default.json")))
    assert len(fifth) == 22
    assert fifth["linux_taskbar_agentic_coding_cli_status_bar"] == "casb"
    assert fifth["linux_whisper_speech_to_text"] == "cwhs"
    assert fifth["linux_lmstudio_local_agents"] == "cla"
    assert fifth["claude_code_status_bar"] == "clsb"
    assert fifth["linux_luks_configuration"] == "culk"

    sixth = _linux_bindings(json.loads(_git("show", f"{commits[5]}:default.json")))
    assert len(sixth) == 23
    assert sixth["linux_monitor_window_hotkeys"] == "cmwh"

    seventh = _linux_bindings(json.loads(_git("show", f"{commits[7]}:default.json")))
    assert "programming_prompts" not in seventh

    tenth = _linux_bindings(json.loads(_git("show", f"{commits[10]}:default.json")))
    assert "linux_luks_configuration" not in tenth

    last = _linux_bindings(json.loads(_git("show", f"{commits[11]}:default.json")))
    assert len(last) == 23
    assert last["linux_luks_configuration"] == "culk"
    assert last["programming_prompts"] == "pp"
    assert last["linux_monitor_window_hotkeys"] == "cwmh"
