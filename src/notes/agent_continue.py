"""Type ``continue`` into one finished agent's own tmux window.

Pressing ``R`` on a Done note arms a *continue-resume* schedule: when the
note's coding-agent CLI next resets its rate limit, the scheduler does not
launch a fresh agent — it types ``continue`` straight into the tmux session
that note already owns, so the original conversation (worktree, context,
in-flight plan) picks up exactly where it stopped.

Design notes:
    - Targeting is by tmux session name resolved from the Agent Command Center
      session registry, never by focused window: keystrokes land in that one
      pane even while the user types elsewhere.
    - Harness quirks live in :data:`HARNESS_ENTER_DELAY_SECONDS`. Every shipped
      TUI harness (Claude Code especially) debounces fast input as a paste, so
      the submitting ``Enter`` is sent as a *separate* ``send-keys`` call after
      a short settle delay; otherwise the prompt keeps the text as an unsent
      draft.
    - All I/O is injectable so unit tests drive the shipped argv builders
      without tmux, and so the evdev hotkey thread never blocks on subprocess.
"""

from __future__ import annotations

import shutil
import subprocess
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from ..agent_monitor.launches import select_direct_registry_entries_by_note_id
from ..agent_monitor.tracker_state import phrase_automation_link_from_registry
from .workspace_runtime import has_tmux_session, read_session_registry_rows

#: Text submitted to a finished agent to resume its own conversation.
CONTINUE_TEXT = "continue"
#: Settle delay between the literal text and the submitting Enter.
DEFAULT_ENTER_DELAY_SECONDS = 0.45
#: Per-harness overrides; Claude Code needs the longest paste-debounce window.
HARNESS_ENTER_DELAY_SECONDS: Mapping[str, float] = {
    "claude": 0.9,
    "codex": 0.6,
    "grok": 0.6,
    "oa": 0.6,
}


def enter_delay_for_harness(harness: str | None) -> float:
    """Return the text→Enter settle delay for one agent harness.

    Args:
        harness: Note harness id (``claude``/``codex``/``grok``/``oa``), or
            ``None`` when unknown.

    Returns:
        Delay in seconds; the conservative default when unknown.
    """
    key = (harness or "").strip().lower()
    return float(HARNESS_ENTER_DELAY_SECONDS.get(key, DEFAULT_ENTER_DELAY_SECONDS))


def continue_argv(session: str, text: str = CONTINUE_TEXT) -> tuple[list[str], list[str]]:
    """Build the two tmux commands that type and then submit ``text``.

    Args:
        session: Target tmux session name.
        text: Literal text to type into that session's active pane.

    Returns:
        ``(type_argv, submit_argv)``. ``-l`` keeps the text literal (no tmux
        key-name parsing), and the target is the session's active pane only.
    """
    target = str(session)
    return (
        ["tmux", "send-keys", "-t", target, "-l", "--", str(text)],
        ["tmux", "send-keys", "-t", target, "Enter"],
    )


def note_has_registry_link(
    note_id: str,
    *,
    session_rows: Sequence[Mapping[str, Any]] | None = None,
) -> bool:
    """Return whether any session-registry row was launched from this note.

    Cheap pre-check for the grabbed evdev hotkey thread: it reads the registry
    file only and never probes tmux, so arming ``R`` on a Done note can refuse
    instantly for a note that never owned an agent window. Liveness of the
    window is re-checked properly by :func:`resolve_note_tmux_session` when the
    schedule actually fires.

    Args:
        note_id: Stable notes id linked through the launch environment.
        session_rows: Injectable registry rows (tests).

    Returns:
        ``True`` when a registry row carries this note id.
    """
    wanted = (note_id or "").strip()
    if not wanted:
        return False
    rows = session_rows if session_rows is not None else read_session_registry_rows()
    return any(
        phrase_automation_link_from_registry(dict(row))[0] == wanted for row in rows
    )


