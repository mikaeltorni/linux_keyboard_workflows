"""Choose review positions within the requested checkout scope."""

from pathlib import Path

from .models import ReviewPosition, ReviewSession, ReviewWorkspace
from .state import ReviewStateStore


def saved_positions(store: ReviewStateStore, mode: str) -> tuple[ReviewPosition, ...]:
    """Read only positions applicable to this kind of diff.

    Parameters: store - review storage including legacy single-position providers; mode - diff kind.
    Returns: applicable selections in most recent order.
    """
    print(f"store={object.__repr__(store)} mode={mode}")
    if isinstance(store, ReviewStateStore):
        store.flush()
        saved = store.positions()
    else:
        saved = (store.load(),) if store is not None else ()
    result = tuple(
        item for item in saved if item is not None
        and (item.mode == mode or (not item.mode and mode != "push"))
    )
    print(f"private positions={len(result)}")
    return result


def initial_target(
    sessions: tuple[ReviewSession, ...], positions: tuple[ReviewPosition, ...], scoped: bool,
) -> tuple[int, Path]:
    """Resume the most recent eligible checkout without expanding task scope.

    Parameters: sessions - live review sessions; positions - newest selections first;
        scoped - whether only the supplied session paths may be opened.
    Returns: session index and requested checkout.
    """
    print(f"sessions={len(sessions)} positions={len(positions)} scoped={scoped}")
    paths = [Path(session.project_path).resolve() for session in sessions]
    result = (0, paths[0])
    for position in positions:
        root = Path(position.worktree_path)
        matches = [
            i for i, session in enumerate(sessions)
            if (position.worktree_path in session.review_worktrees
                if scoped and session.review_worktrees else paths[i] == root)
        ]
        if matches:
            index = next((i for i in matches if sessions[i].token == position.session_token), matches[0])
            result = (index, root)
            break
        # A global review can navigate to a linked checkout without a session.
        if not scoped and position.session_path:
            index = next((
                i for i, session in enumerate(sessions)
                if session.token == position.session_token
                and session.project_path == position.session_path
            ), None)
            if index is not None and root.is_dir():
                result = (index, root)
                break
    print(result)
    return result


def matching_position(
    positions: tuple[ReviewPosition, ...], workspace: ReviewWorkspace,
) -> ReviewPosition | None:
    """Find a cursor for the loaded root and unchanged revision.

    Parameters: positions - selections for this kind of diff; workspace - loaded checkout.
    Returns: matching saved progress or None.
    """
    print(f"positions={len(positions)} workspace={workspace.root} branch={workspace.branch} snapshot={workspace.snapshot}")
    result = next((
        item for item in positions
        if item.worktree_path == str(workspace.root)
        and (not item.mode or (
            item.branch == workspace.branch
            and item.snapshot and item.snapshot == workspace.snapshot
            and item.review_base == workspace.review_base
        ))
    ), None)
    print(result)
    return result
