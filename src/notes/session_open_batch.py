"""Pure planning helpers for batched in-progress session (window) reopen.

Bulk reopen (Ctrl+Shift+R) and single reopen (Enter) both restore agent
terminals onto their project's configured workspace. Selecting a workspace is
global desktop state, so launches that target *different* workspaces must not
interleave — but launches that target the *same* workspace can all be spawned
after one switch. This module owns that ordering decision as pure data so the
I/O-heavy mixin stays thin and the policy stays testable.

Components:
    - SessionOpenJob: one note's attach parameters plus its parsed placement.
    - WorkspaceBatch: jobs that share a destination workspace.
    - parse_placement: workspace/monitor/tile out of a launch env mapping.
    - build_session_open_jobs: raw hotkey-thread tuples -> parsed jobs.
    - plan_workspace_batches: jobs -> ordered per-workspace batches.

Usage:
    jobs = build_session_open_jobs(raw_tuples)
    for batch in plan_workspace_batches(jobs):
        switch_to_workspace(batch.workspace)
        for job in batch.jobs:
            launch(job)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable, Mapping, Sequence

from .workspace_monitor_placement import normalize_monitor, normalize_tile_mode
from .workspace_runtime import (
    PHRASE_AUTOMATION_MONITOR_ENV,
    PHRASE_AUTOMATION_TILE_ENV,
    PHRASE_AUTOMATION_WORKSPACE_ENV,
    normalize_workspace,
)

__all__ = [
    "SessionOpenJob",
    "WorkspaceBatch",
    "parse_placement",
    "build_session_open_jobs",
    "plan_workspace_batches",
]

# Raw tuple shape captured on the hotkey thread before any parsing.
RawSessionJob = tuple[str, str, str | None, str, dict[str, str] | None]


@dataclass(frozen=True)
class SessionOpenJob:
    """One session window to focus or launch, with placement already parsed.

    Attributes:
        note_id: In-progress note id being opened.
        session_id: Agent Command Center registry id for ``sessions attach``.
        tmux_name: Live ``acc-*`` tmux name, or ``None`` when not running.
        path: Working directory used when a fresh attach must be launched.
        env: Launch environment captured for the note (placement included).
        workspace: Destination workspace (1-based), or ``None`` when unset.
        monitor: Destination monitor (1-based), or ``None`` when unset.
        tile: Half-tile mode name, or ``None`` when unset.
    """

    note_id: str
    session_id: str
    tmux_name: str | None
    path: str
    env: dict[str, str] | None
    workspace: int | None
    monitor: int | None
    tile: str | None


@dataclass(frozen=True)
class WorkspaceBatch:
    """Jobs that all launch on one workspace, after a single switch.

    Attributes:
        workspace: The shared destination workspace, or ``None`` for jobs with
            no configured workspace (they launch wherever the user already is).
        jobs: Jobs in their original capture order.
    """

    workspace: int | None
    jobs: tuple[SessionOpenJob, ...]


def parse_placement(
    env: Mapping[str, str] | None,
    *,
    note_id: str = "",
    on_invalid: Callable[[str, str, str], None] | None = None,
) -> tuple[int | None, int | None, str | None]:
    """Read workspace/monitor/tile placement out of a launch environment.

    Args:
        env: Launch env mapping produced by ``build_workspace_launch_env``.
        note_id: Note id echoed to ``on_invalid`` for log context.
        on_invalid: Called as ``(field, raw_value, note_id)`` whenever a stored
            value cannot be normalized; the field is then dropped.

    Returns:
        ``(workspace, monitor, tile)`` with ``None`` for absent or invalid
        entries.
    """
    values = dict(env or {})

    def _parse(field: str, key: str, convert):
        raw = values.get(key)
        if not raw:
            return None
        try:
            return convert(raw)
        except (TypeError, ValueError):
            if on_invalid is not None:
                on_invalid(field, raw, note_id)
            return None

    workspace = _parse(
        "workspace", PHRASE_AUTOMATION_WORKSPACE_ENV, lambda raw: normalize_workspace(int(raw))
    )
    monitor = _parse(
        "monitor", PHRASE_AUTOMATION_MONITOR_ENV, lambda raw: normalize_monitor(int(raw))
    )
    tile = _parse("tile", PHRASE_AUTOMATION_TILE_ENV, normalize_tile_mode)
    return workspace, monitor, tile


def build_session_open_jobs(
    raw_jobs: Iterable[RawSessionJob],
    *,
    on_invalid: Callable[[str, str, str], None] | None = None,
) -> list[SessionOpenJob]:
    """Parse hotkey-thread job tuples into placement-resolved jobs.

    Args:
        raw_jobs: ``(note_id, session_id, tmux_name, path, env)`` tuples.
        on_invalid: Forwarded to :func:`parse_placement` for log callbacks.

    Returns:
        One :class:`SessionOpenJob` per tuple, in the given order.
    """
    jobs: list[SessionOpenJob] = []
    for note_id, session_id, tmux_name, path, env in raw_jobs:
        workspace, monitor, tile = parse_placement(
            env, note_id=note_id, on_invalid=on_invalid
        )
        jobs.append(
            SessionOpenJob(
                note_id=note_id,
                session_id=session_id,
                tmux_name=tmux_name,
                path=path,
                env=env,
                workspace=workspace,
                monitor=monitor,
                tile=tile,
            )
        )
    return jobs


def plan_workspace_batches(
    jobs: Sequence[SessionOpenJob],
) -> list[WorkspaceBatch]:
    """Group jobs so each destination workspace is switched to exactly once.

    Jobs keep their capture order inside a batch, and batches keep the order in
    which their workspace was first seen, so the user still ends up on the
    workspace of the last note in the list. Every job for one workspace can
    then be spawned back to back after a single ``switch_to_workspace`` call
    instead of one switch per window.

    Args:
        jobs: Placement-resolved jobs, in capture order.

    Returns:
        One :class:`WorkspaceBatch` per distinct workspace, first-seen first.
    """
    order: list[int | None] = []
    grouped: dict[int | None, list[SessionOpenJob]] = {}
    for job in jobs:
        if job.workspace not in grouped:
            grouped[job.workspace] = []
            order.append(job.workspace)
        grouped[job.workspace].append(job)
    return [
        WorkspaceBatch(workspace=workspace, jobs=tuple(grouped[workspace]))
        for workspace in order
    ]
