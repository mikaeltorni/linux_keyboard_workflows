"""Injectable tmux session listing for the agent monitor prototype."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable, Sequence
from datetime import datetime, timezone


def default_list_tmux_window_titles() -> dict[str, str] | None:
    """Return live ACC tmux window titles keyed by session name."""
    if not shutil.which("tmux"):
        return None
    try:
        result = subprocess.run(
            ["tmux", "list-windows", "-a", "-F", "#{session_name}\t#{window_name}"],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return None
    if result.returncode != 0:
        return None
    titles: dict[str, str] = {}
    for line in result.stdout.splitlines():
        session_name, separator, raw_title = line.partition("\t")
        title = " ".join(raw_title.split())
        if separator and session_name.startswith("acc-") and title:
            titles[session_name] = title
    return titles