def resolve_note_tmux_session(
    note_id: str,
    *,
    session_rows: Sequence[Mapping[str, Any]] | None = None,
    tracker_agents: Sequence[Mapping[str, Any]] | None = None,
    has_session: Callable[[str], bool] = has_tmux_session,
    logger=None,
) -> str | None:
    """Return the live tmux session a note's agent is running in.

    Uses the shared disambiguating selector so a note that once relaunched a
    replacement agent resolves to the surviving live session rather than a
    stale duplicate registry row.

    Args:
        note_id: Stable notes id linked through the launch environment.
        session_rows: Injectable registry rows (tests).
        tracker_agents: Injectable tracker agent rows for exact feature-key
            disambiguation.
        has_session: Injectable tmux liveness probe.
        logger: Optional centralized project logger.

    Returns:
        The tmux session name, or ``None`` when the note has no live window.
    """
    wanted = (note_id or "").strip()
    if not wanted:
        return None
    rows = [
        dict(row)
        for row in (
            session_rows if session_rows is not None else read_session_registry_rows()
        )
    ]
    live_tmux = {
        name
        for row in rows
        if (name := str(row.get("tmux_name") or "").strip()) and has_session(name)
    }
    selected, ambiguous = select_direct_registry_entries_by_note_id(
        rows,
        agents=[dict(agent) for agent in tracker_agents or []],
        live_tmux=live_tmux,
    )
    row = selected.get(wanted)
    name = str(row.get("tmux_name") or "").strip() if row else ""
    if not name or name not in live_tmux:
        if logger is not None:
            logger.info(
                "agent_continue.py:session_unresolved",
                note_id=wanted,
                ambiguous=wanted in ambiguous,
                candidates=len(rows),
            )
        return None
    return name


def send_continue_to_session(
    session: str,
    *,
    harness: str | None = None,
    text: str = CONTINUE_TEXT,
    run: Callable[..., subprocess.CompletedProcess[Any]] = subprocess.run,
    sleep: Callable[[float], None] = time.sleep,
    which: Callable[[str], str | None] = shutil.which,
    logger=None,
) -> bool:
    """Type ``text`` into one tmux session and submit it with Enter.

    Only that session's active pane receives input; the focused window and
    every other agent are untouched.

    Args:
        session: Target tmux session name.
        harness: Note harness id, selecting the Enter settle delay.
        text: Literal text to type (defaults to ``continue``).
        run: Injectable subprocess runner.
        sleep: Injectable sleep used for the paste-debounce settle.
        which: Injectable executable lookup.
        logger: Optional centralized project logger.

    Returns:
        ``True`` when both tmux calls succeeded.
    """
    name = (session or "").strip()
    if not name:
        return False
    if not which("tmux"):
        if logger is not None:
            logger.warn("agent_continue.py:tmux_missing", session=name)
        return False
    type_argv, submit_argv = continue_argv(name, text)
    try:
        typed = run(
            type_argv,
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if getattr(typed, "returncode", 1) != 0:
            if logger is not None:
                logger.warn(
                    "agent_continue.py:type_failed",
                    session=name,
                    returncode=getattr(typed, "returncode", None),
                )
            return False
        sleep(enter_delay_for_harness(harness))
        submitted = run(
            submit_argv,
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError as error:  # tmux vanished mid-flight
        if logger is not None:
            logger.warn("agent_continue.py:send_error", session=name, error=str(error))
        return False
    ok = getattr(submitted, "returncode", 1) == 0
    if logger is not None:
        logger.info(
            "agent_continue.py:continue_sent",
            session=name,
            harness=harness,
            text=text,
            ok=ok,
        )
    return ok


def continue_note_agent(
    note_id: str,
    *,
    harness: str | None = None,
    text: str = CONTINUE_TEXT,
    session_rows: Sequence[Mapping[str, Any]] | None = None,
    tracker_agents: Sequence[Mapping[str, Any]] | None = None,
    has_session: Callable[[str], bool] = has_tmux_session,
    run: Callable[..., subprocess.CompletedProcess[Any]] = subprocess.run,
    sleep: Callable[[float], None] = time.sleep,
    which: Callable[[str], str | None] = shutil.which,
    logger=None,
) -> str | None:
    """Resolve a note's own agent window and type ``continue`` into it.

    Args:
        note_id: Stable notes id linked through the launch environment.
        harness: Note harness id, selecting the Enter settle delay.
        text: Literal text to type (defaults to ``continue``).
        session_rows: Injectable registry rows (tests).
        tracker_agents: Injectable tracker agent rows (tests).
        has_session: Injectable tmux liveness probe.
        run: Injectable subprocess runner.
        sleep: Injectable sleep.
        which: Injectable executable lookup.
        logger: Optional centralized project logger.

    Returns:
        The tmux session that was resumed, or ``None`` when the note has no
        live window or the keystrokes could not be delivered.
    """
    session = resolve_note_tmux_session(
        note_id,
        session_rows=session_rows,
        tracker_agents=tracker_agents,
        has_session=has_session,
        logger=logger,
    )
    if session is None:
        return None
    ok = send_continue_to_session(
        session,
        harness=harness,
        text=text,
        run=run,
        sleep=sleep,
        which=which,
        logger=logger,
    )
    return session if ok else None
