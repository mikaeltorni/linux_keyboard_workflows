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

#: Codex window labels. The 5-hour window is the short budget; ``week`` is the
#: weekly budget. ``24h`` is accepted as that longer window only when no weekly
#: label was published.
_FIVE_HOUR_LABELS = frozenset({"5h", "5hr", "5-hour"})
_WEEKLY_LABELS = frozenset({"week", "weekly", "7d"})
_DAY_LABELS = frozenset({"24h", "day", "daily"})
_EXHAUSTED_PERCENT = 100.0
#: A full 5-hour window is one fifth of the weekly allowance, so 100% of 5h
#: usage counts as 20% weekly usage when comparing accounts.
_FIVE_HOUR_WEEKLY_SHARE = 0.20


def _used_percent(window: dict) -> float | None:
    """Return a window's usage, or ``None`` when it was not published.
    Parameters: window - usage record.
    Returns: usage percentage or None.
    """
    if not threading.current_thread().daemon:
        print("window=<private>", file=sys.stderr)
    raw = window.get("used_percent")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        if not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return None
    if not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return float(raw)


def _future_reset(window: dict, now: datetime) -> datetime | None:
    """Return a window's reset instant when it is still strictly in the future.
    Parameters: window - usage record; now - reference instant.
    Returns: future reset instant or None.
    """
    if not threading.current_thread().daemon:
        print("window=<private> now=<private>", file=sys.stderr)
    resets_at = window.get("resets_at")
    if isinstance(resets_at, bool) or not isinstance(resets_at, (int, float)):
        if not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return None
    when = datetime.fromtimestamp(resets_at, tz=timezone.utc)
    if when <= now:
        if not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return None
    if not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return when


def _window_with_label(windows: list, labels: frozenset[str]) -> dict | None:
    """Return the first window whose label is in ``labels``.
    Parameters: windows - usage records; labels - accepted labels.
    Returns: matching usage window or None.
    """
    if not threading.current_thread().daemon:
        print("windows=<private> labels=<private>", file=sys.stderr)
    for window in windows:
        if not isinstance(window, dict):
            continue
        label = str(window.get("label") or "").strip().lower()
        if label in labels:
            if not threading.current_thread().daemon:
                print("result=<private>", file=sys.stderr)
            return window
    if not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return None


def _exhausted(window: dict | None) -> bool:
    """Return whether a published window has no allowance left.
    Parameters: window - usage record.
    Returns: whether usage has reached the limit.
    """
    if not threading.current_thread().daemon:
        print("window=<private>", file=sys.stderr)
    if window is None:
        if not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return False
    used = _used_percent(window)
    if not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return used is not None and used >= _EXHAUSTED_PERCENT


def _soonest_reset(windows: list | None, now: datetime) -> datetime | None:
    """Return the soonest future reset among ``windows``.
    Parameters: windows - usage records; now - reference instant.
    Returns: earliest future reset or None.
    """
    if not threading.current_thread().daemon:
        print("windows=<private> now=<private>", file=sys.stderr)
    upcoming = [
        when
        for window in windows or []
        if isinstance(window, dict) and (when := _future_reset(window, now)) is not None
    ]
    if not upcoming:
        if not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return None
    if not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return min(upcoming)


def choose_codex_reset(
    windows: list | None, now: datetime
) -> tuple[datetime | None, str]:
    """Choose the reset a Codex account should be scheduled against.
    Parameters: windows - usage records; now - reference instant.
    Returns: reset instant and reason.
    """
    if not threading.current_thread().daemon:
        print("windows=<private> now=<private>", file=sys.stderr)
    rows = [window for window in (windows or []) if isinstance(window, dict)]
    weekly = _window_with_label(rows, _WEEKLY_LABELS)
    day = _window_with_label(rows, _DAY_LABELS)
    five_hour = _window_with_label(rows, _FIVE_HOUR_LABELS)
    long_window = weekly if weekly is not None else day
    long_reason = "week_exhausted" if weekly is not None else "24h_exhausted"
    long_at = (
        _future_reset(long_window, now)
        if isinstance(long_window, dict) and _exhausted(long_window)
        else None
    )
    five_at = (
        _future_reset(five_hour, now)
        if isinstance(five_hour, dict) and _exhausted(five_hour)
        else None
    )
    if long_at is not None and five_at is not None:
        if not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return max(long_at, five_at), "both_exhausted"
    if long_at is not None:
        if not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return long_at, long_reason
    if five_at is not None:
        if not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return five_at, "5h_exhausted"
    soonest = _soonest_reset(rows, now)
    if soonest is None:
        if not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return None, "none"
    if not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return soonest, "soonest"


def _remaining_percent(used: float | None) -> float | None:
    """Return unused percent in ``0..100``, or ``None`` when usage is unknown.
    Parameters: used - usage percent.
    Returns: remaining percentage or None.
    """
    if not threading.current_thread().daemon:
        print("used=<private>", file=sys.stderr)
    if used is None:
        if not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return None
    if not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return max(0.0, min(100.0, 100.0 - used))


def _long_limit_window(windows: list) -> dict | None:
    """Return the weekly window, or the 24h window when no weekly label exists.
    Parameters: windows - usage records.
    Returns: weekly or daily limit record.
    """
    if not threading.current_thread().daemon:
        print("windows=<private>", file=sys.stderr)
    weekly = _window_with_label(windows, _WEEKLY_LABELS)
    if weekly is not None:
        if not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return weekly
    if not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return _window_with_label(windows, _DAY_LABELS)


