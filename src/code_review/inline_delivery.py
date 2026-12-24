"""Include differing merged files in the scoped task checklist."""

from dataclasses import replace

from .models import PUSH_SNAPSHOT, DiffFile, ReviewWorkspace


def delivery_diff(repository, root, candidates):
    """Read the exact immutable range used by the close confirmation.
    Parameters: repository - Git review reader; root - selected checkout; candidates - scoped targets.
    Returns: the selected target and committed files, or no target and an empty tuple.
    """
    print(f"repository={object.__repr__(repository)} root={root} candidates={len(candidates)}")
    candidate = candidates[0] if candidates and candidates[0].delivery_repo else None
    files = ()
    if candidate:
        files = repository.load_unpushed_workspace(
            root, branch=candidate.branch_name, base_ref=candidate.review_base,
            head_ref=candidate.review_head,
        ).files
    print(f"candidate={candidate.review_head if candidate else None} files={len(files)}")
    return candidate, files


def include_delivery(workspace: ReviewWorkspace, repository, resolve) -> ReviewWorkspace:
    """Append distinct push versions with independent checklist and resume identities.
    Parameters: workspace - original task diff; repository - Git reader; resolve - session target lookup.
    Returns: a combined review with its clean checkout delivery pinned for confirmation.
    """
    print(f"workspace={workspace.root} repository={object.__repr__(repository)} resolve={resolve}")
    result = workspace
    if workspace.files and workspace.review_base:
        candidates = resolve((workspace.root,))
        # Acceptance creates a new commit for dirty files, invalidating the old target.
        if (candidates and candidates[0].delivery_repo
                and not repository.load_workspace(workspace.root).files):
            candidate, files = delivery_diff(repository, workspace.root, candidates)
            extras = tuple(file for file in files if file not in workspace.files)
            result = replace(workspace, close_delivery=candidate)
            if extras:
                labels = delivery_labels(workspace.files, extras)
                result = replace(
                    result, files=workspace.files + labels, push_files=extras,
                    task_snapshot=workspace.snapshot,
                    snapshot=f"{workspace.snapshot}{PUSH_SNAPSHOT}{candidate.review_base}:{candidate.review_head}",
                )
    print(f"root={result.root} files={len(result.files)} push_files={len(result.push_files)}")
    return result


def reload_task(repository, root, base, offer_push, resolve) -> ReviewWorkspace:
    """Rebuild the task checklist from its pinned baseline after editing or before acceptance.
    Parameters: repository - Git reader; root - checkout; base - task baseline; offer_push - include
        merged changes at completion; resolve - session target lookup.
    Returns: the refreshed task with any current push rows.
    """
    print(f"repository={object.__repr__(repository)} root={root} base={base} offer_push={offer_push} resolve={resolve}")
    workspace = repository.load_completion_workspace(root, base_ref=base)
    result = include_delivery(workspace, repository, resolve) if offer_push else workspace
    print(f"root={result.root} files={len(result.files)}")
    return result


def delivery_labels(task: tuple[DiffFile, ...], extras: tuple[DiffFile, ...]) -> tuple[DiffFile, ...]:
    """Give each read-only push copy a unique display name even for literal suffixes.
    Parameters: task - editable task files; extras - original differing delivery files.
    Returns: rows with unique paths for progress tracking.
    """
    print(f"task={len(task)} extras={len(extras)}")
    used = {file.path for file in task}
    rows = []
    for file in extras:
        path = file.path + " [push]"
        while path in used:
            path += " [push]"
        used.add(path)
        rows.append(replace(file, path=path))
    result = tuple(rows)
    print(f"rows={len(result)}")
    return result


def reviewed_changes(workspace: ReviewWorkspace) -> tuple[DiffFile, ...]:
    """Remove checklist labels before comparing the reviewed changes with a push.
    Parameters: workspace - revalidated task and delivery review.
    Returns: exact reviewed files with original paths.
    """
    print(f"workspace={workspace.root}")
    count = len(workspace.push_files)
    result = workspace.files[:-count] + workspace.push_files if count else workspace.files
    print(f"files={len(result)}")
    return result


