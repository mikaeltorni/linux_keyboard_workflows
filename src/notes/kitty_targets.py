"""Find the kitty windows that show an agent's tmux session."""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

DEFAULT_KITTY_LISTEN_ON = "unix:@agent-command-center-kitty"
KBW_IN_PROGRESS_NOTE_ID_ENV = "KBW_IN_PROGRESS_NOTE_ID"


@dataclass(frozen=True)
class KittyTarget:
    """One remote-control destination for a note-linked Kitty window.

    Attributes:
        note_id: In-progress note id this target belongs to.
        listen_on: Kitty ``--to`` address (per-process abstract socket).
        window_id: Kitty window id for ``--match id:…`` (preferred).
        platform_window_id: X11 window id.
        kitty_pid: Outer Kitty process id (xdotool fallback).
    """

    note_id: str
    listen_on: str
    window_id: str
    platform_window_id: int = 0
    kitty_pid: int = 0


def _kitty_base(kitty: str, listen_on: str | None) -> list[str]:
    """Return the ``kitty @ [--to ADDR]`` prefix for remote control."""
    base = [kitty, "@"]
    address = (listen_on or "").strip()
    if address:
        base.extend(["--to", address])
    return base


def environ_from_pid(pid: int) -> dict[str, str]:
    """Read ``/proc/<pid>/environ`` into a string map (best-effort).

    Args:
        pid: Process id to inspect.

    Returns:
        Decoded environment mapping, or empty on failure.
    """
    if not pid:
        return {}
    try:
        raw = Path(f"/proc/{int(pid)}/environ").read_bytes()
    except (OSError, ValueError):
        return {}
    env: dict[str, str] = {}
    for item in raw.split(b"\0"):
        if not item or b"=" not in item:
            continue
        key, value = item.split(b"=", 1)
        try:
            env[key.decode()] = value.decode(errors="replace")
        except Exception:
            continue
    return env


