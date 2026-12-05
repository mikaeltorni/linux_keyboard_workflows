"""Injectable tmux session listing for the agent monitor prototype."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from typing import Protocol


class TmuxListRunner(Protocol):
    """Callable that returns live tmux session names."""

    def __call__(self) -> Sequence[str]:
        """Return tmux session names currently present on the host."""


def default_list_tmux_sessions() -> list[str]:
    """List tmux session names via the host ``tmux`` binary.

    Returns:
        Session names, or an empty list when ``tmux`` is missing or errors.
    """
    if not shutil.which("tmux"):
        return []
    try:
        result = subprocess.run(
            ["tmux", "list-sessions", "-F", "#{session_name}"],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return []
    if result.returncode != 0:
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def list_acc_tmux_sessions(
    list_sessions: Callable[[], Sequence[str]] | None = None,
) -> list[str]:
    """Return only Agent Command Center ``acc-*`` tmux session names."""
    runner = list_sessions or default_list_tmux_sessions
    return [name for name in runner() if name.startswith("acc-")]


def parse_tmux_session_starts(output: str) -> dict[str, datetime]:
    """Parse ``session_name\tsession_created`` lines into UTC start instants.

    Args:
        output: Raw ``tmux list-sessions`` output using the tab-separated
            ``#{session_name}\t#{session_created}`` format.

    Returns:
        ACC session name → creation instant (UTC). Rows that are not ``acc-*``
        or whose epoch field is missing/unparsable are skipped rather than
        failing the whole probe.
    """
    starts: dict[str, datetime] = {}
    for line in output.splitlines():
        session_name, separator, raw_epoch = line.partition("\t")
        session_name = session_name.strip()
        if not separator or not session_name.startswith("acc-"):
            continue
        try:
            epoch = int(float(raw_epoch.strip()))
        except ValueError:
            continue
        if epoch <= 0:
            continue
        starts[session_name] = datetime.fromtimestamp(epoch, tz=timezone.utc)
    return starts


def default_list_tmux_session_starts() -> dict[str, datetime]:
    """Return live ACC tmux session creation instants keyed by session name.

    ``#{session_created}`` is written by tmux itself and survives a monitor or
    app restart. It marks the startup window in which a fresh shell prompt must
    not be mistaken for agent output; a terminal start never times a run.

    Returns:
        Session name → UTC start instant; empty when ``tmux`` is missing or the
        command fails (never raises into the poll loop).
    """
    if not shutil.which("tmux"):
        return {}
    try:
        result = subprocess.run(
            ["tmux", "list-sessions", "-F", "#{session_name}\t#{session_created}"],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return {}
    if result.returncode != 0:
        return {}
    return parse_tmux_session_starts(result.stdout)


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


def default_record_observed_model(session_name: str, model: str) -> bool:
    """Persist a live model through ACC for future tmux-session restores.

    The monitor calls this only when a pane's model first appears or changes,
    never on every one-second poll. ACC updates the registry's launch command
    under its existing registry lock, so a later restore passes the observed
    model explicitly instead of falling back to a changed CLI default.
    """
    command = shutil.which("agent-command-center")
    if not command or not session_name or not model:
        return False
    try:
        result = subprocess.run(
            [command, "sessions", "record-model", session_name, "--model", model],
            check=False,
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0
