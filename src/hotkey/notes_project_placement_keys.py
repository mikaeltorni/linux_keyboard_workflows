"""Project-menu keys that place a project on a workspace, monitor, or tile.

Each handler either returns the routing decision for the key press or
``UNHANDLED``, which lets the next handler in ``PROJECT_KEY_HANDLERS`` try it.
"""

from __future__ import annotations

from ..lazy_facade import facade_loader
from .notes_key_routing import UNHANDLED

_facade = facade_loader(__package__, "notes_mode_input")


def assign_project_workspace(self, key):
    """Assign the project to a workspace with a digit chord.

    Parameters: self - controller; key - project-menu key press.
    Returns: the routing decision, or UNHANDLED.
    """
    if key.code in _facade()._PROJECT_DIGIT_SLOTS and self._projects:
        workspace = _facade()._PROJECT_DIGIT_SLOTS[key.code] + 1
        left_chord = (
            key.left_ctrl
            and not key.right_ctrl_down
            and _facade().ecodes.KEY_LEFTSHIFT in key.shifts
            and key.left_alt
        )
        right_workspace_chord = (
            key.right_ctrl_down
            and not key.left_ctrl
            and not key.shifts
            and not key.alt_down
        )
        if left_chord or right_workspace_chord:
            project = self._projects[self._project_cursor]
            updated = self.store.set_project_workspace(project.id, workspace)
            if updated is not None:
                self._projects = self.store.read_projects()
                self._project_cursor = next(
                    (i for i, item in enumerate(self._projects) if item.id == project.id),
                    self._project_cursor,
                )
                self.log_entry(
                    "notes_mode.py__assign_project_workspace",
                    project_id=project.id,
                    workspace=workspace,
                )
                self.overlay.update(self._render_project_menu())
            return False, None, None
    return UNHANDLED


def assign_monitor_or_tile(self, key):
    """Place the project workspace on a monitor or tile.

    Parameters: self - controller; key - project-menu key press.
    Returns: the routing decision, or UNHANDLED.
    """
    if key.code in _facade()._MONITOR_DIGIT_SLOTS and self._projects:
        monitor = _facade()._MONITOR_DIGIT_SLOTS[key.code]
        left_monitor_chord = (
            key.left_ctrl
            and not key.right_ctrl_down
            and _facade().ecodes.KEY_LEFTSHIFT not in key.shifts
            and not key.shifts
            and key.left_alt
        )
        if left_monitor_chord:
            project = self._projects[self._project_cursor]
            workspace = project.workspace
            if workspace is not None:
                self.store.set_workspace_monitor(workspace, monitor)
                self.log_entry(
                    "notes_mode.py__assign_workspace_monitor",
                    workspace=workspace,
                    monitor=monitor,
                )
                self.overlay.update(self._render_project_menu())
            return False, None, None
    if key.code in _facade()._TILE_MODE_KEYS and self._projects:
        tile_mode = _facade()._TILE_MODE_KEYS[key.code]
        left_tile_chord = (
            key.left_ctrl
            and not key.right_ctrl_down
            and _facade().ecodes.KEY_LEFTSHIFT not in key.shifts
            and not key.shifts
            and key.left_alt
        )
        if left_tile_chord:
            project = self._projects[self._project_cursor]
            workspace = project.workspace
            if workspace is not None:
                self.store.set_workspace_tile(workspace, tile_mode)
                self.log_entry(
                    "notes_mode.py__assign_workspace_tile",
                    workspace=workspace,
                    tile=tile_mode,
                )
                self.overlay.update(self._render_project_menu())
            return False, None, None
    return UNHANDLED


def clear_project_placement(self, key):
    """Clear the project workspace or its placement.

    Parameters: self - controller; key - project-menu key press.
    Returns: the routing decision, or UNHANDLED.
    """
    if (
        key.code == _facade().ecodes.KEY_DELETE
        and self._projects
        and key.left_ctrl
        and _facade().ecodes.KEY_LEFTSHIFT in key.shifts
        and key.left_alt
    ):
        project = self._projects[self._project_cursor]
        self.store.set_project_workspace(project.id, None)
        self._projects = self.store.read_projects()
        self.log_entry(
            "notes_mode.py:clear_project_workspace",
            project_id=project.id,
        )
        self.overlay.update(self._render_project_menu())
        return False, None, None
    if (
        key.code == _facade().ecodes.KEY_DELETE
        and self._projects
        and key.left_ctrl
        and _facade().ecodes.KEY_LEFTSHIFT not in key.shifts
        and not key.shifts
        and key.left_alt
    ):
        project = self._projects[self._project_cursor]
        if project.workspace is not None:
            self.store.clear_workspace_placement(project.workspace)
            self.log_entry(
                "notes_mode.py:clear_workspace_placement",
                workspace=project.workspace,
            )
            self.overlay.update(self._render_project_menu())
        return False, None, None
    return UNHANDLED
