"""Resolve saved Notes login choices against ACC's authoritative registry."""

from __future__ import annotations

import json
import os
from pathlib import Path


def registered_codex_instances() -> frozenset[int] | None:
    """Read current account ids without trusting the status poller's cache.

    Parameters: none.
    Returns: registered ids, or None when registry contents cannot be established.
    """
    print("parameters=none")
    state = (os.environ.get("CODEX_AGENT_TRACKER_STATE_DIR")
             or os.environ.get("AGENT_COMMAND_CENTER_STATE_DIR")
             or str(Path.home() / ".local/state/codex-agent-tracker"))
    try:
        document = json.loads((Path(state) / "codex-instances.json").read_text())
        result = frozenset(int(row["id"]) for row in document["instances"])
    except (OSError, ValueError, TypeError, KeyError):
        result = None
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
