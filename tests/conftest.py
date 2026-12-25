"""Shared pytest fixtures for phrase automation tests."""

from __future__ import annotations

import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from tests import github_stub

from src.notes.primary_monitor import (
    PRIMARY_MONITOR_ENV,
    reset_primary_monitor_cache,
)

#: Executables that open a desktop window and must never be spawned by the suite.
GUI_EDITOR_BINARIES = frozenset(
    {
        "code",
        "code-insiders",
        "codium",
        "cursor",
        "gedit",
        "gnome-text-editor",
    }
)

#: Commands that move, resize, focus, or type into real windows on the
#: operator's desktop. Window placement now has a default (the main monitor),
#: so far more code paths reach the placement calls; a test that spawns these
#: for real would drag the user's focused window to another monitor mid-run.
#: Read-only probes (``xdotool get_desktop``/``search``) stay allowed, and
#: injected ``run``/``which`` doubles never reach this boundary at all, so a
#: hit here always means a missing double.
DESKTOP_WINDOW_MUTATIONS: dict[str, frozenset[str]] = {
    "xdotool": frozenset(
        {
            "windowactivate",
            "windowmove",
            "windowsize",
            "windowminimize",
            "windowraise",
            "set_desktop",
            "set_desktop_for_window",
            "key",
            "type",
            "click",
        }
    ),
    "wmctrl": frozenset({"-r", "-a", "-t", "-b", "-e"}),
    # Every MonitorWindowHotkeys method acts on the focused window.
    "gdbus": frozenset({"call"}),
}


def _reject_gui_editor(argv) -> None:
    """Reject real editors, display probes and desktop mutations.

    Args:
        argv: Argument sequence (or shell string) handed to ``subprocess``.

    Raises:
        AssertionError: When the command could disturb the operator's desktop.
    """
    first = argv[0] if isinstance(argv, (list, tuple)) and argv else argv
    if not isinstance(first, (str, os.PathLike)):
        return
    name = os.path.basename(str(first))
    if name == "xrandr":
        raise AssertionError(
            f"test tried to run a real desktop probe (argv={argv!r}); "
            "inject a monitor runner or use the deterministic geometry fixture"
        )
    if name in GUI_EDITOR_BINARIES:
        raise AssertionError(
            f"test tried to launch the GUI editor {name!r} (argv={argv!r}); "
            "inject a launch_editor/run double instead of spawning the real CLI"
        )
    if name == "tmux" and isinstance(argv, (list, tuple)):
        joined = " ".join(str(part) for part in argv)
        if "respawn-window" in joined and "phrase_automation:app" in joined:
            if "phrase_automation_test" not in joined:
                raise AssertionError(
                    f"test tried to respawn the live interceptor (argv={argv!r}); "
                    "that recreates uinput and starts the NVIDIA DFP lag loop"
                )
    mutations = DESKTOP_WINDOW_MUTATIONS.get(name)
    if mutations and isinstance(argv, (list, tuple)):
        used = {str(part) for part in argv[1:]}
        if used & mutations:
            raise AssertionError(
                f"test tried to run the window mutation {name!r} (argv={argv!r}); "
                "inject a run/which double instead of moving the operator's windows"
            )


