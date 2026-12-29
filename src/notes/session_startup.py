"""Restore saved In Progress agent conversations once after graphical login."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from ..agent_monitor.handoff_notes import HandoffNote
from ..agent_monitor.launches import (
    recovered_registry_entries_by_note_id,
    select_direct_registry_entries_by_note_id,
)
from .workspace_monitor_placement import tile_window_groups
from .workspace_runtime import (
    _default_attached,
    _default_has_session,
    claim_startup_open_for_boot,
    read_session_registry_rows,
)


def startup_session_rows(
    notes: Sequence[Any], projects: Sequence[Any], rows: list[dict],
    agents: list[dict], has_session: Callable[[str], bool], notes_file: str,
) -> list[dict]:
    """Select exact saved conversations for unbenched In Progress notes.

    Parameters: notes - current In Progress list; projects - shared projects; rows - registry snapshot;
        agents - tracker identities; has_session - live pane probe; notes_file - exact Notes linkage path.
    Returns: unambiguous registry entries in current note order.
    """
    print(f'notes={object.__repr__(notes)} projects={projects} rows={object.__repr__(rows)} agents={object.__repr__(agents)} has_session={has_session} notes_file={notes_file}', file=sys.stderr)
    active = [note for note in notes if getattr(note, 'benched', False) is not True]
    ids = {str(note.id) for note in active}
    direct = [row for row in rows if (row.get('launch_env') or {}).get(
        'KBW_IN_PROGRESS_NOTE_ID') in ids]
    live = {name for row in direct if (name := str(row.get('tmux_name') or '')) and has_session(name)}
    selected, ambiguous = select_direct_registry_entries_by_note_id(direct, agents=agents, live_tmux=live)
    paths = {str(project.id): str(getattr(project, 'path', '') or '') for project in projects}
    handoffs = [HandoffNote(str(note.id), notes_file,
        paths.get(str(getattr(note, 'project', '') or ''), ''),
        str(getattr(note, 'text', '') or ''), str(getattr(note, 'agent_task', '') or '')) for note in active]
    aliases, titled = recovered_registry_entries_by_note_id(rows, handoffs)
    aliases.update(titled)
    for note_id, row in aliases.items():
        if note_id not in selected and note_id not in ambiguous:
            selected[note_id] = row
    result = [selected[str(note.id)] for note in active if str(note.id) in selected]
    print(object.__repr__(result), file=sys.stderr)
    return result


def parse_startup_ready_windows(output: str) -> tuple[str, ...]:
    """Read the XIDs confirmed by the ACC startup attach process.

    Parameters: output - ACC standard output, including optional diagnostic lines.
    Returns: Window ID strings, or an empty tuple if readiness is unconfirmed.
    """
    print(f'output={object.__repr__(output)}', file=sys.stderr)
    prefix = 'ACC_STARTUP_READY_WINDOWS='
    for line in output.splitlines():
        if line.startswith(prefix):
            ids = tuple(line.removeprefix(prefix).split())
            if all(xid.isascii() and xid.isdecimal() and xid.lstrip('0') for xid in ids):
                print(ids, file=sys.stderr)
                return ids
    print((), file=sys.stderr)
    return ()


def restore_startup_session(session_id: str) -> tuple[str, ...] | None:
    """Reopen one exact saved conversation through ACC’s public attach command.

    Parameters: session_id - validated registry identity to restore.
    Returns: placed XIDs, an empty tuple if launch succeeded without confirmed
        placement, or None if ACC failed to launch. A timed-out attach raises.
    """
    print(f'session_id={session_id}', file=sys.stderr)
    env = dict(os.environ)
    env['KBW_STARTUP_RESTORE'] = '1'
    # This is an ACC-owned new terminal, not a command typed in a Notes window.
    for key in ('KBW_IN_PROGRESS_NOTE_ID', 'KBW_NOTES_FILE',
                'ACC_FEATURE_KEY', 'ACC_LABEL'):
        env.pop(key, None)
    try:
        response = subprocess.run(['agent-command-center', 'sessions', 'attach', session_id],
            env=env, check=False, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, errors='replace', timeout=40)
        result = parse_startup_ready_windows(response.stdout) if response.returncode == 0 else None
    except OSError:
        result = None
    print(result, file=sys.stderr)
    return result


STARTUP_NETWORK_DEADLINE_S = 120.0
STARTUP_NETWORK_POLL_S = 2.0
STARTUP_NETWORK_PROBE_TIMEOUT_S = 3.0
# Stable public endpoints: a successful connect proves both DNS resolution and
# outbound TCP, the two things an agent's cold-start sign-in refresh needs.
_STARTUP_NETWORK_CANDIDATES = (
    ("one.one.one.one", 443),
    ("dns.google", 443),
    ("example.com", 80),
)


def probe_startup_network(
    candidates: Sequence[tuple[str, int]] = _STARTUP_NETWORK_CANDIDATES,
    timeout_s: float = STARTUP_NETWORK_PROBE_TIMEOUT_S,
) -> bool:
    """Report whether DNS resolution and an outbound TCP connect succeed.

    Parameters: candidates - host/port pairs tried in order; timeout_s - per-attempt connect timeout.
    Returns: True when any candidate connects, False when every attempt fails.
    """
    print(f"candidates={candidates} timeout_s={timeout_s}", file=sys.stderr)
    for host, port in candidates:
        try:
            with socket.create_connection((host, port), timeout=timeout_s):
                print(True, file=sys.stderr)
                return True
        except OSError:
            continue
    print(False, file=sys.stderr)
    return False


def wait_for_startup_network(
    *,
    deadline_s: float = STARTUP_NETWORK_DEADLINE_S,
    poll_s: float = STARTUP_NETWORK_POLL_S,
    probe: Callable[[], bool] = probe_startup_network,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> bool:
    """Wait until the network answers or the bounded deadline passes.

    Parameters: deadline_s - maximum total wait; poll_s - delay between probes;
        probe - connectivity check; clock - monotonic time source; sleep - delay function.
    Returns: True when the probe succeeded, False when the deadline passed first.
    """
    print(f"deadline_s={deadline_s} poll_s={poll_s} probe={probe} clock={clock} sleep={sleep}", file=sys.stderr)
    deadline = clock() + deadline_s
    while True:
        if probe():
            print(True, file=sys.stderr)
            return True
        remaining = deadline - clock()
        if remaining <= 0:
            print(False, file=sys.stderr)
            return False
        sleep(min(poll_s, remaining))


def open_in_progress_sessions_on_startup(
    notes: Sequence[Any], projects: Sequence[Any], *,
    session_rows: Sequence[Mapping[str, Any]] | None = None,
    tracker_agents: Sequence[Mapping[str, Any]] = (),
    has_session: Callable[[str], bool] = _default_has_session,
    attached: Callable[[str], bool] = _default_attached,
    restore: Callable[[str], tuple[str, ...] | None] | None = None,
    claim: Callable[[], bool] | None = None,
    await_network: Callable[[], bool] | None = None,
    notes_file: str = '',
) -> int:
    """Reopen saved In Progress sessions, including missing panes after reboot.

    The boot claim prevents routine app reloads from reopening deliberately
    closed terminals. Recovery skips existing attachments and benched work.
    Conversation identity uses the same exact registry matchers as Notes Enter;
    an ambiguous or absent saved conversation never starts a fresh task.
    Start the distinct attaches together, apply the Super+T grid when their
    placements are ready, and preserve the visibility chosen by ACC.

    Parameters: notes - In Progress notes; projects - shared project tags;
        session_rows - optional registry snapshot; tracker_agents - known identities;
        has_session - live pane probe; attached - terminal client probe; restore - injected ACC attach;
        claim - once-per-boot gate; await_network - readiness gate waited on before launching,
        defaulting to the bounded network wait; notes_file - exact shared Notes document path.
    Returns: number of successfully reopened terminals.
    """
    print(f'notes={object.__repr__(notes)} projects={projects} session_rows={object.__repr__(session_rows)} tracker_agents={object.__repr__(tracker_agents)} has_session={has_session} attached={attached} restore={restore} claim={claim} await_network={await_network} notes_file={notes_file}', file=sys.stderr)
    if not (claim or claim_startup_open_for_boot)():
        print(0, file=sys.stderr)
        return 0
    rows = [dict(row) for row in (session_rows if session_rows is not None else read_session_registry_rows())]
    selected = startup_session_rows(notes, projects, rows, [dict(agent) for agent in tracker_agents], has_session, notes_file)
    opener = restore or restore_startup_session
    session_ids: set[str] = set()
    pane_names: set[str] = set()
    pending: list[str] = []
    for row in selected:
        session_id = str(row.get('id') or '')
        name = str(row.get('tmux_name') or '')
        if not session_id or session_id in session_ids or name in pane_names:
            continue
        session_ids.add(session_id)
        if name:
            pane_names.add(name)
            if has_session(name) and attached(name):
                continue
        pending.append(session_id)
    if not pending:
        print(0, file=sys.stderr)
        return 0

    # Restored agents sign in over the network at cold start (Vibe's OIDC
    # refresh fails while DNS is still down after boot and leaves its sign-in
    # screen up), so wait for connectivity before launching anything. The wait
    # is bounded: an offline boot still restores after the deadline.
    (await_network or wait_for_startup_network)()

    opened = 0
    all_ready = True
    ready_windows: list[str] = []
    with ThreadPoolExecutor(max_workers=len(pending), thread_name_prefix='startup-attach') as executor:
        attaches = [executor.submit(opener, session_id) for session_id in pending]
        # All attaches are in flight. Collect in note order for the final grid.
        for attach in attaches:
            try:
                window_ids = attach.result()
            except subprocess.TimeoutExpired:
                # The attach process can time out after launching its terminal.
                all_ready = False
                continue
            if window_ids is None:
                continue
            opened += 1
            if window_ids:
                ready_windows.extend(window_ids)
            else:
                all_ready = False
    if all_ready and ready_windows:
        tiled = tile_window_groups(ready_windows)
        print(f'startup_agent_grid windows={len(ready_windows)} tiled={tiled}', file=sys.stderr)
    elif not all_ready:
        print(f'startup_agent_grid deferred opened={opened} ready_windows={len(ready_windows)}',
              file=sys.stderr)
    print(opened, file=sys.stderr)
    return opened
