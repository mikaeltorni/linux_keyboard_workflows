"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/agent_monitor/mapper.py (SRP split): registry.

The facade mapper.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from typing import Any
from .handoff_notes import (
    HandoffNote,
    agent_project_paths,
    normalize_project_path,
    registry_project_paths,
)
from .stale_pane import (
    live_text_box_has_draft,
    live_text_box_present,
    pane_has_active_goal,
    pane_shows_agent_output,
    resolve_blocked_run_phase,
)
from .status import AgentRunPhase, AgentRunStatus
from .tmux_activity import (
    note_tmux_for_agent,
    note_tmux_for_registry_entry,
    resolve_tmux_session_for_agent,
    resolve_tmux_session_for_registry_entry,
)
from .tracker_state import (
    phrase_automation_link_from_agent,
    phrase_automation_link_from_registry,
)

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "mapper")


def select_direct_registry_entries_by_note_id(
    registry: list[dict[str, Any]],
    *,
    agents: list[dict[str, Any]] | None = None,
    live_tmux: set[str] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, tuple[str, ...]]]:
    """Select one stable direct registry identity per Phrase Automation note.

    Duplicate direct note links can remain after a note launches a replacement
    agent. Registry iteration order is not an identity: when duplicates exist,
    the active tracker's shared ``ACC_FEATURE_KEY`` wins. Without that
    exact match, one sole live tmux row is safe; multiple live or inactive rows
    remain ambiguous and are omitted.

    Args:
        registry: Agent Command Center session registry rows.
        agents: Current tracker agent rows used for exact feature-key matching.
        live_tmux: Currently live ``acc-*`` tmux session names.

    Returns:
        ``(selected, ambiguous)`` where ``selected`` maps note ids to one
        registry row and ``ambiguous`` maps unresolved note ids to candidate
        session identifiers for diagnostics.
    """
    live = set(live_tmux or set())
    candidates: dict[str, list[dict[str, _facade().Any]]] = {}
    for entry in registry:
        note_id, _notes_file = _facade().phrase_automation_link_from_registry(entry)
        if not note_id:
            continue
        if not str(entry.get("id") or entry.get("tmux_name") or "").strip():
            continue
        candidates.setdefault(note_id, []).append(entry)

    agents_by_note: dict[str, list[dict[str, _facade().Any]]] = {}
    for agent in agents or []:
        note_id, _notes_file = _facade().phrase_automation_link_from_agent(agent)
        if note_id:
            agents_by_note.setdefault(note_id, []).append(agent)

    selected: dict[str, dict[str, _facade().Any]] = {}
    ambiguous: dict[str, tuple[str, ...]] = {}
    for note_id, rows in candidates.items():
        if len(rows) == 1:
            selected[note_id] = rows[0]
            continue

        exact_rows: dict[str, dict[str, _facade().Any]] = {}
        for agent in agents_by_note.get(note_id, []):
            feature_key = str(agent.get("feature_key") or "").strip()
            kind = str(agent.get("kind") or "").strip()
            if not feature_key:
                continue
            for entry in rows:
                launch_env = entry.get("launch_env") or {}
                if not isinstance(launch_env, dict):
                    continue
                if (
                    str(launch_env.get("ACC_FEATURE_KEY") or "").strip()
                    != feature_key
                ):
                    continue
                if kind and str(entry.get("kind") or "").strip() != kind:
                    continue
                tmux_name = str(entry.get("tmux_name") or "").strip()
                if not bool(agent.get("active_turn")) and tmux_name not in live:
                    continue
                identity = str(entry.get("id") or tmux_name).strip()
                exact_rows[identity] = entry
        if len(exact_rows) == 1:
            selected[note_id] = next(iter(exact_rows.values()))
            continue

        live_rows = [
            entry
            for entry in rows
            if str(entry.get("tmux_name") or "").strip() in live
        ]
        if not exact_rows and len(live_rows) == 1:
            selected[note_id] = live_rows[0]
            continue

        ambiguous[note_id] = tuple(
            sorted(
                str(entry.get("id") or entry.get("tmux_name") or "").strip()
                for entry in rows
            )
        )
    return selected, ambiguous

