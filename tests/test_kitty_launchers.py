"""Tests for the kitty launcher scripts (single and per-subfolder multi).

The scripts are exercised through their importable plan/launch helpers and via
their ``--dry-run`` CLI mode so no real kitty windows are opened.
"""

import json
import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import kitty_multi_launcher  # noqa: E402
import kitty_split_launcher  # noqa: E402
import kitty_single_launcher  # noqa: E402
import launcher_common  # noqa: E402
from src.command_variable_expander import CommandVariableExpander  # noqa: E402
from src.hotkey_binding import HotkeyBinding  # noqa: E402

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _make_repo(path):
    """Create ``path`` as a git-repository project (a directory with ``.git``).

    The launchers only fan out into subfolders that contain a ``.git`` entry, so
    tests must mark each project directory as a repository.
    """
    path.mkdir()
    (path / ".git").mkdir()
    return path


def _make_real_repo(path):
    """Create an actual Git worktree so status-based filtering can be tested."""
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    return path


def test_single_plan_targets_resolved_cwd(tmp_path):
    plans = kitty_single_launcher.build_launch_plans("ls", str(tmp_path))
    assert plans == [{"cwd": str(tmp_path), "command": "ls"}]


def test_multi_plan_creates_one_launch_per_subfolder(tmp_path):
    for name in ("project1", "project2", "project3"):
        _make_repo(tmp_path / name)
    (tmp_path / ".hidden").mkdir()
    (tmp_path / "file.txt").write_text("x")
    plans = kitty_multi_launcher.build_launch_plans("ls", str(tmp_path))
    assert sorted(p["cwd"] for p in plans) == [
        str(tmp_path / "project1"),
        str(tmp_path / "project2"),
        str(tmp_path / "project3"),
    ]
    assert all(p["command"] == "ls" for p in plans)


def test_multi_plan_without_subfolders_falls_back_to_cwd(tmp_path):
    plans = kitty_multi_launcher.build_launch_plans("ls", str(tmp_path))
    assert plans == [{"cwd": str(tmp_path), "command": "ls"}]


def test_multi_plan_only_targets_git_repositories(tmp_path):
    _make_repo(tmp_path / "repo1")
    _make_repo(tmp_path / "repo2")
    (tmp_path / "not_a_repo").mkdir()
    (tmp_path / "shared_assets").mkdir()

    plans = kitty_multi_launcher.build_launch_plans("ls", str(tmp_path))

    assert sorted(p["cwd"] for p in plans) == [
        str(tmp_path / "repo1"),
        str(tmp_path / "repo2"),
    ]


def test_multi_plan_treats_dot_git_file_as_repository(tmp_path):
    worktree = tmp_path / "linked_worktree"
    worktree.mkdir()
    (worktree / ".git").write_text("gitdir: /elsewhere/.git/worktrees/linked")

    plans = kitty_multi_launcher.build_launch_plans("ls", str(tmp_path))

    assert plans == [{"cwd": str(worktree), "command": "ls"}]


def test_multi_plan_without_git_subfolders_falls_back_to_cwd(tmp_path):
    (tmp_path / "grouping_folder").mkdir()

    plans = kitty_multi_launcher.build_launch_plans("ls", str(tmp_path))

    assert plans == [{"cwd": str(tmp_path), "command": "ls"}]


@pytest.mark.parametrize("command", ["cac", "ccc", "clac", "qac"])
def test_multi_commit_commands_skip_clean_git_repositories(tmp_path, command):
    """Configured commit commands must only open windows for dirty projects."""
    clean_repo = _make_real_repo(tmp_path / "clean_repo")
    dirty_repo = _make_real_repo(tmp_path / "dirty_repo")
    (dirty_repo / "untracked.txt").write_text("change", encoding="utf-8")

    plans = kitty_multi_launcher.build_launch_plans(
        command,
        str(tmp_path),
        skip_clean_git_for_commands={"cac", "ccc", "clac", "qac"},
    )

    assert plans == [{"cwd": str(dirty_repo), "command": command}]
    assert all(plan["cwd"] != str(clean_repo) for plan in plans)


def test_multi_non_commit_command_still_targets_clean_repositories(tmp_path):
    """Clean-tree filtering is scoped to commands selected by the user."""
    clean_repo = _make_real_repo(tmp_path / "clean_repo")

    plans = kitty_multi_launcher.build_launch_plans(
        "pytest",
        str(tmp_path),
        skip_clean_git_for_commands={"custom-commit"},
    )

    assert plans == [{"cwd": str(clean_repo), "command": "pytest"}]


