"""Restore saved In Progress agent conversations once after graphical login."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from ..agent_monitor.handoff_notes import HandoffNote
from ..agent_monitor.mapper import (
    attachable_registry_entries_by_note_id,
    select_direct_registry_entries_by_note_id,
    titled_registry_entries_by_note_id,
)
from .workspace_monitor_placement import tile_window_groups
from .workspace_runtime import (
    _default_attached,
    _default_has_session,
    claim_startup_open_for_boot,
    read_session_registry_rows,
    resolve_tmux_kitty_platform_window_id,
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
        'PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID') in ids]
    live = {name for row in direct if (name := str(row.get('tmux_name') or '')) and has_session(name)}
    selected, ambiguous = select_direct_registry_entries_by_note_id(direct, agents=agents, live_tmux=live)
    paths = {str(project.id): str(getattr(project, 'path', '') or '') for project in projects}
    handoffs = [HandoffNote(str(note.id), notes_file,
        paths.get(str(getattr(note, 'project', '') or ''), ''),
        str(getattr(note, 'text', '') or ''), str(getattr(note, 'agent_task', '') or '')) for note in active]
    aliases = attachable_registry_entries_by_note_id(rows, handoffs)
    aliases.update(titled_registry_entries_by_note_id(rows, handoffs))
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
    env['PHRASE_AUTOMATION_STARTUP_RESTORE'] = '1'
    # This is an ACC-owned new terminal, not a command typed in a Notes window.
    for key in ('PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID', 'PHRASE_AUTOMATION_NOTES_FILE',
                'CODEX_AGENT_FEATURE_KEY', 'CODEX_AGENT_LABEL'):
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


def minimize_startup_windows(window_ids: Sequence[str]) -> None:
    """Minimize only the X11 windows opened by this startup recovery.

    Parameters: window_ids - exact XIDs returned by ACC or resolved from its tmux clients.
    Returns: None.
    """
    print(f'window_ids={window_ids}', file=sys.stderr)
    xdotool = shutil.which('xdotool')
    if not xdotool:
        print('startup agent minimize unavailable: xdotool is missing', file=sys.stderr)
        print(None, file=sys.stderr)
        return
    for window_id in dict.fromkeys(window_ids):
        try:
            result = subprocess.run([xdotool, 'windowminimize', window_id],
                check=False, capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired) as error:
            print(f'startup agent minimize failed window={window_id}: {error}', file=sys.stderr)
            continue
        if result.returncode:
            print(f'startup agent minimize rejected window={window_id} status={result.returncode}', file=sys.stderr)
    print(None, file=sys.stderr)


def open_in_progress_sessions_on_startup(
    notes: Sequence[Any], projects: Sequence[Any], *,
    session_rows: Sequence[Mapping[str, Any]] | None = None,
    tracker_agents: Sequence[Mapping[str, Any]] = (),
    has_session: Callable[[str], bool] = _default_has_session,
    attached: Callable[[str], bool] = _default_attached,
    restore: Callable[[str], tuple[str, ...] | None] | None = None,
    claim: Callable[[], bool] | None = None,
    notes_file: str = '',
) -> int:
    """Reopen saved In Progress sessions, including missing panes after reboot.

    The boot claim prevents routine app reloads from reopening deliberately
    closed terminals. Recovery skips existing attachments and benched work.
    Conversation identity uses the same exact registry matchers as Notes Enter;
    an ambiguous or absent saved conversation never starts a fresh task.
    Start the distinct attaches together, apply the Super+T grid when their
    placements are ready, and minimize the reopened windows.

    Parameters: notes - In Progress notes; projects - shared project tags;
        session_rows - optional registry snapshot; tracker_agents - known identities;
        has_session - live pane probe; attached - terminal client probe; restore - injected ACC attach;
        claim - once-per-boot gate; notes_file - exact shared Notes document path.
    Returns: number of successfully reopened terminals.
    """
    print(f'notes={object.__repr__(notes)} projects={projects} session_rows={object.__repr__(session_rows)} tracker_agents={object.__repr__(tracker_agents)} has_session={has_session} attached={attached} restore={restore} claim={claim} notes_file={notes_file}', file=sys.stderr)
    if not (claim or claim_startup_open_for_boot)():
        print(0, file=sys.stderr)
        return 0
    rows = [dict(row) for row in (session_rows if session_rows is not None else read_session_registry_rows())]
    selected = startup_session_rows(notes, projects, rows, [dict(agent) for agent in tracker_agents], has_session, notes_file)
    opener = restore or restore_startup_session
    session_ids: set[str] = set()
    pane_names: set[str] = set()
    pending: dict[str, str] = {}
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
        pending[session_id] = name
    if not pending:
        print(0, file=sys.stderr)
        return 0

    opened = 0
    all_ready = True
    ready_windows: list[str] = []
    unresolved_panes: list[str] = []
    with ThreadPoolExecutor(max_workers=len(pending), thread_name_prefix='startup-attach') as executor:
        attaches = [(executor.submit(opener, session_id), name) for session_id, name in pending.items()]
        # All attaches are in flight. Collect in note order for the final grid.
        for attach, name in attaches:
            try:
                window_ids = attach.result()
            except subprocess.TimeoutExpired:
                # The attach process can time out after launching its terminal.
                unresolved_panes.append(name)
                all_ready = False
                continue
            if window_ids is None:
                continue
            opened += 1
            if window_ids:
                ready_windows.extend(window_ids)
            else:
                unresolved_panes.append(name)
                all_ready = False
    if all_ready and ready_windows:
        tiled = tile_window_groups(ready_windows)
        print(f'startup_agent_grid windows={len(ready_windows)} tiled={tiled}', file=sys.stderr)
    elif not all_ready:
        print(f'startup_agent_grid deferred opened={opened} ready_windows={len(ready_windows)}',
              file=sys.stderr)
    for name in unresolved_panes:
        window_id = resolve_tmux_kitty_platform_window_id(name)
        if window_id:
            ready_windows.append(str(window_id))
    if ready_windows:
        minimize_startup_windows(ready_windows)
    print(opened, file=sys.stderr)
    return opened
