"""Consume a taskbar confirmation only when the selected task needs no more review."""

from functools import partial
from pathlib import Path

from .checkout_loader import load_concurrently
from .completion_scope import settled
from .session_completion import SessionDelivery, require_unchanged


def approved_targets(review, session, mode, generation):
    """Check all edited worktrees on the open worker before skipping the reviewer.
    Parameters: review - controller; session - exact terminal; mode - existing title policy;
        generation - request identity used to stop obsolete checks.
    Returns: ordered approved pushes, or None when interactive review is still needed.
    """
    print(f"review={object.__repr__(review)} session=<private> mode={mode} generation={generation}")
    if mode == "confirm":
        print(())
        return ()
    paths = session.review_worktrees
    roots = tuple(map(Path, paths if paths is not None else (session.project_path,)))
    load = partial(review._load_selected_review, completion=True, required_close=True)
    ready = {}
    for root, workspace in load_concurrently(roots, load, lambda: review._generation == generation):
        if workspace is None or not settled(workspace) or workspace.external_delta:
            print(None)
            return None
        ready[root] = workspace.close_delivery
    if len(ready) != len(roots):
        print(None)
        return None
    targets = tuple(ready[root] for root in roots if ready[root] is not None)
    print([item.review_head for item in targets])
    return targets


def prepare_confirmed_close(review, sessions, mode, resolve):
    """Reuse the normal completion job only for a unique, already confirmed terminal.
    Parameters: review - controller on its open worker; sessions - exact live matches;
        mode - normal title policy; resolve - current delivery lookup.
    Returns: generation-checked submission, or None to open the existing review.
    """
    print(f"review={object.__repr__(review)} sessions={len(sessions)} mode={mode} resolve={resolve}")
    if len(sessions) != 1 or not sessions[0].note_id or review.job_coordinator is None:
        print(None)
        return None
    session = sessions[0]
    targets = approved_targets(review, session, mode, review._generation)
    if targets is None:
        print(None)
        return None
    try:
        require_unchanged(targets, review.repository, resolve)
    except (OSError, RuntimeError):
        print(None)
        return None
    offer = SessionDelivery(targets) if targets else None
    result = partial(submit_confirmed_close, review, session, offer)
    print("result=<confirmed close>")
    return result


def submit_confirmed_close(review, session, offer, generation):
    """Discard cancelled work before scheduling the original session's push and closure.
    Parameters: review - controller; session - selected terminal; offer - verified deliveries;
        generation - original review request.
    Returns: consumed input decision.
    """
    print(f"review={object.__repr__(review)} session=<private> offer={object.__repr__(offer)} generation={generation}")
    result = (False, None, None)
    with review._lock:
        if review.active and review._generation == generation:
            result = review._queue_note_completion(
                [session.note_id], session.task_description or session.project_name,
                tmux_name=session.tmux_name, push_candidate=offer,
            )
    print(result)
    return result
