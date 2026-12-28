"""Read rate-limit reset instants published by the agentic-cli-status service.

The optional ``agentic-cli-status`` taskbar poller (a separate repository)
polls each coding CLI's ``/usage`` limits and atomically writes a merged
snapshot to ``$XDG_STATE_HOME/agentic-cli-status/status.json``.  Each CLI in
that snapshot carries a list of rate-limit ``windows``; every window has a
``resets_at`` Unix epoch marking when that window rolls over and its allowance
is restored.

This module reuses that already-collected data — it never probes any CLI
itself — so the notes overlay's ``R`` reset-scheduling can arm a note to fire
the moment the CLI it targets next resets.  When the service is not installed
(its state directory is absent) the provider reports itself unavailable and the
``R`` affordance is hidden entirely.

Codex publishes one snapshot per registered account under ``instances``.
Top-level ``windows`` belong to whichever account the status poller last
promoted, which is CX1 whenever that login is the panel default. ``R``
instead reads the CX selected on the note (or its project) and decides
which of that account's windows is actually blocking:

* a weekly window at 100% waits for the weekly reset, even when the 5-hour
  window rolls over sooner;
* a 5-hour window at 100% with weekly room left waits for the 5-hour reset;
* when neither window is exhausted, the soonest future reset is used.

When the note and its project have no CX, the account with the most usable
5-hour room is chosen. A full 5-hour window counts as 20% of the weekly
budget, so weekly remaining caps that 5-hour figure; the longer window
breaks remaining ties. When every account has been fully reset, CX1 is used.
"""

from __future__ import annotations

import json
import sys
import threading
import os
from datetime import datetime, timezone
from pathlib import Path

from ..base_component import BaseComponent
from ..native import review_module

#: State directory and file the agentic-cli-status poller publishes to. Mirrors
#: that project's ``config.state_dir`` / ``STATUS_FILE_NAME`` so this reader
#: tracks exactly where the service writes.
_STATE_DIR_NAME = "agentic-cli-status"
_STATUS_FILE_NAME = "status.json"

#: Map a per-note coding-agent launcher (``agent_harness``) to the CLI id used
#: as a key under ``status.json``'s ``clis`` object. Only launchers the service
#: actually tracks are listed; any other harness has no reset data and yields
#: ``None`` so the caller can warn instead of arming a meaningless schedule.
_HARNESS_TO_CLI = {
    "ca": "codex",
    "cca": "claude_code",
    "ga": "grok",
    "oa": "openrouter",
}

def _soonest_reset(windows: list | None, now: datetime) -> datetime | None:
    """Return the soonest future reset among ``windows``.
    Parameters: windows - usage records; now - reference instant.
    Returns: earliest future reset or None.
    """
    if not threading.current_thread().daemon:
        print("windows=<private> now=<private>", file=sys.stderr)
    result = review_module().account_reset(windows, now, False)[0]
    if not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return result


def choose_codex_reset(
    windows: list | None, now: datetime
) -> tuple[datetime | None, str]:
    """Choose the reset a Codex account should be scheduled against.
    Parameters: windows - usage records; now - reference instant.
    Returns: reset instant and reason.
    """
    if not threading.current_thread().daemon:
        print("windows=<private> now=<private>", file=sys.stderr)
    result = review_module().account_reset(windows, now, True)
    if not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return result


def codex_account_availability(windows: list | None) -> tuple[float, float] | None:
    """Return usable 5-hour remaining and longer-window remaining, in percent.
    Parameters: windows - usage records.
    Returns: usable short and long percentages or None.
    """
    if not threading.current_thread().daemon:
        print("windows=<private>", file=sys.stderr)
    result = review_module().account_availability(windows)
    if not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return result


def choose_best_codex_instance(instances: list | None) -> int | None:
    """Return the CX with the most usable rate limit, or ``None`` if unknown.
    Parameters: instances - account records.
    Returns: best eligible account or None.
    """
    if not threading.current_thread().daemon:
        print("instances=<private>", file=sys.stderr)
    result = review_module().account_fleet(instances)[0]
    if not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return result


def _positive_instance_id(instance_id: object) -> int | None:
    """Return a Codex registry id, rejecting bools and non-positive values.
    Parameters: instance_id - account identifier.
    Returns: positive account identifier or None.
    """
    if not threading.current_thread().daemon:
        print("instance_id=<private>", file=sys.stderr)
    result = review_module().account_id(instance_id)
    if not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return result


def codex_fleet_fully_reset(instances: list | None) -> bool:
    """Return whether every published Codex account is sitting at a full reset.
    Parameters: instances - account records.
    Returns: whether all eligible accounts have reset.
    """
    if not threading.current_thread().daemon:
        print("instances=<private>", file=sys.stderr)
    result = review_module().account_fleet(instances)[1]
    if not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return result


def default_reset_codex_instance(instances: list | None) -> int | None:
    """Return CX1 when that account exists, otherwise the lowest registry id.
    Parameters: instances - account records.
    Returns: lowest account identifier or None.
    """
    if not threading.current_thread().daemon:
        print("instances=<private>", file=sys.stderr)
    result = review_module().account_fleet(instances)[2]
    if not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return result


