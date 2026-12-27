"""Default-state initializers for :class:`~src.hotkey.notes_mode.NotesModeController`.

``NotesModeController.__init__`` used to inline every default value for the
overlay's subsystems. The blocks that depend only on the controller (no injected
collaborators) live here instead, one function per subsystem group, so the
constructor reads as a list of wiring steps.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import threading

from collections.abc import (
    Callable,
)
from datetime import datetime
import sys
from .. import native
from ..notes.goal_refinement import GoalRefinementProgress
from ..notes.browse_filter import FILTER_CATEGORIES
from ..notes.repo_clone_menu import DEFAULT_OWNER as CLONE_DEFAULT_OWNER
from ..notes.agent_continue import (
    continue_note_agent,
    note_has_registry_link,
)
from .line_editor import (
    LineEditor,
)
from .multiline_editor import (
    MultiLineEditor,
)
from .notes_mode_constants import (
    TIMELINE_DEFAULT_DIRECTION,
    TIMELINE_DEFAULT_HOURS,
    _EXTERNAL_EDIT_PENDING,
    _PROJECT_DEFAULT_COLOR,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .notes_mode import NotesModeController


def daemon_thread_runner(name: str) -> Callable[[Callable[[], None]], None]:
    """Build the default "run this off the evdev loop" runner for a subsystem.

    Every blocking collaborator in the overlay (chat handoff, session cleanup,
    project export, dupecheck, …) is injected as a ``Callable[[Callable[[],
    None]], None]`` so tests can run it synchronously, and defaults to the exact
    same daemon-thread launch. This helper owns that one default instead of
    repeating it per subsystem (see AGENTS.md "Input / evdev safety").

    Args:
        name: Thread name used for the spawned daemon thread, so the runner is
            identifiable in stack dumps and logs.

    Returns:
        A callable that starts ``target`` on a new daemon thread and returns
        immediately.
    """

    def _run(target: Callable[[], None]) -> None:
        threading.Thread(target=target, name=name, daemon=True).start()

    return _run


def init_background_job_state(controller: "NotesModeController") -> None:
    """Reset goal-refinement, commit-log, worktree-diff and model-catalog job state.

    Parameters: controller - notes controller whose state is being reset.
    Returns: None.
    """
    print("controller=<notes>")
    native.review_module().init_background_job_state(controller, sys.modules[__name__])
    print(None)


def init_interaction_state(controller: "NotesModeController") -> None:
    """Reset compose/dispatch/tag/project/event interaction state.

    Parameters: controller - notes controller whose state is being reset.
    Returns: None.
    """
    print("controller=<notes>")
    native.review_module().init_interaction_state(controller, sys.modules[__name__])
    print(None)


def init_clone_transfer_state(controller: "NotesModeController") -> None:
    """Reset repo-clone and note-transfer wizard state.

    Parameters: controller - notes controller whose state is being reset.
    Returns: None.
    """
    print("controller=<notes>")
    native.review_module().init_clone_transfer_state(controller, sys.modules[__name__])
    print(None)


def init_agent_catalog_state(controller: "NotesModeController") -> None:
    """Reset agent catalog, preset and handoff selection state.

    Parameters: controller - notes controller whose state is being reset.
    Returns: None.
    """
    print("controller=<notes>")
    native.review_module().init_agent_catalog_state(controller, sys.modules[__name__])
    print(None)
