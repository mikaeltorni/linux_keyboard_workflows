"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_projects.py (SRP split): step.

The facade notes_mode_projects.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

from pathlib import Path
from collections.abc import (
    Callable,
    Mapping,
    Sequence,
)
from ..notes.copy_notifier import (
    estimate_export_tokens,
)
from ..notes.job_queue import (
    KIND_EXPORT_COMPRESS,
    KIND_PROJECT_PROMPT,
)
from ..notes.project_system_prompt import (
    ProjectPromptProgress,
    ProjectPromptResult,
)
from ..notes.project_export import (
    ProjectExportCompressProgress,
    ProjectExportCompressResult,
    count_project_notes_by_status,
    format_project_export,
)
from ..openrouter_client import (
    STATUS_OK,
)
from ..notes.notes_store import (
    GithubActivityEntry,
    NoteEntry,
    NotesStore,
    ProjectCompletion,
    ProjectEntry,
)
from ..notes.project_rename import (
    ProjectRenameResult,
    normalize_project_name,
)
from ..notes.browse_filter import (
    FILTER_NONE,
    _matches_or_dimension,
)
from ..notes.primary_monitor import resolve_primary_monitor
from ..notes.acc_projects import effective_workspace
from ..notes.workspace_runtime import (
    build_workspace_launch_env,
    monitor_label,
    tile_label,
    workspace_label,
)
from ..overlay.notes_display import (
    FORK_FG_END,
    FORK_FG_MARKER,
    STAR_FG_END,
    STAR_FG_MARKER,
    format_default_monitor_label,
    format_progress_bar,
    project_row_prefix,
)
from .notes_mode_constants import (
    CONFIRM_OVERLAY_COLOR,
    PROJECT_EXPORT_OVERLAY_COLOR,
    PROJECT_PROMPT_OVERLAY_COLOR,
    RouteDecision,
    _MENU_PROGRESS_BAR_WIDTH,
    _color_hex,
    _join_hint_segments,
)

import importlib as _importlib