def test_multi_custom_commit_command_uses_configured_name(tmp_path):
    """A user-defined command name should activate clean-tree filtering."""
    _make_real_repo(tmp_path / "clean_repo")

    plans = kitty_multi_launcher.build_launch_plans(
        "/opt/tools/custom-commit --all",
        str(tmp_path),
        skip_clean_git_for_commands={"custom-commit"},
    )

    assert plans == []


def test_multi_commit_command_checks_direct_repository_cwd(tmp_path):
    """A clean user-selected repository cwd should not open a fallback window."""
    repo = _make_real_repo(tmp_path / "repo")

    plans = kitty_multi_launcher.build_launch_plans(
        "cac",
        str(repo),
        skip_clean_git_for_commands={"cac"},
    )

    assert plans == []


def test_multi_git_status_failure_keeps_project_plan(tmp_path, monkeypatch):
    """A failed status probe must not silently suppress a repository window."""
    repo = _make_repo(tmp_path / "repo")
    monkeypatch.setattr(
        launcher_common.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 128, "", "failed"),
    )

    plans = kitty_multi_launcher.build_launch_plans(
        "custom-commit",
        str(tmp_path),
        skip_clean_git_for_commands={"custom-commit"},
    )

    assert plans == [{"cwd": str(repo), "command": "custom-commit"}]


def test_split_plan_only_targets_git_repositories(tmp_path):
    _make_repo(tmp_path / "repo1")
    _make_repo(tmp_path / "repo2")
    (tmp_path / "not_a_repo").mkdir()

    plans = kitty_split_launcher.build_launch_plans("scan", str(tmp_path))

    assert sorted(p["cwd"] for p in plans) == [
        str(tmp_path / "repo1"),
        str(tmp_path / "repo2"),
    ]


def test_multi_plan_excludes_projects_after_double_dash(tmp_path):
    for name in ("assistant", "phrase_automation", "status_monitor"):
        _make_repo(tmp_path / name)

    plans = kitty_multi_launcher.build_launch_plans(
        "claude --dangerously-skip-permissions -- phrase_automation status_monitor",
        str(tmp_path),
    )

    assert plans == [
        {
            "cwd": str(tmp_path / "assistant"),
            "command": "claude --dangerously-skip-permissions",
        }
    ]


def test_multi_plan_exclusion_works_for_ca_and_cca_variables(tmp_path):
    for name in ("assistant", "phrase_automation"):
        _make_repo(tmp_path / name)

    expander = CommandVariableExpander(
        bindings=[
            HotkeyBinding(
                sequence="ca",
                action="type_command",
                description="Claude Code",
                command="claude",
            ),
            HotkeyBinding(
                sequence="cca",
                action="type_command",
                description="Claude Code autonomous",
                command="claude --dangerously-skip-permissions",
            ),
        ]
    )

    for variable, expected_command in (
        ("§ca", "claude"),
        ("§cca", "claude --dangerously-skip-permissions"),
    ):
        expanded = expander.expand(f"{variable} -- phrase_automation")
        plans = kitty_multi_launcher.build_launch_plans(expanded, str(tmp_path))
        assert plans == [
            {
                "cwd": str(tmp_path / "assistant"),
                "command": expected_command,
            }
        ]


def test_multi_plan_accepts_compact_project_exclusion(tmp_path):
    for name in ("assistant", "phrase_automation"):
        _make_repo(tmp_path / name)

    plans = kitty_multi_launcher.build_launch_plans(
        "claude --dangerously-skip-permissions --phrase_automation",
        str(tmp_path),
    )

    assert plans == [
        {
            "cwd": str(tmp_path / "assistant"),
            "command": "claude --dangerously-skip-permissions",
        }
    ]


def test_compact_exclusion_does_not_consume_regular_command_flags(tmp_path):
    _make_repo(tmp_path / "assistant")

    plans = kitty_multi_launcher.build_launch_plans(
        "claude --continue",
        str(tmp_path),
    )

    assert plans == [
        {"cwd": str(tmp_path / "assistant"), "command": "claude --continue"}
    ]


def test_compact_exclusion_preserves_shell_operators(tmp_path):
    for name in ("assistant", "phrase_automation"):
        _make_repo(tmp_path / name)

    plans = kitty_multi_launcher.build_launch_plans(
        "claude && git status --phrase_automation",
        str(tmp_path),
    )

    assert plans == [
        {
            "cwd": str(tmp_path / "assistant"),
            "command": "claude && git status",
        }
    ]


def test_multi_plan_can_exclude_every_project(tmp_path):
    _make_repo(tmp_path / "phrase_automation")

    plans = kitty_multi_launcher.build_launch_plans(
        "claude -- phrase_automation",
        str(tmp_path),
    )

    assert plans == []


