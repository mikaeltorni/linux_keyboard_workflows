"""Extract authoritative model ids from live ACC agent status rows.

ACC names each wrapped pane ``acc-<kind>-<session-id>``.  The parser keeps the
provider-specific Claude label mapping, while the other TUI families expose a
machine-readable model token in front of their bottom-row separator.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from functools import lru_cache

from .. import native


@dataclass(frozen=True)
class ObservedAgentModel:
    """One model reported by an agent's bottom status row.

    ``launch_model`` is the exact upstream id accepted by the ACC restore
    command. ``note_model`` is the shorter canonical id already used by the
    Phrase Automation notes menu.
    """

    kind: str
    launch_model: str
    note_model: str


def session_kind_from_tmux_name(session_name: str) -> str:
    """Return the ACC runtime kind encoded in ``acc-<kind>-<id>``.

    Args:
        session_name: A tmux session name.

    Returns:
        The runtime kind, or ``""`` for non-ACC/malformed names.
    """
    parts = (session_name or "").strip().split("-", 2)
    if len(parts) != 3 or parts[0] != "acc" or not parts[1] or not parts[2]:
        return ""
    return parts[1]


@lru_cache(maxsize=256)
def observe_agent_model(kind: str, pane_text: str) -> ObservedAgentModel | None:
    """Return the newest model status in a terminal.

    Parameters: kind - agent program; pane_text - terminal capture.
    Returns: the model, or None when none is shown or the kind is unknown.
    """
    print(f"kind={kind!r} pane_text=<{len(pane_text or '')} chars>", file=sys.stderr)
    found = native.call("observe_model", kind=kind or "", text=pane_text or "")
    result = ObservedAgentModel(**found) if found else None
    print(f"result={result}", file=sys.stderr)
    return result
