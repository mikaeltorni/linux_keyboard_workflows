"""Verify LINUX_INSTALLATION_SCRIPTS bindings match the master manifest."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

from src.sequence_generator import SequenceGenerator

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_JSON = ROOT / "default.json"
_MANIFEST_TAIL = Path("installation_scripts") / "scripts" / "repository_manifest.sh"
# The sibling checkout sits next to this repo in the projects folder. When the
# suite runs from a git worktree (``projects/worktrees/<repo>-wt-<task>``) the
# sibling is higher in the tree, so the usual checkout and project/task
# worktree layouts are both probed before skipping.
MANIFEST_CANDIDATES = (
    ROOT.parent / _MANIFEST_TAIL,
    ROOT.parent.parent / _MANIFEST_TAIL,
    ROOT.parent.parent.parent / _MANIFEST_TAIL,
)
MANIFEST = next(
    (path for path in MANIFEST_CANDIDATES if path.is_file()), MANIFEST_CANDIDATES[0]
)


def _clone_repos() -> list[str]:
    if not MANIFEST.is_file():
        pytest.skip(f"installation_scripts checkout not found: {MANIFEST}")
    text = MANIFEST.read_text(encoding="utf-8")
    block = text.split("declare -ar CLONE_REPOS=(")[1].split(")")[0]
    repos = re.findall(r'"([^"]+)"', block)
    renamed = {"agent_command_center": "linux_agent_command_center",
               "claude_code_status_bar": "linux_coding_agents_status_bar"}
    return [renamed.get(repo, repo) for repo in repos] + ["installation_scripts"]


def _linux_bindings() -> dict[str, dict]:
    data = json.loads(DEFAULT_JSON.read_text(encoding="utf-8"))
    return {
        item["project_name"]: item
        for item in data["bindings"]
        if item.get("group") == "LINUX_INSTALLATION_SCRIPTS"
        and item.get("action") == "change_directory"
        and item.get("project_name")
    }


def test_linux_luks_configuration_binding() -> None:
    binding = _linux_bindings()["linux_luks_configuration"]
    assert binding["sequence"] == "culk"
    assert binding["path"] == "~/projects/linux_luks_configuration"


def test_local_codex_fork_binding() -> None:
    binding = _linux_bindings()["codex"]
    assert binding["sequence"] == "cx"
    assert binding["path"] == "~/projects/codex"


def test_linux_taskbar_window_count_binding() -> None:
    binding = _linux_bindings()["linux_taskbar_window_count"]
    assert binding["sequence"] == "ctwc"
    assert binding["path"] == "~/projects/linux_taskbar_window_count"


def test_linux_task_workspaces_binding() -> None:
    """The new local workspace repository has a unique Nordic-friendly sequence."""
    binding = _linux_bindings()["linux_task_workspaces"]
    assert binding["sequence"] == "ctws"
    assert binding["path"] == "~/projects/linux_task_workspaces"
    others = {b["sequence"] for name, b in _linux_bindings().items()
              if name != "linux_task_workspaces"}
    assert not SequenceGenerator().has_prefix_conflict("ctws", others)


def test_claude_code_status_bar_binding() -> None:
    binding = _linux_bindings()["linux_coding_agents_status_bar"]
    assert binding["sequence"] == "clsb"
    assert binding["path"] == "~/projects/linux_coding_agents_status_bar"


def test_linux_lmstudio_local_agents_binding() -> None:
    binding = _linux_bindings()["linux_lmstudio_local_agents"]
    assert binding["sequence"] == "cla"
    assert binding["path"] == "~/projects/linux_lmstudio_local_agents"


def test_all_manifest_repos_are_bound_with_c_sequences() -> None:
    repos = _clone_repos()
    bindings = _linux_bindings()
    assert set(bindings) == set(repos)
    for repo in repos:
        binding = bindings[repo]
        assert binding["path"] == f"~/projects/{repo}"
        if repo != "programming_prompts":
            assert binding["sequence"].startswith("c"), repo
    sequences = {binding["sequence"] for binding in bindings.values()}
    generator = SequenceGenerator()
    for sequence in sequences:
        reserved = sequences - {sequence}
        assert not generator.has_prefix_conflict(sequence, reserved)