def test_split_plan_prefixes_first_half_with_cca_and_second_half_with_ca(tmp_path):
    for name in ("project1", "project2", "project3", "project4"):
        _make_repo(tmp_path / name)

    plans = kitty_split_launcher.build_launch_plans(
        "-l -c scan the structure of the project",
        str(tmp_path),
    )

    assert plans == [
        {
            "cwd": str(tmp_path / "project1"),
            "command": "cca -l -c scan the structure of the project",
        },
        {
            "cwd": str(tmp_path / "project2"),
            "command": "cca -l -c scan the structure of the project",
        },
        {
            "cwd": str(tmp_path / "project3"),
            "command": "ca -l -c scan the structure of the project",
        },
        {
            "cwd": str(tmp_path / "project4"),
            "command": "ca -l -c scan the structure of the project",
        },
    ]


def test_launcher_succeeds_when_exclusions_remove_every_plan(tmp_path):
    _make_repo(tmp_path / "phrase_automation")
    result = _run_cli(
        "kitty_multi_launcher.py",
        [
            "--command",
            "claude -- phrase_automation",
            "--cwd",
            str(tmp_path),
        ],
    )
    assert result.returncode == 0, result.stderr


def test_resolve_target_cwd_prefers_explicit_argument(tmp_path, monkeypatch):
    monkeypatch.setenv("PHRASE_AUTOMATION_KITTY_CWD", "/elsewhere")
    assert launcher_common.resolve_target_cwd(str(tmp_path)) == str(tmp_path)


def test_resolve_target_cwd_uses_env_override(tmp_path, monkeypatch):
    monkeypatch.setenv("PHRASE_AUTOMATION_KITTY_CWD", str(tmp_path))
    assert launcher_common.resolve_target_cwd(None) == str(tmp_path)