def codex_account_availability(windows: list | None) -> tuple[float, float] | None:
    """Return usable 5-hour remaining and longer-window remaining, in percent.
    Parameters: windows - usage records.
    Returns: usable short and long percentages or None.
    """
    if not threading.current_thread().daemon:
        print("windows=<private>", file=sys.stderr)
    rows = [window for window in (windows or []) if isinstance(window, dict)]
    five = _window_with_label(rows, _FIVE_HOUR_LABELS)
    long_window = _long_limit_window(rows)
    five_used = _used_percent(five) if isinstance(five, dict) else None
    long_used = _used_percent(long_window) if isinstance(long_window, dict) else None
    if five_used is None and long_used is None:
        if not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return None
    five_remaining = _remaining_percent(five_used)
    long_remaining = _remaining_percent(long_used)
    if five_remaining is None:
        five_remaining = 100.0
    if long_remaining is None:
        if not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return five_remaining, 100.0
    funded = long_remaining / _FIVE_HOUR_WEEKLY_SHARE
    if not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return min(five_remaining, funded), long_remaining


def choose_best_codex_instance(instances: list | None) -> int | None:
    """Return the CX with the most usable rate limit, or ``None`` if unknown.
    Parameters: instances - account records.
    Returns: best eligible account or None.
    """
    if not threading.current_thread().daemon:
        print("instances=<private>", file=sys.stderr)
    if not isinstance(instances, list):
        if not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return None
    best_key: tuple[float, float, int] | None = None
    best_id: int | None = None
    for raw in instances:
        if not isinstance(raw, dict):
            continue
        instance_id = _positive_instance_id(raw.get("id"))
        if instance_id is None:
            continue
        windows = raw.get("windows")
        availability = codex_account_availability(
            windows if isinstance(windows, list) else None
        )
        if availability is None:
            continue
        key = (availability[0], availability[1], instance_id)
        if best_key is None or key > best_key:
            best_key = key
            best_id = instance_id
    if not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return best_id


def _positive_instance_id(instance_id: object) -> int | None:
    """Return a Codex registry id, rejecting bools and non-positive values.
    Parameters: instance_id - account identifier.
    Returns: positive account identifier or None.
    """
    if not threading.current_thread().daemon:
        print("instance_id=<private>", file=sys.stderr)
    if isinstance(instance_id, bool) or not isinstance(instance_id, int):
        if not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return None
    if instance_id < 1:
        if not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return None
    if not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return instance_id


def _account_fully_reset(raw: dict) -> bool:
    """Return whether one account's 5h and longer windows are both at zero.
    Parameters: raw - account record.
    Returns: whether both limits are fully reset.
    """
    if not threading.current_thread().daemon:
        print("raw=<private>", file=sys.stderr)
    windows = raw.get("windows")
    if not isinstance(windows, list):
        if not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return False
    rows = [window for window in windows if isinstance(window, dict)]
    five = _window_with_label(rows, _FIVE_HOUR_LABELS)
    long_window = _long_limit_window(rows)
    five_used = _used_percent(five) if isinstance(five, dict) else None
    long_used = _used_percent(long_window) if isinstance(long_window, dict) else None
    if five_used is None or long_used is None:
        if not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return False
    if not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return five_used <= 0 and long_used <= 0


def codex_fleet_fully_reset(instances: list | None) -> bool:
    """Return whether every published Codex account is sitting at a full reset.
    Parameters: instances - account records.
    Returns: whether all eligible accounts have reset.
    """
    if not threading.current_thread().daemon:
        print("instances=<private>", file=sys.stderr)
    if not isinstance(instances, list) or not instances:
        if not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return False
    saw_account = False
    for raw in instances:
        if not isinstance(raw, dict) or _positive_instance_id(raw.get("id")) is None:
            continue
        saw_account = True
        if not _account_fully_reset(raw):
            if not threading.current_thread().daemon:
                print("result=<private>", file=sys.stderr)
            return False
    if not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return saw_account


def default_reset_codex_instance(instances: list | None) -> int | None:
    """Return CX1 when that account exists, otherwise the lowest registry id.
    Parameters: instances - account records.
    Returns: lowest account identifier or None.
    """
    if not threading.current_thread().daemon:
        print("instances=<private>", file=sys.stderr)
    if not isinstance(instances, list):
        if not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return None
    ids = [
        instance_id
        for raw in instances
        if isinstance(raw, dict)
        and (instance_id := _positive_instance_id(raw.get("id"))) is not None
    ]
    if not ids:
        if not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return None
    if 1 in ids:
        if not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return 1
    if not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return min(ids)


def _windows_for_instance(cli: dict, instance_id: int) -> list | None:
    """Return one Codex account's windows, or ``None`` when it is absent.
    Parameters: cli - status snapshot; instance_id - account identifier.
    Returns: matching usage records or None.
    """
    if not threading.current_thread().daemon:
        print("cli=<private> instance_id=<private>", file=sys.stderr)
    instances = cli.get("instances")
    if not isinstance(instances, list):
        if not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return None
    for raw in instances:
        if not isinstance(raw, dict):
            continue
        raw_id = raw.get("id")
        if isinstance(raw_id, bool) or not isinstance(raw_id, int):
            continue
        if raw_id == instance_id:
            windows = raw.get("windows")
            if not threading.current_thread().daemon:
                print("result=<private>", file=sys.stderr)
            return windows if isinstance(windows, list) else []
    if not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return None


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