def list_tmux_client_pids(
    tmux_name: str,
    *,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    which: Callable[[str], str | None] | None = None,
) -> list[int]:
    """Return tmux client pids attached to ``tmux_name``.

    Args:
        tmux_name: Live ``acc-*`` session name.
        run: Injectable subprocess runner.
        which: Injectable executable lookup.

    Returns:
        Client process ids (may be empty).
    """
    name = (tmux_name or "").strip()
    if not name:
        return []
    executable_lookup = which or shutil.which
    tmux = executable_lookup("tmux")
    if not tmux:
        return []
    try:
        result = run(
            [tmux, "list-clients", "-t", name, "-F", "#{client_pid}"],
            check=False,
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if result.returncode != 0:
        return []
    pids: list[int] = []
    for line in (result.stdout or "").splitlines():
        text = line.strip()
        if text.isdigit():
            pids.append(int(text))
    return pids


def resolve_platform_window_id(
    *,
    kitty: str,
    listen_on: str,
    window_id: str,
    kitty_pid: int = 0,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    which: Callable[[str], str | None] | None = None,
) -> int:
    """Resolve the X11 ``platform_window_id`` for one Kitty window.

    Prefers ``kitty @ ls`` JSON (authoritative). Falls back to
    ``xdotool search --pid`` when remote control fails.

    Args:
        kitty: Path to the kitty binary.
        listen_on: Kitty remote-control listen address.
        window_id: Kitty internal window id (string digits).
        kitty_pid: Outer Kitty process id for xdotool fallback.
        run: Injectable subprocess runner.
        which: Injectable executable lookup.

    Returns:
        Decimal X11 window id, or ``0`` when unknown.
    """
    if kitty and listen_on:
        try:
            result = run(
                [*_kitty_base(kitty, listen_on), "ls"],
                check=False,
                capture_output=True,
                text=True,
                timeout=2,
            )
        except (OSError, subprocess.TimeoutExpired):
            result = None
        if result is not None and getattr(result, "returncode", 1) == 0:
            try:
                payload = json.loads(result.stdout or "[]")
            except json.JSONDecodeError:
                payload = None
            if isinstance(payload, list):
                wanted = str(window_id).strip()
                for os_window in payload:
                    if not isinstance(os_window, dict):
                        continue
                    platform_id = int(os_window.get("platform_window_id") or 0)
                    if not platform_id:
                        continue
                    # Match any tab/window id inside this OS window.
                    for tab in os_window.get("tabs") or []:
                        if not isinstance(tab, dict):
                            continue
                        for win in tab.get("windows") or []:
                            if not isinstance(win, dict):
                                continue
                            if str(win.get("id", "")).strip() == wanted or not wanted:
                                return platform_id
                    # Single-window OS frames: use platform id even if id match
                    # failed (common when only one window exists).
                    if platform_id and not wanted:
                        return platform_id
                # Fallback: first OS window on this listen socket.
                for os_window in payload:
                    if isinstance(os_window, dict):
                        platform_id = int(os_window.get("platform_window_id") or 0)
                        if platform_id:
                            return platform_id

    if kitty_pid:
        executable_lookup = which or shutil.which
        xdotool = executable_lookup("xdotool")
        if xdotool:
            try:
                result = run(
                    [xdotool, "search", "--pid", str(int(kitty_pid))],
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=2,
                )
            except (OSError, subprocess.TimeoutExpired):
                return 0
            if getattr(result, "returncode", 1) == 0:
                for line in (result.stdout or "").splitlines():
                    text = line.strip()
                    if text.isdigit():
                        return int(text)
    return 0


def resolve_kitty_targets_for_tmux(
    note_tmux: Mapping[str, str],
    *,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    which: Callable[[str], str | None] | None = None,
    environ_for: Callable[[int], dict[str, str]] | None = None,
) -> list[KittyTarget]:
    """Resolve Kitty remote-control targets for note→tmux pairs.

    Mirrors Agent Command Center title updates: each attached tmux client
    exposes ``KITTY_WINDOW_ID`` and ``KITTY_LISTEN_ON`` on its process
    environment; those identify the outer OS window without env-matching the
    nested agent process.

    Args:
        note_tmux: note_id → live tmux session name.
        run: Injectable subprocess runner.
        which: Injectable executable lookup.
        environ_for: Injectable ``/proc`` environ reader (tests).

    Returns:
        One :class:`KittyTarget` per discoverable client window.
    """
    read_env = environ_for or environ_from_pid
    executable_lookup = which or shutil.which
    kitty = executable_lookup("kitty") or "kitty"
    targets: list[KittyTarget] = []
    seen: set[tuple[str, str, str]] = set()
    for note_id, tmux_name in note_tmux.items():
        nid = (note_id or "").strip()
        if not nid:
            continue
        for pid in list_tmux_client_pids(tmux_name, run=run, which=which):
            env = read_env(pid)
            window_id = (env.get("KITTY_WINDOW_ID") or "").strip()
            listen_on = (env.get("KITTY_LISTEN_ON") or "").strip()
            kitty_pid_raw = (env.get("KITTY_PID") or "").strip()
            kitty_pid = int(kitty_pid_raw) if kitty_pid_raw.isdigit() else 0
            if not window_id:
                continue
            if not listen_on:
                listen_on = DEFAULT_KITTY_LISTEN_ON
            key = (nid, listen_on, window_id)
            if key in seen:
                continue
            seen.add(key)
            platform_id = resolve_platform_window_id(
                kitty=kitty,
                listen_on=listen_on,
                window_id=window_id,
                kitty_pid=kitty_pid,
                run=run,
                which=which,
            )
            targets.append(
                KittyTarget(
                    note_id=nid,
                    listen_on=listen_on,
                    window_id=window_id,
                    platform_window_id=platform_id,
                    kitty_pid=kitty_pid,
                )
            )
    return targets
