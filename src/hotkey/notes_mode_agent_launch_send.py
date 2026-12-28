"""Silent adapters for native send and placement operations."""
from __future__ import annotations

from ..lazy_facade import facade_loader
from ..native import review_module
from ..notes.session_open_batch import SessionOpenJob

_facade = facade_loader(__package__, "notes_mode_agent_launch")


def _impl_NotesAgentLaunchMixin__session_placement(self, note_id: str, env: dict[str, str] | None):
    """Resolve a note's workspace/monitor/tile from its launch environment.

    Parameters: self - controller; note_id - note identity; env - placement settings.
    Returns: workspace, monitor and tile.
    """
    return _facade().parse_placement(env, note_id=note_id, on_invalid=self._log_invalid_placement)


def _impl_NotesAgentLaunchMixin__wait_for_session_window(self, note_id: str, tmux_name: str | None, *, attempts: int=100, delay: float=0.1):
    """Wait for a launched attach's real Kitty platform window.

    This runs only on the session-open worker.  Resolving through the tmux
    client environment avoids Kitty's short-lived launcher PID, and makes
    bulk reopen genuinely serial: the next workspace is not selected until
    this attach has either been placed or timed out.

    Parameters: self - controller; note_id - note identity; tmux_name - live session name; attempts - poll rounds; delay - seconds between polls.
    Returns: window ID or zero.
    """
    return review_module().notes_wait_for_session_window(
        self, _facade(), note_id, tmux_name, attempts, delay
    )


def _impl_NotesAgentLaunchMixin__spawn_session_attach(self, job: SessionOpenJob):
    """Spawn one ``sessions attach`` without waiting for its window.

    Terminal placement is deferred to this controller (the launcher would
    otherwise place each window itself), so the batch can position every
    window after they have all appeared.

    Parameters: self - controller; job - session request.
    Returns: whether the launcher accepted the request.
    """
    return review_module().notes_spawn_session_attach(self, _facade(), job)


def _impl_NotesAgentLaunchMixin__wait_for_session_windows(self, jobs: list[SessionOpenJob], *, attempts: int=100, delay: float=0.1):
    """Wait for a whole batch of attaches to own real Kitty windows.

    Polls every still-missing window once per round instead of draining the
    full timeout for one note before looking at the next, so N windows cost
    roughly the same wall time as one.

    Parameters: self - controller; jobs - session requests; attempts - poll rounds; delay - seconds between polls.
    Returns: window IDs by note.
    """
    return review_module().notes_wait_for_session_windows(self, _facade(), jobs, attempts, delay)


def _impl_NotesAgentLaunchMixin__show_cannot_one_agent_confirm_popup(self):
    """Render the cannot-one-agent confirmation in the danger-red popup.

    No-op when no popup overlay is wired (the inline footer prompt is the
    fallback, same family as Shift+Del).

    Parameters: self - controller.
    Returns: None.
    """
    return review_module().notes_show_launch_popup(self, False)


def _impl_NotesAgentLaunchMixin__toggle_dispatch_prompt_row(self):
    """Check/uncheck the highlighted row, preserving pick order.

    Parameters: self - controller.
    Returns: None.
    """
    return review_module().notes_toggle_dispatch_prompt_row(self)


def _impl_NotesAgentLaunchMixin__stay_in_transfer_after_model_edit(self):
    """Keep transfer mode after Alt model chords re-render the browse list.

    The shared model-cycle helpers switch ``mode`` back to ``view`` and
    redraw the list; restore transfer mode and refresh the transfer
    overlay so the user keeps the continue prompt with updated
    harness/model/effort visible.

    Parameters: self - controller.
    Returns: key routing decision.
    """
    return review_module().notes_stay_in_transfer_after_model_edit(self)


def _impl_NotesAgentLaunchMixin__send_agent_untagged_to_folder(self):
    """Send (Alt+Enter) the pending untagged note without picking a project.

    Uses the folder shown in the prompt — the remembered one, or
    ``~/projects`` when it holds repositories. When neither is known the
    folder chooser opens first and the choice is remembered; cancelling it
    leaves the confirmation prompt standing so nothing is sent by accident.

    A note that already carries an agent configuration (harness/model/
    effort from a preset or the per-note editor) launches immediately in
    that folder — Alt+Enter is the "send anyway" key, so re-picking the
    model it already has would defeat it. Only a note without a stored
    harness falls back to the CLI stage of the send menu.

    Parameters: self - controller.
    Returns: key routing decision.
    """
    return review_module().notes_send_agent_untagged_to_folder(self, _facade())


def _impl_NotesAgentLaunchMixin__send_saved_note_to_agent(self, note_id: str):
    """Reopen the browse list on a just-saved note and start its agent send.

    Shares the browse list's Alt+Enter behavior instead of re-implementing
    it: todo/blocked notes go through
    :meth:`_promote_todo_to_in_progress_and_agent` (repo gate, promotion,
    then insta-send or selector), while a quick-add note already sitting in
    In Progress only needs the send half. Notes edited out of the done or
    history lists are never sent — there is nothing to launch for them.

    Parameters: self - controller; note_id - note identity.
    Returns: key routing decision.
    """
    return review_module().notes_send_saved_note_to_agent(self, note_id)


def _impl_NotesAgentLaunchMixin__show_agent_untagged_confirm_popup(self):
    """Render the pending untagged-send prompt in the centred popup overlay.

    Uses the same danger-coloured confirmation window as Shift+Del so an
    agent launch without a project tag is an explicit, deliberate choice.
    No-op when no popup overlay is wired (the inline footer prompt is the
    fallback).

    Parameters: self - controller.
    Returns: None.
    """
    return review_module().notes_show_launch_popup(self, True)