def _facade():
    """Return the facade module hotkey.notes_mode_projects (lazy import avoids a cycle).

    Parameters: none.
    Returns: the hotkey.notes_mode_projects module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'notes_mode_projects')


def _impl_NotesProjectsMixin__toggle_project_hidden(self, project_id: str):
    """Toggle the footer-hidden flag of the selected project (H in P menu).

    Hidden projects stay listed in the project submenu (rendered dimmed)
    and keep their 1-10 quick-assign slot, so notes already tagged with
    the project keep their tag and remain filterable. They only disappear
    from the bottom completion footer on the main notes browse list. The
    menu stays open so several projects can be hidden/unhidden in a row,
    and the cached ``self._projects`` is reloaded so the next view render
    drops the hidden ones from the footer.

    Args:
        project_id: Stable id of the project to toggle.

    Returns:
        A route decision swallowing the key.
    """
    current = next(
        (p.hidden for p in self._projects if p.id == project_id), False
    )
    self.store.set_project_hidden(project_id, not current)
    self._projects = self.store.read_projects()
    self.log_entry(
        "notes_mode.py__toggle_project_hidden",
        project_id=project_id,
        hidden=not current,
    )
    self.overlay.update(self._render_project_menu())
    return False, None, None


def _impl_NotesProjectsMixin__toggle_project_vibe(self, project_id: str, override_public: bool=False):
    """Toggle vibe mode for the selected project (V in the P submenu).

    A vibe-mode project suppresses the ``§`` + Right code review for its live
    sessions — the right arrow no longer opens the reviewer for that project.
    Holding Ctrl while pressing Right forces a review even for vibe-mode
    projects. The project name is prefixed with the ``VIBE MODE`` tag inside
    the projects submenu so the state is unmistakable. The menu stays open so
    several projects can be toggled in a row.

    Shift+V passes ``override_public``: a verified PUBLIC repository rejects
    the plain toggle with a popup and only accepts the explicit override,
    which writes the destination-pinned public consent into the repo config.

    Args:
        project_id: Stable id of the project to toggle.
        override_public: Explicit consent for a PUBLIC repo override.

    Returns:
        A route decision swallowing the key.
    """
    current = next(
        (p.vibe for p in self._projects if p.id == project_id), False
    )
    try:
        self.store.set_project_vibe(project_id, not current, override_public=override_public)
    except ValueError as error:
        self.log_entry(
            "notes_mode.py__toggle_project_vibe",
            project_id=project_id,
            rejected=str(error),
        )
        self._show_confirmation_popup(f"⚠ {error}")
        self.overlay.update(self._render_project_menu())
        return False, None, None
    self._projects = self.store.read_projects()
    self.log_entry(
        "notes_mode.py__toggle_project_vibe",
        project_id=project_id,
        vibe=not current,
    )
    self.overlay.update(self._render_project_menu())
    return False, None, None


def _impl_NotesProjectsMixin__toggle_project_cannot_one_agent(self, project_id: str):
    """Toggle the project-wide cannot-one-agent default (Ctrl+X in P menu).

    When on, every note tagged with this project inherits the robot+stop
    badge and the red send confirmation. Per-note Ctrl+X is blocked while
    the default is set. The menu stays open so several projects can be
    toggled in a row.

    Args:
        project_id: Stable id of the project to toggle.

    Returns:
        A route decision swallowing the key.
    """
    current = next(
        (
            p.cannot_one_agent
            for p in self._projects
            if p.id == project_id
        ),
        False,
    )
    self.store.set_project_cannot_one_agent(project_id, not current)
    self._projects = self.store.read_projects()
    self.log_entry(
        "notes_mode.py__toggle_project_cannot_one_agent",
        project_id=project_id,
        cannot_one_agent=not current,
    )
    self.overlay.update(self._render_project_menu())
    return False, None, None


def _impl_NotesProjectsMixin__workspace_project_ids(self, workspace: int, *, include_unprojected: bool):
    """Return project ids assigned to one workspace for the chosen view.

    Projects gain workspace assignments through the Left
    Ctrl+Shift+Alt+digit chord in the project submenu. The
    Ctrl+Shift+W view adds ``FILTER_NONE`` so notes with no project are
    visible; plain Ctrl+W uses a match-nothing sentinel when the current
    workspace has no assigned projects, keeping the active filter from
    accidentally becoming an unfiltered list.
    """
    self._projects = self.store.read_projects()
    project_ids = {
        project.id
        for project in self._projects
        if project.workspace == workspace
    }
    if include_unprojected:
        project_ids.add(_facade().FILTER_NONE)
    return project_ids or {self._WORKSPACE_FILTER_MATCH_NOTHING}


def _impl_NotesProjectsMixin__step_project_cycle(self, current: str | None, direction: int):
    """Return the project id one step from ``current`` around the cycle.

    The cycle wraps in both directions, so stepping back off the first
    entry lands on the last and stepping forward off the last lands on the
    first. There is no "no project" stop: the cycle only visits real
    projects, and clearing a tag stays on the Ctrl+digit toggle.

    Args:
        current: The project id currently tagged, or ``None``/an id outside
            the cycle (e.g. a project on another workspace while a
            workspace filter is on).
        direction: ``-1`` for Ctrl+Alt+←, ``+1`` for Ctrl+Alt+→.

    Returns:
        The next project id, or ``None`` when there is nothing to cycle.
    """
    ids = self._project_cycle_ids()
    if not ids:
        return None
    if current in ids:
        return ids[(ids.index(current) + direction) % len(ids)]
    # Entering the cycle from outside it (untagged, or tagged to a project
    # the current scope excludes): ← starts at the end, → at the start, so
    # the very first press already moves in the pressed direction.
    return ids[0] if direction > 0 else ids[-1]


def _impl_NotesProjectsMixin__workspace_env_for_entry(self, entry: NoteEntry | None, extra_env: dict[str, str] | None):
    """Add explicit or inherited project placement to the launch environment.

    Parameters: self - controller; entry - selected note; extra_env - additional launch variables.
    Returns: the combined launch environment.
    """
    print(f"self={object.__repr__(self)} entry={object.__repr__(entry)} extra_env={ {key: '<redacted>' if any(marker in key.upper() for marker in ('KEY', 'TOKEN', 'SECRET', 'PASSWORD')) else value for key, value in (extra_env or {}).items()} }")
    project = self._project_for_entry(entry, refresh=True)
    workspace = _facade().effective_workspace(project.workspace if project is not None else None)
    placement = self.store.read_workspace_placement(workspace)
    result = _facade().build_workspace_launch_env(
        extra_env, workspace, monitor=placement.monitor, tile=placement.tile,
    )
    print({key: '<redacted>' if any(marker in key.upper() for marker in ('KEY', 'TOKEN', 'SECRET', 'PASSWORD')) else value for key, value in result.items()})
    return result


def _impl_NotesProjectsMixin__workspace_placement_labels(self, workspace: int | None, placements: dict | None=None):
    """Show explicit or inherited workspace, monitor, and tile labels.

    Parameters: self - controller; workspace - explicit workspace or None;
        placements - optional map from one document read. When omitted, the
        store reads that one workspace.
    Returns: the compact project-row placement labels.
    """
    print(
        f"self={object.__repr__(self)} workspace={workspace} "
        f"placements={placements}"
    )
    inherited = workspace is None
    workspace = _facade().effective_workspace(workspace)
    if placements is None:
        placement = (
            self.store.read_workspace_placement(workspace)
            if workspace is not None
            else None
        )
    else:
        placement = placements.get(workspace) if workspace is not None else None
    configured_monitor = placement.monitor if placement is not None else None
    monitor = (
        _facade().monitor_label(configured_monitor)
        if configured_monitor is not None
        else _facade().format_default_monitor_label(
            _facade().resolve_primary_monitor(logger=self.logger)
        )
    )
    labels = [
        _facade().workspace_label(workspace) + (" (default)" if inherited else ""),
        monitor,
        _facade().tile_label(placement.tile) if placement is not None else "",
    ]
    result = " ".join(label for label in labels if label)
    print(result)
    return result