def _windows_for_instance(cli: dict, instance_id: int) -> list | None:
    """Return one Codex account's windows, or ``None`` when it is absent.
    Parameters: cli - status snapshot; instance_id - account identifier.
    Returns: matching usage records or None.
    """
    if not threading.current_thread().daemon:
        print("cli=<private> instance_id=<private>", file=sys.stderr)
    result = review_module().account_windows(cli, instance_id)
    if not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return result


def default_status_path(home: Path | None = None) -> Path:
    """Return the status.json path, honoring ``XDG_STATE_HOME``.

    Args:
        home: Optional home directory override (used by tests).

    Returns:
        The absolute path the agentic-cli-status service writes its snapshot to.
    """
    base = os.environ.get("XDG_STATE_HOME")
    root = Path(base) if base else (home or Path.home()) / ".local" / "state"
    return root / _STATE_DIR_NAME / _STATUS_FILE_NAME


class ResetScheduleProvider(BaseComponent):
    """Expose the next rate-limit reset for a note's coding-agent launcher.

    Args:
        status_path: Explicit status.json path; defaults to
            :func:`default_status_path`. Injectable for tests.
        logger: Shared application logger.
    """

    def __init__(self, status_path: Path | None = None, logger=None):
        super().__init__(logger)
        self._status_path = Path(status_path) if status_path else default_status_path()

    def installed(self) -> bool:
        """Return whether the agentic-cli-status service appears installed.

        The service creates its state directory the first time it runs, so the
        directory's presence is a stable install signal even between polls (when
        the snapshot may momentarily be missing). When it is absent the notes
        overlay hides the ``R`` reset-scheduling affordance entirely.
        """
        try:
            return self._status_path.parent.is_dir()
        except OSError:  # pragma: no cover - defensive filesystem boundary
            return False

    def _load(self) -> dict | None:
        """Return the parsed snapshot, or ``None`` when it is missing/unreadable."""
        try:
            raw = self._status_path.read_text(encoding="utf-8")
        except (OSError, ValueError):
            return None
        try:
            document = json.loads(raw)
        except json.JSONDecodeError:
            self.logger.warn("reset_schedule.py:status_parse_failed", path=str(self._status_path))
            return None
        return document if isinstance(document, dict) else None

    def cli_for_harness(self, harness: str | None) -> str | None:
        """Return the status.json CLI id a launcher maps to, or ``None``."""
        return _HARNESS_TO_CLI.get(harness or "")

    def next_reset_for(
        self,
        harness: str | None,
        now: datetime | None = None,
        codex_instance: int | None = None,
    ) -> datetime | None:
        """Return the reset ``R`` should arm for ``harness``.

        Non-Codex launchers still use the soonest future window on that CLI.
        Codex uses the windows of ``codex_instance`` when that account is
        present in the snapshot, then :func:`choose_codex_reset` so an
        exhausted weekly limit is not preempted by an earlier empty 5-hour
        window. With no selected CX, :func:`choose_best_codex_instance` picks
        the account with the most usable 5-hour room (capped so a full 5-hour
        window counts as 20% of weekly), then the most longer-window room.
        When every account is fully reset, CX1 is used instead. When no
        account published usage, the top-level windows are used.

        Args:
            harness: The note's ``agent_harness`` launcher id (``ca``/``cca``…).
            now: Reference instant; defaults to the current UTC time.
            codex_instance: Positive CX id selected on the note or its project.
                ``None`` asks Codex scheduling to pick the account with the
                most usable room. Ignored for non-Codex launchers.

        Returns:
            A timezone-aware UTC datetime of the next reset, or ``None`` when the
            launcher is untracked, the snapshot is unavailable, or no window
            resets in the future.
        """
        cli_id = self.cli_for_harness(harness)
        if cli_id is None:
            return None
        document = self._load()
        if document is None:
            return None
        current = now or datetime.now(timezone.utc)
        cli = (document.get("clis") or {}).get(cli_id)
        if not isinstance(cli, dict):
            return None
        windows = cli.get("windows") if isinstance(cli.get("windows"), list) else []
        instance_id = _positive_instance_id(codex_instance)
        selection = "requested" if instance_id is not None else "top_level"
        if cli_id == "codex" and instance_id is None:
            instances = cli.get("instances")
            if codex_fleet_fully_reset(instances):
                chosen = default_reset_codex_instance(instances)
                selection = "all_reset"
            else:
                chosen = choose_best_codex_instance(instances)
                if chosen is not None:
                    selection = "best_available"
            if chosen is not None:
                instance_id = chosen
                self.log_entry(
                    "reset_schedule.py:codex_instance_chosen",
                    codex_instance=chosen,
                    selection=selection,
                )
        if cli_id == "codex" and instance_id is not None:
            instance_windows = _windows_for_instance(cli, instance_id)
            if instance_windows is None:
                self.log_entry(
                    "reset_schedule.py:codex_instance_missing",
                    codex_instance=instance_id,
                )
            else:
                windows = instance_windows
        if cli_id == "codex":
            soonest, reason = choose_codex_reset(windows, current)
        else:
            soonest = _soonest_reset(windows, current)
            reason = "soonest" if soonest is not None else "none"
        if soonest is None:
            return None
        self.log_entry(
            "reset_schedule.py:next_reset_for",
            harness=harness,
            cli=cli_id,
            codex_instance=instance_id,
            selection=selection,
            reason=reason,
            resets_at=soonest.isoformat(),
        )
        return soonest