def _linked_agents_by_note_id(
    agents: list[dict[str, Any]],
    selected_registry: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Return one tracker agent per direct note without relying on row order."""
    candidates: dict[str, list[dict[str, _facade().Any]]] = {}
    for agent in agents:
        note_id, _notes_file = _facade().phrase_automation_link_from_agent(agent)
        if note_id:
            candidates.setdefault(note_id, []).append(agent)

    selected: dict[str, dict[str, _facade().Any]] = {}
    for note_id, rows in candidates.items():
        registry_entry = selected_registry.get(note_id)
        if registry_entry is not None:
            launch_env = registry_entry.get("launch_env") or {}
            feature_key = (
                str(launch_env.get("ACC_FEATURE_KEY") or "").strip()
                if isinstance(launch_env, dict)
                else ""
            )
            kind = str(registry_entry.get("kind") or "").strip()
            exact = [
                agent
                for agent in rows
                if feature_key
                and str(agent.get("feature_key") or "").strip() == feature_key
                and (
                    not kind
                    or str(agent.get("kind") or "").strip() == kind
                )
            ]
            if len(exact) == 1:
                selected[note_id] = exact[0]
                continue
        active = [agent for agent in rows if bool(agent.get("active_turn"))]
        if len(active) == 1:
            selected[note_id] = active[0]
        elif len(rows) == 1:
            selected[note_id] = rows[0]
    return selected

def _unlinked_registry_commands(
    registry: list[dict[str, Any]],
) -> list[tuple[dict[str, Any], str]]:
    """Read each unlinked row's launch command once for every note to search.

    Parameters: registry - persisted Agent Command Center session rows.

    Returns: rows with an id and no note link, each with its command text.
    """
    print(f"registry={len(registry)}", file=sys.stderr)
    rows: list[tuple[dict[str, Any], str]] = []
    for entry in registry:
        note_id, _notes_file = _facade().phrase_automation_link_from_registry(entry)
        command = entry.get("launch_command") or []
        if note_id or not isinstance(command, list) or not str(entry.get("id") or "").strip():
            continue
        rows.append((entry, "\n".join(str(part) for part in command)))
    print(f"result=({len(rows)} rows)", file=sys.stderr)
    return rows


def attachable_registry_entries_by_note_id(
    registry: list[dict[str, Any]],
    handoff_notes: list[HandoffNote],
) -> dict[str, dict[str, Any]]:
    """Match pre-link ACC bookmarks to notes by exact prompt and project.

    Registry rows created before Phrase Automation link fields were persisted
    can outlive both tracker state and tmux panes across a reboot. A row is
    attachable only when its stored launch command contains one note's exact
    text, its project matches, and the match is one-to-one in both directions.

    Args:
        registry: Persisted Agent Command Center session rows.
        handoff_notes: Current in-progress notes with project paths and text.

    Returns:
        Note id to unambiguously matched registry row. Directly linked rows are
        excluded because their stable note ids take priority at the caller.
    """
    unlinked = _unlinked_registry_commands(registry)
    candidates_by_note: dict[str, list[dict[str, _facade().Any]]] = {}
    for handoff in handoff_notes:
        note_id = (handoff.note_id or "").strip()
        project_key = _facade().normalize_project_path(handoff.project_path)
        text = (handoff.text or "").strip()
        if not note_id or not project_key or not text:
            continue
        matches = [
            entry
            for entry, command_text in unlinked
            if text in command_text
            and project_key in _facade().registry_project_paths(entry)
        ]
        if matches:
            candidates_by_note[note_id] = matches

    unique_entries: dict[str, int] = {}
    for matches in candidates_by_note.values():
        if len(matches) == 1:
            entry_id = str(matches[0].get("id") or "").strip()
            unique_entries[entry_id] = unique_entries.get(entry_id, 0) + 1

    matched: dict[str, dict[str, _facade().Any]] = {}
    for note_id, matches in candidates_by_note.items():
        if len(matches) != 1:
            continue
        entry = matches[0]
        entry_id = str(entry.get("id") or "").strip()
        if unique_entries.get(entry_id) == 1:
            matched[note_id] = entry
    return matched

def titled_registry_entries_by_note_id(
    registry: list[dict[str, Any]],
    handoff_notes: list[HandoffNote],
) -> dict[str, dict[str, Any]]:
    """Recover opening links displaced onto an untitled duplicate note.

    A saved title is corroborating evidence, never an identity on its own.
    Require the same project, full launch prompt, and ACC summary, and reject
    collisions in either direction. A linked row can be shared for opening
    only when its current owner is an untitled copy of the same task (or no
    longer in progress). Neither the registry nor the notes document is edited.

    Args:
        registry: Persisted ACC session records, including inactive bookmarks.
        handoff_notes: Current notes with their previously published titles.

    Returns:
        Unambiguous note-to-session opening aliases. Callers must retain direct
        identities and must not synchronize metadata through these aliases.
    """
    # notes.__init__ loads workspace_runtime, which imports this mapper. Keep
    # the shared title parser lazy so a fresh monitor import is cycle-free.
    from ..notes.agent_title import split_acc_title

    notes_by_id = {note.note_id: note for note in handoff_notes}
    candidates: dict[str, list[dict[str, _facade().Any]]] = {}
    for note in handoff_notes:
        title = split_acc_title(note.agent_task)
        text = note.text.strip()
        project = _facade().normalize_project_path(note.project_path)
        if not title or not text or not project:
            continue
        for entry in registry:
            if not entry.get("id") or title[0] != str(entry.get("summary") or "").strip():
                continue
            if project not in _facade().registry_project_paths(entry):
                continue
            command = entry.get("launch_command")
            if not isinstance(command, list):
                continue
            # Match an entire prompt argument, optionally followed by the
            # launcher's instructions. Mentioning a task inside another prompt
            # or matching a few words is not proof of conversation ownership.
            prompts = [str(part).strip().removeprefix("/goal ") for part in command]
            if not any(
                prompt == text or prompt.startswith(text + "\n\n")
                for prompt in prompts
            ):
                continue
            owner_id, notes_file = _facade().phrase_automation_link_from_registry(entry)
            if owner_id:
                if owner_id == note.note_id:
                    continue
                if _facade().normalize_project_path(notes_file) != _facade().normalize_project_path(
                    note.notes_file
                ):
                    continue
                owner = notes_by_id.get(owner_id)
                if owner is not None and (
                    owner.text.strip() != text
                    or _facade().normalize_project_path(owner.project_path) != project
                    or owner.agent_task.strip()
                ):
                    continue
            candidates.setdefault(note.note_id, []).append(entry)

    # Count all claims, including notes with multiple candidates: a competing
    # ambiguous claim must not make another note's match appear unique.
    claimants: dict[str, set[str]] = {}
    for note_id, entries in candidates.items():
        for entry in entries:
            claimants.setdefault(str(entry["id"]), set()).add(note_id)
    return {
        note_id: entries[0]
        for note_id, entries in candidates.items()
        if len(entries) == 1 and len(claimants[str(entries[0]["id"])]) == 1
    }