@pytest.fixture(autouse=True)
def block_gui_editor_launches(monkeypatch):
    """Fail loudly instead of opening a real editor window during the suite.

    A stubbed executable lookup once resolved ``xdotool`` to the VS Code CLI, so
    the suite ran ``code get_desktop`` and left a phantom untitled tab that VS
    Code restored on every later start. Non-visual tests must stay silent, so
    intercept the spawn boundary and turn any windowed-editor launch into a test
    failure while every other subprocess passes through untouched.
    """
    real_run = subprocess.run
    real_popen = subprocess.Popen

    def _run(argv, *args, **kwargs):
        _reject_gui_editor(argv)
        return real_run(argv, *args, **kwargs)

    class _GuardedPopen(real_popen):
        def __init__(self, argv, *args, **kwargs):
            _reject_gui_editor(argv)
            super().__init__(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", _run)
    monkeypatch.setattr(subprocess, "Popen", _GuardedPopen)


class _FakeUInput:
    """Stand-in for ``evdev.UInput`` that never opens ``/dev/uinput``.

    Creating a real ``section-interceptor`` node hotplugs into Xorg and starts
    mutter's NVIDIA RandR DFP probe loop (~12 Hz), which drops mouse events.
    """

    def __init__(self, *args, **kwargs):
        self.capabilities_arg = args[0] if args else None
        self.name = kwargs.get("name", "")
        self.device = type("Dev", (), {"path": "/dev/input/event-fake-uinput"})()
        self.fd = -1

    def close(self):
        return None

    def write(self, *args, **kwargs):
        return None

    def syn(self):
        return None


@pytest.fixture(autouse=True)
def block_real_uinput(monkeypatch):
    """Fail closed: the suite must not create production uinput devices."""
    monkeypatch.setattr("src.interceptor.UInput", _FakeUInput)
    monkeypatch.setattr("src.keystroke_emitter.UInput", _FakeUInput)


@pytest.fixture(autouse=True)
def block_desktop_overlays(monkeypatch):
    """Keep test helpers off the operator's desktop and taskbar.

    A builder under test otherwise starts the real jobs indicator, which shows
    up beside the running app's own. Overlay tests opt in by removing the variable.

    Parameters: monkeypatch - sets the overlay switch for one test.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    monkeypatch.setenv("KBW_DISABLE_OVERLAY", "1")
    print(None)


@pytest.fixture(autouse=True)
def isolate_phrase_automation_state(monkeypatch, tmp_path):
    """Keep tests independent from installed feature and notes settings."""
    monkeypatch.setenv(
        "KBW_COMPONENTS_FILE",
        str(tmp_path / "missing-enabled-features"),
    )
    monkeypatch.setenv(
        "KBW_NOTES_GIT_CONFIG",
        str(tmp_path / "missing-notes-git.conf"),
    )
    monkeypatch.setenv("KBW_NOTES_FILE", str(tmp_path / "notes.json"))
    monkeypatch.setenv(
        "KBW_NOTES_HISTORY_FILE",
        str(tmp_path / "used_notes.json"),
    )
    monkeypatch.setenv(
        "KBW_NOTES_SESSION_FILE",
        str(tmp_path / ".notes-session" / "notes.json"),
    )


@pytest.fixture(autouse=True)
def disable_live_agent_model_registry_writes(monkeypatch):
    """Keep monitor tests from persisting observations to the real ACC registry."""
    monkeypatch.setattr(
        "src.agent_monitor.runner.default_record_observed_model",
        lambda _session, _model: True,
    )


@pytest.fixture(autouse=True)
def isolate_agent_phase_memory(monkeypatch, tmp_path):
    """Keep the sticky-phase journal out of the operator's real XDG state file."""
    monkeypatch.setattr(
        "src.agent_monitor.phase_memory.default_phase_memory_path",
        lambda: tmp_path / "state" / "agent-phase-memory.json",
    )


@pytest.fixture(autouse=True)
def silence_audio_backends(monkeypatch):
    """Prevent tests from spawning real audio playback processes.

    ``SoundPlayer`` auto-discovers an installed backend (ffplay/mpv/paplay/aplay)
    via ``shutil.which``; with real players present, a sound-enabled player would
    emit audio during the suite. Force the detection to find nothing so playback
    is inert, while leaving every behavioral assertion in the tests untouched.
    """
    real_which = __import__("shutil").which

    def _block_audio_backends(name, *args, **kwargs):
        if name in {"ffplay", "mpv", "paplay", "aplay", "play"}:
            return None
        return real_which(name, *args, **kwargs)

    monkeypatch.setattr("shutil.which", _block_audio_backends)


@pytest.fixture(autouse=True)
def pin_primary_monitor(monkeypatch):
    """Keep main-monitor discovery off the real desktop and deterministic.

    Placement defaults to the desktop's main monitor, which is normally probed
    through Mutter/xrandr. Tests must never depend on the developer's physical
    screen layout (or spawn probe processes), so the override env var is pinned
    to monitor 1 and the probe cache is cleared around every test. Tests that
    need a different default set ``KBW_PRIMARY_MONITOR``
    themselves; :mod:`tests.test_primary_monitor` exercises the real probes
    with injected runners.
    """
    monkeypatch.setenv(PRIMARY_MONITOR_ENV, "1")
    reset_primary_monitor_cache()
    yield
    reset_primary_monitor_cache()


@pytest.fixture(autouse=True)
def pin_notes_desktop_geometry(monkeypatch):
    """Keep controller construction/rendering independent of the live desktop.

    Probe-specific tests remove the override and inject their own runner. Patch
    workspace discovery where the browse methods resolve it, not a re-export.
    """
    monkeypatch.setenv("KBW_LIST_ROWS", "76")
    monkeypatch.setenv("KBW_COMPLETION_MAX_CHARS", "400")
    monkeypatch.setattr("src.hotkey.notes_mode_hints._COMPLETION_MAX_LINE_CACHE", None)
    monkeypatch.setattr("src.hotkey.notes_mode_browse.current_workspace", lambda **kwargs: 1)
    # Controller tests use their fixed row budget; probe tests inject their own
    # target into the module-level resolver. Never start a real monitor query.
    monkeypatch.setattr(
        "src.code_review.controller.probe_review_target",
        lambda **kwargs: SimpleNamespace(
            geometry=None, anchor_center=None, mode="auto", source="probe-failed"
        ),
    )


@pytest.fixture(autouse=True)
def isolated_acc_project_settings(tmp_path, monkeypatch):
    """Keep shared project settings out of the live user's configuration.

    Parameters: tmp_path - temporary test directory; monkeypatch - environment fixture.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    monkeypatch.setenv("ACC_PROJECTS_FILE", str(tmp_path / "acc-projects.json"))
    monkeypatch.delenv("ACC_DEFAULT_WORKSPACE", raising=False)
    print(None)


@pytest.fixture(autouse=True)
def keep_review_preparer_idle(monkeypatch):
    """Keep application builders from scanning the operator's real sessions.

    Parameters: monkeypatch - delay substitute.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    monkeypatch.setattr("src.notes.review_prepare.START_DELAY_SECONDS", 3600)
    print(None)


@pytest.fixture(scope="session", autouse=True)
def native_help_renderer():
    """Build the native tools once, because opening help from any controller runs one.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from tests.native_tools import tool

    tool("libkeyboard_workflows.so")
    print(None)


@pytest.fixture(autouse=True)
def _forbid_process_replacement(monkeypatch):
    """Fail a test that would replace pytest itself, which would end the run as a success.

    Parameters: monkeypatch - program start override.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}", file=sys.stderr)

    def refuse(program, arguments):
        """Report an unexpected handover to another program.

        Parameters: program - its path; arguments - its command line.
        Returns: never.
        """
        print(f"program={program} arguments={arguments}", file=sys.stderr)
        raise AssertionError(f"the test would replace pytest with {program}")

    monkeypatch.setattr(os, "execv", refuse)
    print(None, file=sys.stderr)


@pytest.fixture(autouse=True)
def _offline_github(monkeypatch, tmp_path_factory):
    """Put a stand-in for gh first on PATH; it fails until a test chooses an answer.

    Parameters: monkeypatch - restores the environment; tmp_path_factory - holds the program.
    Returns: None.
    """
    monkeypatch.setenv("PATH", github_stub.install(tmp_path_factory.getbasetemp() / "gh-stub"))
    # Git may reach only repositories on this computer.
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
    for name in (github_stub.VISIBILITY, github_stub.API, github_stub.LOG):
        monkeypatch.setenv(name, "")
