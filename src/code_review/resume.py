"""Choose review positions within the requested checkout scope."""

from dataclasses import replace
from pathlib import Path

from .models import PUSH_SNAPSHOT, ReviewPosition, ReviewSession, ReviewWorkspace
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
    Returns: matching saved progress, moved to the current baseline, or None.
    """
    print(f"positions={len(positions)} workspace={workspace.root} branch={workspace.branch} snapshot={workspace.snapshot}")
    result = None
    for item in positions:
        if item.worktree_path != str(workspace.root):
            continue
        exact = item.snapshot == workspace.snapshot and item.review_base == workspace.review_base
        if not item.mode or (item.branch == workspace.branch and item.snapshot and exact):
            result = item
        elif item.branch == workspace.branch and item.snapshot:
            result = position_after_approvals(item, workspace)
        if result:
            break
    print(result)
    return result


def position_after_approvals(position: ReviewPosition, workspace: ReviewWorkspace) -> ReviewPosition | None:
    """Keep checks when only approved commits left the range the reviewer already read.

    Parameters: position - saved checklist for this branch; workspace - checkout with its approved baselines.
    Returns: checklist for the current range, or None when its content or baseline differs.
    """
    print(f"position={position} approved_bases={workspace.approved_bases}")
    result = None
    task, _, delivery = position.snapshot.partition(PUSH_SNAPSHOT)
    current_task, _, current_delivery = workspace.snapshot.partition(PUSH_SNAPSHOT)
    if task == current_task and position.review_base in workspace.approved_bases:
        # A different delivery range can hold unseen changes under the same row name.
        unseen = set() if delivery == current_delivery else {
            file.path for file in workspace.files[len(workspace.files) - len(workspace.push_files):]
        }
        shown = {file.path for file in workspace.files} - unseen
        result = replace(
            position, snapshot=workspace.snapshot, review_base=workspace.review_base, visited_pages=(),
            reviewed_files=tuple(path for path in position.reviewed_files if path in shown),
        )
    print(result)
    return result
