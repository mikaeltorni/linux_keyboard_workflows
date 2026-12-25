"""What a captured agent terminal shows, read by the native library."""

from __future__ import annotations

import sys
from functools import lru_cache
from typing import Any

from .. import native
from .status import AgentRunPhase


@lru_cache(maxsize=256)
def pane_facts(pane_text: str) -> dict[str, Any]:
    """Read one capture once, however many questions follow.

    Parameters: pane_text - terminal capture.
    Returns: shared facts, which callers must not modify.
    """
    print(f"pane_text=<{len(pane_text)} chars>", file=sys.stderr)
    result = native.call("read_pane", text=pane_text)
    print(f"fingerprint={result['fingerprint']}", file=sys.stderr)
    return result


def strip_pane_styling(pane_text: str) -> str:
    """Remove colours, and with them the dim hint in an empty input box.

    Parameters: pane_text - terminal capture.
    Returns: plain text.
    """
    print(f"pane_text=<{len(pane_text or '')} chars>", file=sys.stderr)
    result = native.call("plain_pane", text=pane_text or "")
    print(f"result={result!r}"[:200], file=sys.stderr)
    return result


def live_text_box_draft_text(pane_text: str) -> str:
    """Return the text typed into the live input box.

    Parameters: pane_text - terminal capture.
    Returns: the draft without its prompt glyph, or "" when empty or absent.
    """
    print(f"pane_text=<{len(pane_text or '')} chars>", file=sys.stderr)
    result = pane_facts(pane_text or "")["draft"]
    print(f"result={result!r}"[:200], file=sys.stderr)
    return result


def live_text_box_has_draft(pane_text: str) -> bool:
    """Return whether the live input box holds typed text.

    Parameters: pane_text - terminal capture.
    Returns: whether there is a draft.
    """
    print(f"pane_text=<{len(pane_text or '')} chars>", file=sys.stderr)
    result = bool(pane_facts(pane_text or "")["draft"])
    print(f"result={result!r}"[:200], file=sys.stderr)
    return result


def live_text_box_present(pane_text: str) -> bool:
    """Return whether a live input box is visible, empty or not.

    Parameters: pane_text - terminal capture.
    Returns: whether the agent waits at its prompt.
    """
    print(f"pane_text=<{len(pane_text or '')} chars>", file=sys.stderr)
    result = pane_facts(pane_text or "")["text_box"]
    print(f"result={result!r}"[:200], file=sys.stderr)
    return result


def strip_live_text_box_draft(pane_text: str) -> str:
    """Empty the live input box, so typing does not look like agent activity.

    Parameters: pane_text - terminal capture.
    Returns: the capture with a bare prompt.
    """
    print(f"pane_text=<{len(pane_text or '')} chars>", file=sys.stderr)
    result = pane_facts(pane_text or "")["without_draft"]
    print(f"result={result!r}"[:200], file=sys.stderr)
    return result


def pane_has_active_goal(pane_text: str) -> bool:
    """Return whether Claude's session goal is active.

    Parameters: pane_text - terminal capture.
    Returns: whether a goal status is shown.
    """
    print(f"pane_text=<{len(pane_text or '')} chars>", file=sys.stderr)
    result = pane_facts(pane_text or "")["goal"]
    print(f"result={result!r}"[:200], file=sys.stderr)
    return result


def pane_shows_agent_output(pane_text: str) -> bool:
    """Return whether the agent has written anything beyond its welcome.

    Parameters: pane_text - terminal capture.
    Returns: whether agent output is visible.
    """
    print(f"pane_text=<{len(pane_text or '')} chars>", file=sys.stderr)
    result = pane_facts(pane_text or "")["output"]
    print(f"result={result!r}"[:200], file=sys.stderr)
    return result


def interrupted_pane_message(pane_text: str) -> str | None:
    """Return the interruption banner directly above the input box.

    Parameters: pane_text - terminal capture.
    Returns: the banner, or None when newer content hides it.
    """
    print(f"pane_text=<{len(pane_text or '')} chars>", file=sys.stderr)
    result = pane_facts(pane_text or "")["interrupted"]
    print(f"result={result!r}"[:200], file=sys.stderr)
    return result


def stale_pane_message(pane_text: str) -> str | None:
    """Return the first message that blocks the run.

    Parameters: pane_text - terminal capture.
    Returns: the message, or None.
    """
    print(f"pane_text=<{len(pane_text or '')} chars>", file=sys.stderr)
    result = pane_facts(pane_text or "")["stopped"]
    print(f"result={result!r}"[:200], file=sys.stderr)
    return result


def agent_run_phase_from_tracker(agent: dict) -> str:
    """Return the ACC-published ``run_phase`` string when present."""
    return str(agent.get("run_phase") or "").strip().upper()


def resolve_blocked_run_phase(
    agent: dict,
    *,
    pane_text: str = "",
) -> AgentRunPhase | None:
    """Resolve current blocked UI while respecting newer native start evidence.

    Parameters: agent - ACC tracker record; pane_text - live capture for banner verification.
    Returns: blocked phase or None after resumed work.
    """
    print(f"agent={agent} pane_text={pane_text}")
    # Import at call time: mapper owns timestamp parsing and imports this
    # pane parser while loading its dispatch path.
    from .mapper import parse_iso_timestamp

    interrupted_at = parse_iso_timestamp(agent.get("interrupted_at") or agent.get("stopped_at"))
    started_at = parse_iso_timestamp(agent.get("active_started_at"))
    resumed = bool(interrupted_at and started_at and started_at > interrupted_at)
    published = agent_run_phase_from_tracker(agent)
    live_interrupted = interrupted_pane_message(pane_text) is not None
    native_interrupted = parse_iso_timestamp(agent.get("native_interrupted_at")) is not None
    result = None
    if not resumed and (native_interrupted or live_interrupted or (published == AgentRunPhase.INTERRUPTED.value and not pane_text)):
        result = AgentRunPhase.INTERRUPTED
    elif published == AgentRunPhase.STOPPED.value or stale_pane_message(pane_text) is not None:
        result = AgentRunPhase.STOPPED
    print(result)
    return result
