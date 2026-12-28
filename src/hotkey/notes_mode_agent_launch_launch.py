"""Silent launch adapters and external desktop callbacks for notes mode."""
from __future__ import annotations

from ..notes.notes_store import NoteEntry
from ..lazy_facade import facade_loader
from ..native import review_module

_facade = facade_loader(__package__, "notes_mode_agent_launch")


def _impl_NotesAgentLaunchMixin__notify_agent_launch_failed(self, message: str):
    """Surface a terminal launch that never produced an agent window.

    Called from the terminal watchdog thread in
    :mod:`src.notes.workspace_runtime` when every emulator candidate died
    on startup (the kitty X ``BadAlloc`` crash that once swallowed a send
    silently). The note stays in In Progress, so the toast tells the user
    the prompt is still there and only the window was lost.

    Parameters: self - controller; message - failure description.
    Returns: None.
    """
    self.log_entry("notes_mode.py:agent_launch_failed", error=message)
    notifier = getattr(self, "workflow_notifier", None)
    if notifier is None or not hasattr(notifier, "present_corner_toast"):
        return
    body = f"⚠ {message}\nthe task is still in In Progress — send it again"
    try:
        notifier.present_corner_toast(body, corner="top-center", color="#a03030")
    except Exception as error:  # pragma: no cover - defensive toast boundary
        self.log_entry("notes_mode.py:agent_launch_failed_toast", error=str(error))


def _impl_NotesAgentLaunchMixin__open_agent_session(self, index: int):
    """Open or restore the selected task's persisted ACC session.

    Parameters: self - controller; index - browse row.
    Returns: key routing decision.
    """
    return review_module().notes_session_action(self, index, False)


def _impl_NotesAgentLaunchMixin__log_invalid_placement(self, field: str, raw: str, note_id: str):
    """Warn about a placement env value that could not be normalized.

    Parameters: self - controller; field - placement key; raw - invalid value; note_id - note identity.
    Returns: None.
    """
    if self.logger is not None:
        self.logger.warn(
            f"notes_mode.py:agent_session_{field}_invalid",
            note_id=note_id,
            **{field: raw},
        )


def _impl_NotesAgentLaunchMixin__launch_retry(self):
    """Relaunch the retried note's agent with the typed extra context.

    The prompt is the original note text plus the popup's context block
    (see :func:`build_retry_prompt`); the launch reuses the insta-send
    path, so the note's current stored harness/model/effort, project repo,
    worktree, night mode, and in-progress linkage env vars all apply
    exactly as on a first launch.

    Parameters: self - controller.
    Returns: key routing decision.
    """
    return review_module().notes_launch_retry(self, _facade())


def _impl_NotesAgentLaunchMixin__maybe_confirm_cannot_one_agent(self, entries: list, *, resume: str, note_id: str | None=None):
    """Arm the red confirm when any entry is marked cannot-one-agent.

    Returns a swallow decision when the confirmation was armed so the
    caller stops before launching. Returns ``None`` when the send may
    proceed (no mark, or the one-shot bypass after Enter on the popup).

    Parameters: self - controller; entries - notes to launch; resume - confirmation callback; note_id - note identity.
    Returns: route decision if armed, else None.
    """
    return review_module().notes_maybe_confirm_cannot_one_agent(self, entries, resume, note_id)


def _impl_NotesAgentLaunchMixin__launch_dispatch_prompt(self):
    """Launch one agent per picked project for the confirmed dispatch run.

    Called from :meth:`_launch_agent` once the shared menu has settled the
    CLI/model/effort. Each project gets its own terminal in its own repo
    with the per-harness skill invocations leading the prompt.

    Parameters: self - controller.
    Returns: key routing decision.
    """
    return review_module().notes_launch_dispatch_prompt(self, _facade())


def _impl_NotesAgentLaunchMixin__launch_agent_now(self, cli: str, model_flag: str | None, effort_flag: str | None, note: str, path: str | None, extra_env: dict[str, str] | None=None, entry: NoteEntry | None=None, allow_worktree_path: bool=False):
    """Open the shared Notes terminal with prompt, account and task linkage.

    Parameters: self - controller; cli - harness; model_flag - model selector;
        effort_flag - reasoning selector; note - original task text; path - launch checkout;
        extra_env - explicit note linkage and placement; entry - selected note or None;
        allow_worktree_path - accept an explicitly assigned worktree.
    Returns: None.
    """
    return review_module().notes_launch_agent_now(
        self, _facade(), cli, model_flag, effort_flag, note, path, extra_env, entry, allow_worktree_path
    )


def _impl_NotesAgentLaunchMixin__launch_agent(self):
    """Open a terminal running the picked agent command in the repo.

    Delegates to :meth:`_launch_agent_now` with the interactive flow's
    selected CLI/model/effort, then returns to the browse list.

    Parameters: self - controller.
    Returns: key routing decision.
    """
    return review_module().notes_launch_agent(self, _facade())
