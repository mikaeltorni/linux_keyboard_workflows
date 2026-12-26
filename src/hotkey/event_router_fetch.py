"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/event_router.py (SRP split): fetch.

The facade event_router.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""

from datetime import datetime, tzinfo
from typing import Callable
from ..hotkey_binding import HotkeyBinding

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "event_router")


def _is_acc_worktree_list_binding(binding: HotkeyBinding) -> bool:
    """Return whether ``binding`` should open the ACC linked-worktree overlay."""
    if binding.action == "show_worktrees":
        return True
    command = (binding.command or "").strip()
    return binding.action == "launch_command" and "acc-session-worktrees" in command

def fetch_acc_worktree_list(
    *,
    runner: Callable[..., object] | None = None,
    title: str | None = None,
) -> str:
    """Return the ACC linked-worktree list for the focused window.

    Args:
        runner: Optional ``subprocess.run`` replacement used by tests.
        title: Focused Kitty title forwarded as ``--title``.

    Returns:
        Multi-line repo/worktree text, or a short error string.
    """
    run = runner or _facade().subprocess.run
    binary = _facade().Path.home() / ".local" / "bin" / "agent-command-center"
    command = str(binary) if binary.is_file() else _facade().shutil.which("agent-command-center")
    if not command:
        return "agent-command-center is not installed."
    env = _facade().os.environ.copy()
    local_bin = str(_facade().Path.home() / ".local" / "bin")
    env["PATH"] = f"{local_bin}:{env.get('PATH', '')}"
    argv = [command, "sessions", "worktrees"]
    if title:
        argv.extend(["--title", title])
    try:
        result = run(
            argv,
            capture_output=True,
            text=True,
            timeout=45,
            env=env,
        )
    except OSError as exc:
        return f"Could not list worktrees: {exc}"
    except _facade().subprocess.TimeoutExpired:
        return "Listing worktrees timed out."
    text = str(getattr(result, "stdout", "") or "").strip()
    if int(getattr(result, "returncode", 0) or 0) != 0:
        err = str(getattr(result, "stderr", "") or "").strip()
        return text or err or "Could not list worktrees."
    return text or "No linked worktrees."

def _format_history_timestamp(
    stamp: str, now: datetime, local_tz: tzinfo | None = None,
    *, include_relative_age: bool = True,
) -> str:
    """Show a local clock and optional age today, or a local date for older days.

    ``local_tz`` defaults to the system zone; callers may pass a fixed zone for
    deterministic tests. ``include_relative_age`` is false for agent replies
    whose preceding finish row already shows the age. Source timestamps without
    a zone are treated as UTC.
    """
    try:
        instant = _facade().datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return ""
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=_facade().timezone.utc)
    local_at = instant.astimezone(local_tz)
    local_now = now.astimezone(local_tz)
    clock = local_at.strftime("%H:%M")
    if local_at.date() == local_now.date():
        if not include_relative_age:
            return clock
        elapsed = max(0, int((now - instant).total_seconds()))
        if elapsed < 3600:
            count = elapsed // 60
            unit = "minute"
        else:
            count = elapsed // 3600
            unit = "hour"
        plural = "" if count == 1 else "s"
        return f"{clock} · {count} {unit}{plural} ago"
    date = f"{local_at.day} {local_at:%b}"
    if local_at.year != local_now.year:
        date += f" {local_at.year}"
    return f"{date} {clock}"