def test_resolve_target_cwd_expands_user_environment_variables(tmp_path, monkeypatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    monkeypatch.setenv("HOME", str(tmp_path))

    assert launcher_common.resolve_target_cwd("$HOME/projects") == str(projects)


def test_resolve_target_cwd_falls_back_to_home(monkeypatch):
    monkeypatch.delenv("PHRASE_AUTOMATION_KITTY_CWD", raising=False)
    monkeypatch.setattr(launcher_common, "_active_window_cwd", lambda logger=None: None)
    assert launcher_common.resolve_target_cwd(None) == os.path.expanduser("~")


def _run_cli(script, args):
    return subprocess.run(
        [sys.executable, os.path.join(PROJECT_ROOT, "scripts", script), *args],
        capture_output=True,
        text=True,
        cwd=PROJECT_ROOT,
        timeout=30,
    )


def test_single_cli_dry_run_emits_plan_json(tmp_path):
    result = _run_cli("kitty_single_launcher.py", ["--command", "ls", "--cwd", str(tmp_path), "--dry-run"])
    assert result.returncode == 0, result.stderr
    plans = json.loads(result.stdout)
    assert plans == [{"cwd": str(tmp_path), "command": "ls"}]


def test_multi_cli_dry_run_emits_plan_json(tmp_path):
    _make_repo(tmp_path / "a")
    _make_repo(tmp_path / "b")
    result = _run_cli("kitty_multi_launcher.py", ["--command", "ls", "--cwd", str(tmp_path), "--dry-run"])
    assert result.returncode == 0, result.stderr
    plans = json.loads(result.stdout)
    assert len(plans) == 2


def test_multi_cli_dry_run_applies_project_exclusions(tmp_path):
    _make_repo(tmp_path / "assistant")
    _make_repo(tmp_path / "phrase_automation")
    result = _run_cli(
        "kitty_multi_launcher.py",
        [
            "--command",
            "claude -- phrase_automation",
            "--cwd",
            str(tmp_path),
            "--dry-run",
        ],
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [
        {"cwd": str(tmp_path / "assistant"), "command": "claude"}
    ]


def test_multi_cli_dry_run_emits_no_plan_for_clean_commit_repositories(tmp_path):
    _make_real_repo(tmp_path / "clean_repo")
    result = _run_cli(
        "kitty_multi_launcher.py",
        [
            "--command",
            "custom-commit",
            "--cwd",
            str(tmp_path),
            "--skip-clean-git-command",
            "custom-commit",
            "--dry-run",
        ],
    )

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == []


def test_cli_requires_command(tmp_path):
    result = _run_cli("kitty_single_launcher.py", ["--cwd", str(tmp_path), "--dry-run"])
    assert result.returncode != 0


def test_build_kitty_argv_keeps_interactive_shell_after_command():
    """The window must drop into a live shell after the command so § hotkeys
    (and any further typing) keep working inside the spawned terminal."""
    argv = launcher_common.build_kitty_argv("/tmp/x", "ls -la")
    assert argv[0] == "kitty"
    assert "--detach" in argv
    assert "--hold" not in argv  # a dead held window cannot accept input
    assert "/tmp/x" in argv
    assert argv[-1] == "ls -la; exec bash"


def test_build_kitty_argv_can_set_unique_instance_without_changing_class():
    argv = launcher_common.build_kitty_argv(
        "/tmp/x",
        "ls",
        window_name="phrase-automation-123-0",
    )
    assert argv[argv.index("--class") + 1] == "kitty"
    assert argv[argv.index("--name") + 1] == "phrase-automation-123-0"


def test_build_kitty_argv_uses_provider_class_for_agent_commands(
    tmp_path, monkeypatch
):
    """Agent launches get a per-provider WM_CLASS so the dock shows its icon."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))

    argv = launcher_common.build_kitty_argv(
        "/tmp/x",
        "cca -m 'fix the bug'",
        window_name="phrase-automation-123-0",
    )

    assert argv[argv.index("--class") + 1] == "kitty-agent-cca"
    assert argv[argv.index("--name") + 1] == "phrase-automation-123-0"
    entry = tmp_path / "applications" / "phrase-automation-agent-cca.desktop"
    assert "StartupWMClass=kitty-agent-cca" in entry.read_text(encoding="utf-8")


def test_build_kitty_argv_sets_provider_class_without_window_name(
    tmp_path, monkeypatch
):
    """The provider class applies even when no instance name is requested."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))

    argv = launcher_common.build_kitty_argv("/tmp/x", "ca")

    assert argv[argv.index("--class") + 1] == "kitty-agent-ca"
    assert "--name" not in argv


def test_build_kitty_argv_keeps_plain_class_for_non_agents(tmp_path, monkeypatch):
    """Ordinary shell commands keep kitty's shared class and icon."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))

    argv = launcher_common.build_kitty_argv("/tmp/x", "ls -la")

    assert "--class" not in argv
    assert not (tmp_path / "applications").exists()


def test_parse_primary_monitor_geometry_with_offset_layout():
    output = """\
Screen 0: current 6000 x 5363
DP-0 connected 3840x2160+0+0 (normal)
DP-4 connected primary 3840x2160+0+2160 (normal)
HDMI-0 connected 2160x3840+3840+1342 right (normal)
"""
    assert launcher_common._parse_primary_monitor_geometry(output) == (
        0,
        2160,
        3840,
        2160,
    )


def test_place_windows_on_primary_monitor_moves_every_mapped_window(monkeypatch):
    window_names = ["phrase-automation-a", "phrase-automation-b"]
    monkeypatch.setattr(
        launcher_common,
        "_find_windows_by_instance",
        lambda pending: {
            name: 100 + index
            for index, name in enumerate(window_names)
            if name in pending
        },
    )
    moves = []
    monkeypatch.setattr(
        launcher_common,
        "_request_window_move",
        lambda window_id, x, y: moves.append((window_id, x, y)) or True,
    )

    placed = launcher_common.place_windows_on_primary_monitor(
        window_names,
        (1000, 2000, 3840, 2160),
        logging.getLogger("test-kitty-placement"),
        timeout=0.1,
    )

    assert placed is True
    assert moves == [(100, 1048, 2048), (101, 1064, 2064)]


def test_multi_launcher_enables_primary_monitor_placement(monkeypatch):
    call = {}

    def fake_run_launcher(name, build_launch_plans, argv=None, **kwargs):
        call.update(name=name, build_launch_plans=build_launch_plans, kwargs=kwargs)
        return 0

    monkeypatch.setattr(launcher_common, "run_launcher", fake_run_launcher)

    assert kitty_multi_launcher.main() == 0
    assert call["name"] == "kitty_multi_launcher"
    assert call["build_launch_plans"] is kitty_multi_launcher.build_launch_plans
    assert call["kwargs"]["place_on_primary"] is True


def test_installer_declares_x11_monitor_placement_dependencies():
    installer = Path("install.sh").read_text(encoding="utf-8")
    assert "x11-utils" in installer
    assert "x11-xserver-utils" in installer


def test_primary_geometry_query_avoids_hardware_enumeration(monkeypatch):
    calls = []

    def run(argv, **_kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, "DP-1 connected primary 1920x1080-1920+0 (normal)")

    monkeypatch.setattr(launcher_common.subprocess, "run", run)
    assert launcher_common.get_primary_monitor_geometry() == (-1920, 0, 1920, 1080)
    assert calls == [["xrandr", "--current", "--query"]]
