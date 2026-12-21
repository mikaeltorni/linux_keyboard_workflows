"""Include differing merged files in the scoped task checklist."""

from dataclasses import replace

from .models import DiffFile, ReviewWorkspace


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
    Returns: a combined review or the original task if no separate file needs checking.
    """
    print(f"workspace={workspace.root} repository={object.__repr__(repository)} resolve={resolve}")
    result = workspace
    if workspace.files and workspace.review_base:
        candidates = resolve((workspace.root,))
        if candidates and candidates[0].delivery_head:
            candidate, files = delivery_diff(repository, workspace.root, candidates)
            extras = tuple(file for file in files if file not in workspace.files)
            # A dirty checkout will create a new commit on acceptance. Its old
            # merged tip is not the patch that will be offered for publication.
            if extras and not repository.load_workspace(workspace.root).files:
                labels = delivery_labels(workspace.files, extras)
                result = replace(
                    workspace, files=workspace.files + labels, push_files=extras,
                    task_snapshot=workspace.snapshot,
                    snapshot=f"{workspace.snapshot}:push:{candidate.review_base}:{candidate.review_head}",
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
