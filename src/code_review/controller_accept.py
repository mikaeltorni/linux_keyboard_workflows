"""Bind controller events to native review operations.

The native acceptance worker looks up the repository callbacks imported here
through this module. Keep those bindings available for each queued request.
"""
from __future__ import annotations

import sys
from pathlib import Path

from .. import native
from ..lazy_facade import facade_loader
from ..notes.project_unpushed import UnpushedPushCandidate
from .checkout_loader import target_resolver
from .controller_constants import WINDOW_ACTION_COMPLETE
from .inline_delivery import reload_task, review_changed, reviewed_changes, submit_delivery
from .models import ReviewPosition, ReviewWorkspace
from .progress import file_deltas
from .session_completion import confirm_local_commit

_facade = facade_loader(__package__, "controller")


def _impl_CodeReviewController__apply_confirmed_note(self, action: str, note_id: str, tmux_name: str):
    """Apply a note action and retain the selected tmux identity when known.

    Parameters: self - review controller; action - note operation;
        note_id - confirmed note; tmux_name - captured reviewed terminal.
    Returns: the operation's result, or None without a configured callback.
    """
    print(f"self={object.__repr__(self)} action={action} note_id={note_id} tmux_name={tmux_name}")
    result = native.review_module().confirmed_note(self, action, note_id, tmux_name)
    print("result=<callback result>")
    return result


def _impl_CodeReviewController__apply_vibe_complete_result(self, display: str, completed: list[str], errors: list[str], *, action: str=WINDOW_ACTION_COMPLETE):
    """Show the result of a window-scoped action.
    Parameters: self - controller; display - task name; completed - moved ids; errors - failures; action - selected command.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} display=<private> completed={len(completed)} errors={len(errors)} action={action}")
    with self._lock:
        shown = native.review_module().window_result(self, _facade(), display, len(completed), errors, action)
    if shown:
        self._log("vibe_complete_title_done", action=action, display=display,
                  completed=len(completed), errors=len(errors))
    print(None)


def editor_baseline(repository, workspace):
    """Capture the checkout state used to detect later editor saves.
    Parameters: repository - review reader; workspace - loaded checkout.
    Returns: the editor snapshot or None for an empty or simulated review.
    """
    print(f"repository={object.__repr__(repository)} workspace={workspace.root}")
    baseline = None
    if isinstance(repository, _facade().GitReviewRepository) and workspace.files:
        baseline = _facade().editor_changes.capture(workspace.root)
    print(baseline)
    return baseline


def _impl_CodeReviewController__apply_workspace(self, generation: int, requested: Path, workspace: ReviewWorkspace, *, restore: ReviewPosition | None=None, session_index: int | None=None, continue_published: bool=False, selected: bool=False):
    """Display the selected worktree.
    Parameters: self - controller; generation - request; requested - path; workspace - diff; restore - position; session_index - selected session;
        continue_published - advance past revalidated published history; selected - explicit checkout choice.
    Returns: None.
    """
    print(f"{self=} {generation=} {requested=} workspace={workspace.root} restore=<cursor> {session_index=} {continue_published=} {selected=}")
    try:
        baseline = editor_baseline(self.repository, workspace)
    except Exception as error:
        self._apply_load_error(generation, error)
        print(None)
        return
    display_checkout(self, generation, requested, workspace, baseline, restore,
                     session_index, continue_published, selected)
    print(None)


def display_checkout(self, generation, requested, workspace, baseline, restore=None,
                     session_index=None, continue_published=False, selected=False):
    """Install a prepared checkout with its original editor snapshot.
    Parameters: self - controller; generation - request; requested - selected path; workspace - diff;
        baseline - editor snapshot; restore - cursor; session_index - selected terminal;
        continue_published - advance past settled history; selected - explicit navigation.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} {generation=} {requested=} workspace={workspace.root} "
          f"{baseline=} restore=<cursor> {session_index=} {continue_published=} {selected=}")
    with self._lock:
        shown = native.review_module().apply_workspace(
            self, _facade(), generation, requested, workspace, baseline, restore,
            session_index, continue_published, selected, file_deltas,
        )
    if shown:
        self._log("loaded", worktree=str(requested), files=len(workspace.files),
                  deleted_files=sum(file.status == "deleted" for file in workspace.files))
    print(None)


def _impl_CodeReviewController__advance_settled_workspace(self, workspace: ReviewWorkspace, push_candidate: UnpushedPushCandidate | None, continue_published: bool, selected: bool=False):
    """Keep import summaries and published history selectable before moving to the next task or confirmation.

    Parameters: self - review controller; workspace - verified clean checkout;
        push_candidate - previously approved delivery; continue_published - skip this revalidated summary;
        selected - keep an explicitly chosen checkout open while others remain.
    Returns: whether the next checkout started loading.
    """
    print(f"self={object.__repr__(self)} workspace={workspace.root} "
          f"push_candidate={push_candidate.repo_path if push_candidate else None} "
          f"continue_published={continue_published} selected={selected}")
    result = native.review_module().advance_settled(
        self, _facade(), workspace, push_candidate, continue_published, selected,
    )
    print(result)
    return result


def _impl_CodeReviewController__apply_load_error(self, generation: int, error: Exception):
    """Report a load failure and retain the explicit skip gate for stack sessions.

    Parameters: self - review controller; generation - request being loaded;
        error - exception from the review worker.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} generation={generation} error=<private>")
    with self._lock:
        shown = native.review_module().load_error(self, _facade(), generation, error)
    if shown:
        self._log("load_failed", error=str(error), level="warn")
    print(None)


def _impl_CodeReviewController__advance_completed_worktree(self, *, automatic=False):
    """Continue a checked worktree without implicitly authorizing a push or commit.

    Parameters: self - review controller; automatic - triggered by checking the final file.
    Returns: whether a transition or its verification started.
    """
    print(f"self={object.__repr__(self)} automatic={automatic}")
    result = native.review_module().advance_completed(self, _facade(), automatic)
    print(result)
    return result


def _impl_CodeReviewController__advance_or_accept(self):
    """Review one fully seen file and advance to the next unchecked file.

    Parameters: self - review controller with the current file selection.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    native.review_module().advance_or_accept(self)
    print(None)


def _impl_CodeReviewController__accept(self, action=None, *, advance_only=False):
    """Verify and accept the current review on a background worker.

    Parameters: self - review controller with the selected workspace; action - final delivery choice;
        advance_only - verify an intermediate checkout without authorizing a commit.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} action={action} advance_only={advance_only}")
    native.review_module().accept(self, _facade(), sys.modules[__name__], action, advance_only)
    print(None)


def _impl_CodeReviewController__apply_review_refresh(self, root: Path, workspace: ReviewWorkspace, message: str):
    """Replace a stale review after concurrent worktree edits are detected.
    Parameters: self - review controller; root - checkout; workspace - new diff; message - change notice.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} root={root} workspace=<private> message=<private>")
    with self._lock:
        shown = native.review_module().refresh_workspace(self, root, workspace, message)
    if shown:
        self._log("review_refreshed", worktree=str(root), files=len(workspace.files))
    print(None)


