"""Temporary keyboard pass-through while external dialogs need real typing.

Phrase Automation holds exclusive evdev grabs on keyboards and re-emits via
uinput. While that works for most apps, modal identifier dialogs are unreliable
if the sequence tracker is mid-prefix or focus is contested. Callers that show
a typing dialog set a short-lived flag file; the interceptor always forwards
keys while it exists, and never treats them as § sequences.

The flag is best-effort and never raises into the hotkey loop.
"""

from __future__ import annotations

import os
from pathlib import Path

# Under the user cache so multiple checkouts share one flag and do not nest
# state inside a worktree.
_PASSTHROUGH_FLAG = (
    Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    / "phrase_automation"
    / "keyboard_passthrough"
)


def passthrough_flag_path() -> Path:
    """Return the flag file path that enables keyboard pass-through.

    Returns:
        Absolute path of the pass-through flag file.
    """
    return _PASSTHROUGH_FLAG


def enable_keyboard_passthrough() -> None:
    """Create the flag so the interceptor forwards every key unmodified."""
    try:
        path = passthrough_flag_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("1\n", encoding="utf-8")
    except OSError:
        pass


def disable_keyboard_passthrough() -> None:
    """Remove the pass-through flag; failures are ignored."""
    try:
        passthrough_flag_path().unlink(missing_ok=True)
    except OSError:
        pass


def keyboard_passthrough_enabled() -> bool:
    """Return whether the interceptor should forward keys without § matching.

    Returns:
        ``True`` when the flag file exists.
    """
    try:
        return passthrough_flag_path().is_file()
    except OSError:
        return False
