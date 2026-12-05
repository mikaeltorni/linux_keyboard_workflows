"""Read daily CLI token totals published by Agent Command Center.

ACC owns the walk of Codex, Claude, OpenCode, and Gemini histories and writes
``daily_token_usage.json`` under the tracker state directory. This module only
consumes that document so the notes graph can keep its tokens-per-day cells
without a second scanner. Worktree-to-live-repo assignment is already applied
in the published ``by_project`` map.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Callable

from ..debug_logger import get_logger, log_call

logger = get_logger(__name__, "token_usage.log")

DAILY_PAYLOAD_FILENAME = "daily_token_usage.json"


def acc_daily_path(home: Path) -> Path:
    """Return the ACC daily-token document path for this machine or test home.

    Args:
        home: User home used when ``CODEX_AGENT_TRACKER_STATE_DIR`` is unset.

    Returns:
        Path of ``daily_token_usage.json``.
    """
    override = os.environ.get("CODEX_AGENT_TRACKER_STATE_DIR")
    if override:
        return Path(override) / DAILY_PAYLOAD_FILENAME
    return home / ".local" / "state" / "codex-agent-tracker" / DAILY_PAYLOAD_FILENAME


def _project_key(cwd: object) -> str:
    """Resolve a session cwd; map sibling project worktrees to their live repo."""
    if not isinstance(cwd, str) or not cwd.startswith("/"):
        return str(cwd) if isinstance(cwd, str) else ""
    path = Path(cwd).resolve(strict=False)
    parts = path.parts
    if ".worktrees" in parts:
        index = parts.index(".worktrees")
        if len(parts) > index + 1:
            return str(Path(*parts[:index]) / parts[index + 1])
    return str(path)


def _add(totals: dict[str, int], day: str | None, amount: int) -> None:
    if day and amount > 0:
        totals[day] = totals.get(day, 0) + amount


@log_call(logger)
def read_acc_daily_token_usage(path: Path) -> dict:
    """Load ACC's published daily/project token document.

    Args:
        path: ``daily_token_usage.json`` written by ACC.

    Returns:
        The object with ``daily`` and ``by_project`` maps, or empty maps when
        the file is missing or malformed.
    """
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        logger.debug("ACC daily token document missing path=%s", path)
        return {"daily": {}, "by_project": {}}
    except (OSError, ValueError) as error:
        logger.warning("Cannot read ACC daily token document %s: %s", path, error)
        return {"daily": {}, "by_project": {}}
    if not isinstance(raw, dict):
        return {"daily": {}, "by_project": {}}
    daily = raw.get("daily") if isinstance(raw.get("daily"), dict) else {}
    by_project = raw.get("by_project") if isinstance(raw.get("by_project"), dict) else {}
    clean_daily = {
        day: amount
        for day, amount in daily.items()
        if isinstance(day, str) and isinstance(amount, int) and amount > 0
    }
    clean_projects: dict[str, dict[str, int]] = {}
    for cwd, days in by_project.items():
        if not isinstance(cwd, str) or not isinstance(days, dict):
            continue
        valid = {
            day: amount
            for day, amount in days.items()
            if isinstance(day, str) and isinstance(amount, int) and amount > 0
        }
        if valid:
            clean_projects[cwd] = valid
    logger.debug(
        "Loaded ACC daily tokens path=%s days=%s projects=%s",
        path,
        len(clean_daily),
        len(clean_projects),
    )
    return {"daily": clean_daily, "by_project": clean_projects}


def scan_token_usage(home: Path) -> dict[str, dict[str, int]]:
    """Return per-project daily totals from ACC's published document."""
    payload = read_acc_daily_token_usage(acc_daily_path(home))
    return dict(payload["by_project"])


def scan_daily_tokens(home: Path) -> dict[str, int]:
    """Return workspace daily totals from ACC's published document."""
    payload = read_acc_daily_token_usage(acc_daily_path(home))
    daily = dict(payload["daily"])
    if daily:
        return daily
    totals: dict[str, int] = {}
    for days in payload["by_project"].values():
        for day, amount in days.items():
            _add(totals, day, amount)
    return totals


class DailyTokenCache:
    """Refresh ACC daily totals on a bounded interval without blocking peek."""

    def __init__(
        self, home: Path, on_update: Callable[[], None] | None = None,
        *, ttl_seconds: float = 1800.0,
        usage_path: Path | None = None,
    ) -> None:
        """Keep ACC document reads off the input thread.

        Args:
            home: User home, used to resolve the default ACC document path.
            on_update: Optional callback after a successful refresh.
            ttl_seconds: Minimum interval between document reads.
            usage_path: Explicit ACC document path for tests.
        """
        self.home = home
        self.on_update = on_update
        self.usage_path = Path(usage_path) if usage_path is not None else acc_daily_path(home)
        self._lock = threading.Lock()
        self._next_refresh = 0.0
        self._in_flight = False
        self._ttl = max(float(ttl_seconds), 0.0)
        self._totals: dict[str, int] = {}
        self._by_project: dict[str, dict[str, int]] = {}

    def prime(self) -> None:
        """Schedule a read only when stale and no worker is already running."""
        with self._lock:
            now = time.monotonic()
            if self._in_flight or now < self._next_refresh:
                return
            self._in_flight = True
            self._next_refresh = now + self._ttl
        threading.Thread(target=self._refresh, name="pa-token-usage", daemon=True).start()

    def peek(self) -> dict[str, int]:
        """Return a copy of the latest workspace totals without touching disk."""
        with self._lock:
            return dict(self._totals)

    def peek_project(self, project_path: str | Path) -> dict[str, int]:
        """Return usage for one project and its nested working directories."""
        key = _project_key(str(project_path))
        totals: dict[str, int] = {}
        with self._lock:
            for cwd, days in self._by_project.items():
                if cwd == key or cwd.startswith(key + "/"):
                    for day, amount in days.items():
                        _add(totals, day, amount)
        return totals

    def _refresh(self) -> None:
        try:
            payload = read_acc_daily_token_usage(self.usage_path)
            by_project = payload["by_project"]
            totals = dict(payload["daily"])
            if not totals:
                for days in by_project.values():
                    for day, amount in days.items():
                        _add(totals, day, amount)
        except (OSError, ValueError) as error:
            logger.exception("ACC daily token read failed: %s", error)
            with self._lock:
                self._in_flight = False
            return
        with self._lock:
            self._by_project = by_project
            self._totals = totals
            self._in_flight = False
        if self.on_update:
            self.on_update()
