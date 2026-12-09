"""Resolve saved Notes login choices against ACC's authoritative registry."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path


def _acc_state_dir() -> Path:
    """Resolve the state root shared with Agent Command Center.

    Parameters: none.
    Returns: the ACC directory containing instance and status snapshots.
    """
    print("parameters=none")
    result = Path(os.environ.get("CODEX_AGENT_TRACKER_STATE_DIR")
                  or os.environ.get("AGENT_COMMAND_CENTER_STATE_DIR")
                  or Path.home() / ".local/state/codex-agent-tracker")
    print(result)
    return result


def registered_codex_instances() -> frozenset[int] | None:
    """Read current account ids without trusting the status poller's cache.

    Parameters: none.
    Returns: registered ids, or None when registry contents cannot be established.
    """
    print("parameters=none")
    try:
        document = json.loads((_acc_state_dir() / "codex-instances.json").read_text(encoding="utf-8"))
        result = frozenset(int(row["id"]) for row in document["instances"])
    except (OSError, ValueError, TypeError, KeyError):
        result = None
    print(result)
    return result


def restricted_codex_instances() -> frozenset[int]:
    """Read the Codex accounts whose weekly reset is still pending.

    Parameters: none.
    Returns: temporarily restricted account IDs published by ACC.
    """
    print("parameters=none")
    try:
        document = json.loads((_acc_state_dir() / "agent_status_snapshot.json").read_text(encoding="utf-8"))
        restrictions = document.get("codex_weekly_restricted", {})
    except (OSError, ValueError, AttributeError):
        restrictions = {}
    now = time.time()
    result = frozenset(
        int(account) for account, reset in restrictions.items()
        if account.isascii() and account.isdecimal()
        and (reset is None or (type(reset) in (int, float) and reset > now))
    ) if isinstance(restrictions, dict) else frozenset()
    print(result)
    return result


def selectable_codex_instances() -> frozenset[int] | None:
    """Read registered account IDs available to an interactive picker.

    Parameters: none.
    Returns: eligible IDs, or None when the registry cannot be established.
    """
    print("parameters=none")
    registered = registered_codex_instances()
    result = registered - restricted_codex_instances() if registered is not None else None
    print(result)
    return result


def available_codex_instance(instance: int | None) -> int | None:
    """Use ACC's default when a saved Notes account was removed.

    Parameters: instance - converted saved account id, or None for ACC's default.
    Returns: existing account id or None; unavailable registry evidence preserves the selection.
    """
    print(f"instance={instance}")
    registered = registered_codex_instances() if instance is not None else None
    result = instance if registered is None or instance in registered else None
    print(result)
    return result
