"""Silent launch adapters and external desktop callbacks for notes mode."""
from __future__ import annotations

from collections.abc import Iterable

from ..notes.session_open_batch import SessionOpenJob
from ..service_console import show_message
from ..lazy_facade import facade_loader
from ..native import review_module

_facade = facade_loader(__package__, "notes_mode_agent_launch")


def _impl_NotesAgentLaunchMixin__focus_or_launch_session(self, note_id: str, session_id: str, tmux_name: str | None, path: str, env: dict[str, str] | None):
    """Focus an already-open session window, else launch a fresh attach.

    Runs on the session-open worker thread. When the session already owns a
    Kitty window, reopening must not spawn a duplicate: it moves the window
    to the workspace designated by its project before activating it. When
    no window exists, reopening switches to that workspace before launching
    ``sessions attach`` so the new terminal is born in the correct place.
    Both individual and bulk reopen call this same placement path.

    Parameters: self - controller; note_id - note identity; session_id - ACC session; tmux_name - live session name; path - working directory; env - placement settings.
    Returns: None.
    """
    workspace, monitor, tile = self._session_placement(note_id, env)
    self._launch_session_batches(
        [
            _facade().SessionOpenJob(
                note_id=note_id,
                session_id=session_id,
                tmux_name=tmux_name,
                path=path,
                env=env,
                workspace=workspace,
                monitor=monitor,
                tile=tile,
            )
        ]
    )


def _impl_NotesAgentLaunchMixin__launch_session_batches(self, jobs: list[SessionOpenJob], *, background: bool=False):
    """Open sessions using their remembered display and project workspace/tile.

    This runs only on the session-open worker. Saved monitor lookup never
    blocks the input thread. Interactive opening groups workspaces; bulk
    opening waits for all windows before placing them without activation.

    Parameters: self - Notes controller; jobs - parsed reopen jobs;
        background - preserve the current workspace and focused window.
    Returns: None.
    """
    return review_module().notes_launch_session_batches(self, _facade(), jobs, background, show_message)


def _impl_NotesAgentLaunchMixin__launch_background_session_jobs(self, jobs: list[SessionOpenJob]):
    """Open a bulk session set, then place it only after every window is ready.

    Ctrl+Shift+R intentionally keeps the user's active workspace untouched.
    All missing sessions are therefore spawned first, their real Kitty
    windows are resolved in one interleaved wait, and only then are the
    already-open and newly-opened windows placed together.  If any attach
    fails to produce a window, the set is left unchanged instead of
    applying a partial placement that can make a later retry inconsistent.

    Parameters: self - controller; jobs - session requests.
    Returns: None.
    """
    return review_module().notes_launch_background_session_jobs(self, _facade(), jobs)


def _impl_NotesAgentLaunchMixin__launch_interactive_workspace_batch(self, workspace: int | None, jobs: list[SessionOpenJob]):
    """Spawn and place an interactive group on its destination workspace.

    The bulk Ctrl+Shift+R path deliberately does not call this method:
    selecting a workspace here would change the operator's active desktop.

    Parameters: self - controller; workspace - destination workspace; jobs - session requests.
    Returns: None.
    """
    return review_module().notes_launch_interactive_workspace_batch(self, _facade(), workspace, jobs)


def _impl_NotesAgentLaunchMixin__handoff_chat_to_agent(self, index: int):
    """Open the receiving-model picker for an in-progress task's live chat.

    Ctrl+Alt+Enter enters the existing CLI/model/effort selector so the
    receiving model can differ from the live source agent. Confirming the
    picker captures the linked ACC session's full tmux transcript, creates
    a fresh git worktree, and launches the chosen agent with the transcript
    as its prompt. The eventual subprocess work remains off the grabbed
    evdev loop (see AGENTS.md "Input / evdev safety").

    Parameters: self - controller; index - browse row.
    Returns: key routing decision.
    """
    return review_module().notes_session_action(self, index, True)


def _impl_NotesAgentLaunchMixin__cannot_one_agent_confirmation_line(self):
    """Return the in-overlay prompt for a pending cannot-one-agent send.

    Names the marked note and states that it was flagged as not doable
    with one agent, so Enter is an explicit override.

    Parameters: self - controller.
    Returns: override hint.
    """
    return review_module().notes_launch_hint(self, _facade(), False)


def _impl_NotesAgentLaunchMixin__cancel_dispatch_skills(self):
    """Leave the picker without writing the toggled skills to the note.

    Parameters: self - controller.
    Returns: key routing decision.
    """
    return review_module().notes_cancel_dispatch_skills(self)


def _impl_NotesAgentLaunchMixin__clear_dispatch_prompt(self):
    """Drop all in-flight dispatch-run state (also clears the flow flag).

    Parameters: self - controller.
    Returns: None.
    """
    return review_module().notes_clear_dispatch_prompt(self)


def _impl_NotesAgentLaunchMixin__dispatch_prompt_row_count(self):
    """Return how many selectable rows the current stage shows.

    Parameters: self - controller.
    Returns: selectable rows.
    """
    return review_module().notes_dispatch_prompt_row_count(self)


def _impl_NotesAgentLaunchMixin__advance_dispatch_prompt(self):
    """Move the dispatch run one stage forward on Enter.

    Skills → projects requires at least one skill; projects → launch
    requires at least one project and then hands the run to the shared
    agent CLI/model/effort menu (the same selector note sends use), so the
    harness choice and its per-CLI skill rendering stay in one place.

    Parameters: self - controller.
    Returns: key routing decision.
    """
    return review_module().notes_advance_dispatch_prompt(self)


def _impl_NotesAgentLaunchMixin__change_agent_untagged_folder(self):
    """Re-pick (Alt+R) the folder a pending uncategorized send launches in.

    Opens the desktop folder chooser, remembers the choice for the next
    session, and leaves the confirmation prompt standing with the new
    target shown. Cancelling the chooser keeps the previous folder.

    Parameters: self - controller.
    Returns: key routing decision.
    """
    return review_module().notes_change_agent_untagged_folder(self, _facade())


def _impl_NotesAgentLaunchMixin__agent_launch_extra_env(self):
    """Return linkage env vars when launching from an in-progress note.

    Parameters: self - controller.
    Returns: task linkage variables.
    """
    return review_module().notes_agent_launch_extra_env(self, _facade())


def _impl_NotesAgentLaunchMixin__build_agent_argv(self, cli: str, model_flag: str | None, effort_flag: str | None, note: str, image_paths: Iterable[str]=(), *, night_mode: bool=False):
    """Build launcher flags and a single task prompt with optional night-mode tail.

    Parameters: self - Notes controller; cli - harness launcher;
        model_flag - optional model selector; effort_flag - optional reasoning;
        note - user task and dispatch skills; image_paths - cached attachments;
        night_mode - append the overnight no-questions instruction at the very end.
    Returns: launcher argv preserving flags and appending night mode at the end when enabled.
    """
    return review_module().notes_build_agent_argv(
        self, _facade(), cli, model_flag, effort_flag, note, image_paths, night_mode
    )


def _impl_NotesAgentLaunchMixin__agent_untagged_confirmation_line(self):
    """Return the in-overlay prompt for a pending untagged agent send.

    The prompt names the exact folder Alt+Enter would send to so the
    target is visible before confirming, and advertises Alt+R for
    changing it. With no folder known yet it says a folder must be
    chosen (Alt+Enter then opens the chooser).

    Parameters: self - controller.
    Returns: folder hint.
    """
    return review_module().notes_launch_hint(self, _facade(), True)