def is_push_copy(workspace: ReviewWorkspace, index: int) -> bool:
    """Identify a read-only delivery row before offering worktree actions.
    Parameters: workspace - combined diff; index - selected checklist position.
    Returns: whether the position belongs to the appended patch.
    """
    print(f"workspace={workspace.root} index={index}")
    result = bool(workspace.push_files and index >= len(workspace.files) - len(workspace.push_files))
    print(result)
    return result


def final_delivery(workspace, paths, accepted, coordinator):
    """Offer the checked delivery only on the last checkout of the session.
    Parameters: workspace - selected diff; paths - session checkouts; accepted - completed paths;
        coordinator - job panel available for submission.
    Returns: the pinned delivery or None.
    """
    print(f"workspace={object.__repr__(workspace)} paths={paths} accepted={accepted} "
          f"coordinator={object.__repr__(coordinator)}")
    candidate = None
    if workspace and coordinator is not None and workspace.close_delivery:
        remaining = set(paths or ()) - (accepted or set()) - {str(workspace.root)}
        if not remaining:
            candidate = workspace.close_delivery
    print(candidate.review_head if candidate else None)
    return candidate


def delivery_action(code, ctrl, alt, shift):
    """Route final review keys without interpreting modified shortcuts as approval.
    Parameters: code - evdev key; ctrl - Control held; alt - Alt held; shift - Shift held.
    Returns: selected action, ignore for modified submission, or None for navigation.
    """
    print(f"code={code} ctrl={ctrl} alt={alt} shift={shift}")
    from evdev import ecodes
    from ..hotkey.notes_keymap import REVIEW_CLOSE_KEYCODE, REVIEW_PUSH_KEYCODE

    action = {
        ecodes.KEY_ENTER: "push_close", ecodes.KEY_KPENTER: "push_close",
        REVIEW_PUSH_KEYCODE: "push", REVIEW_CLOSE_KEYCODE: "close",
    }.get(code)
    if ctrl and not (alt or shift) and action == "push_close":
        action = None  # Ctrl+Enter retains the separate skip-review flow.
    elif action and (ctrl or alt or shift):
        action = "ignore"
    print(action)
    return action


def review_changed(refreshed, snapshot, files, required, pinned):
    """Check the target as well as file contents before honoring a review.
    Parameters: refreshed - latest workspace; snapshot - expected checkout state; files - reviewed rows;
        required - scoped close review; pinned - destination approved on the file screen, if any.
    Returns: reason to restart the review, or an empty string.
    """
    print(f"refreshed={refreshed.root} snapshot={snapshot} files={len(files)} required={required} "
          f"pinned={pinned.review_head if pinned else None}")
    reason = ""
    if pinned and refreshed.close_delivery != pinned:
        reason = "Push target changed. Review again before submitting."
    elif ((snapshot and refreshed.snapshot != snapshot)
          or (required and (snapshot or pinned) and refreshed.files != files)):
        reason = "Worktree changed during review; the diff was refreshed. Review it again before accepting."
    print(reason)
    return reason


def submit_delivery(action, candidate, session, record, dismiss, push, complete):
    """Apply a verified purple-menu choice to the initiating session.
    Parameters: action - selected operation; candidate - verified delivery; session - original target;
        record - save review; dismiss - release input; push - enqueue push; complete - enqueue completion.
    Returns: None.
    """
    print(f"action={action} candidate={candidate.review_head} session=<redacted> "
          f"record={record} dismiss={dismiss} push={push} complete={complete}")
    if candidate.delivery_head:
        record(candidate)
    if action == "push":
        dismiss()
        push(candidate)
    else:
        complete(
            [session.note_id], session.task_description or session.project_name,
            tmux_name=session.tmux_name, push_candidate=candidate if action == "push_close" else None,
        )
    print(None)
