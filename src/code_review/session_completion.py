"""One explicit decision over verified F4 deliveries in the selected terminal."""

from dataclasses import dataclass, replace
from pathlib import Path

from .inline_delivery import delivery_action, final_delivery
from ..notes.delivery_approvals import moved_only_by_approval
from ..notes.project_unpushed import UnpushedPushCandidate


@dataclass(frozen=True)
class SessionDelivery:
    """Immutable checkout targets shown together before authorization."""

    targets: tuple[UnpushedPushCandidate, ...]

    @property
    def display_target(self):
        """Summarize the scope of the final keyboard action.
        Parameters: self - confirmed set of worktrees.
        Returns: target count and distinct destinations.
        """
        print(f"self={object.__repr__(self)}")
        destinations = ", ".join(dict.fromkeys(item.display_target for item in self.targets))
        result = f"{len(self.targets)} worktrees ({destinations})"
        print(result)
        return result


def checked_targets(scope, paths, progress, selected):
    """Match complete checklists and verified approvals to their pinned deliveries.
    Parameters: scope - indexed session; paths - exact ACC roots; progress - inactive checklists;
        selected - current fully checked root, or None for a settled confirmation.
    Returns: all eligible targets in session order, or an empty tuple while review remains.
    """
    print(f"scope={object.__repr__(scope)} paths={paths} progress={len(progress)} selected={selected}")
    targets = []
    for path in map(Path, paths):
        if path in scope.published or path in scope.dismissed:
            continue
        target = scope.deliveries.get(path)
        if target is None:
            print(())
            return ()
        if path != selected and path not in scope.reviewed:
            saved = progress.get(path)
            if not saved or not scope.files[path] or not set(saved.reviewed_files).issuperset(scope.files[path]):
                print(())
                return ()
        targets.append(target)
    result = tuple(targets)
    print([item.review_head for item in result])
    return result


def remaining_worktrees(self):
    """Find the other worktrees still awaiting traversal in this session.
    Parameters: self - reviewer displaying a completed checkout.
    Returns: outstanding paths after the selected checkout, wrapping to earlier skipped work.
    """
    print(f"self={object.__repr__(self)}")
    paths = self.sessions[self.session_index].review_worktrees or ()
    current = str(self.workspace.root) if self.workspace else ""
    start = paths.index(current) + 1 if current in paths else 0
    result = tuple(path for path in paths[start:] + paths[:start]
                   if path != current and path not in (self._accepted_worktrees or ()))
    print(result)
    return result


def confirm_local_commit(review, generation, dirty):
    """Pause automatic navigation when proceeding would commit local files.
    Parameters: review - active review controller; generation - original review request;
        dirty - fresh working tree diff.
    Returns: whether the worker must stop before acceptance.
    """
    print(f"review={object.__repr__(review)} generation={generation} dirty={dirty.root}")
    pause = bool(dirty.files)
    if pause:
        with review._lock:
            if review.active and review._generation == generation:
                review.accepting = False
                review.confirm_accept = True
                review.message = "Local changes · → or Enter to commit and continue"
                review._present()
    print(pause)
    return pause


def session_delivery(self):
    """Resolve the same final action for the footer and its key handler without I/O.
    Parameters: self - locked reviewer with a selected CLI.
    Returns: the complete pinned group, the ordinary single delivery or None.
    """
    print(f"self={object.__repr__(self)}")
    paths = self.sessions[self.session_index].review_worktrees
    pending = self.pending_completion is not None
    result = self._close_push_candidate if pending else final_delivery(
        self.workspace, paths, self._accepted_worktrees, self.job_coordinator,
    )
    if (self._required_close and self._multiple_cli_worktrees() and self._scope
            and self.job_coordinator is not None and not self._completion_without_review
            and (not pending or self._close_push_reviewed)):
        selected = self.workspace.root if not pending and self.workspace else None
        targets = checked_targets(self._scope, paths, self._scope_progress or {}, selected)
        if len(targets) > 1:
            result = SessionDelivery(targets)
    print(f"delivery={object.__repr__(result) if result else None}")
    return result


def require_unchanged(targets, repository, resolve):
    """Reject changed checkouts and push destinations before submitting any work.
    Parameters: targets - pinned session deliveries; repository - Git reader; resolve - candidate builder.
    Returns: None.
    """
    print(f"targets={[item.review_head for item in targets]} repository={object.__repr__(repository)} resolve={resolve}")
    for expected in targets:
        root = Path(expected.repo_path)
        current = resolve((root,), exact_checkout=True)
        # Advancing a checklist can add approval, but cannot revoke a previously verified one.
        if (len(current) != 1 or repository.load_workspace(root).files
                or (expected.delivery_already_reviewed and not current[0].delivery_already_reviewed)
                or (replace(current[0], delivery_already_reviewed=expected.delivery_already_reviewed) != expected
                    and not moved_only_by_approval(expected, current[0]))):
            raise RuntimeError(f"{root.name} changed. Reopen F4 to review the session again.")
    print(None)


def handle_delivery_choice(self, code, ctrl, alt, shift):
    """Route the final file or restored multi-worktree prompt through one decision.
    Parameters: self - locked reviewer; code - pressed key; ctrl - Control held; alt - Alt held; shift - Shift held.
    Returns: whether the delivery controls consumed the key.
    """
    print(f"self={object.__repr__(self)} code={code} ctrl={ctrl} alt={alt} shift={shift}")
    if (not self.sessions or self.loading or self._push_review
            or not (self.confirm_accept or self.pending_completion is not None)):
        print(False)
        return False
    action = delivery_action(code, ctrl, alt, shift)
    handled = False
    if action:
        offer = self._session_delivery()
        if isinstance(offer, SessionDelivery):
            handled = True
            if action != "ignore" and not self.accepting:
                self.accepting = True
                self._submit(
                    lambda generation=self._generation: self._submit_session(generation, action, offer),
                    name="review-verify-session",
                )
        elif offer and self.confirm_accept and self.pending_completion is None and not self.accepting:
            handled = True
            if action != "ignore":
                self._accept(action)
    print(handled)
    return handled


def submit_session(self, generation, action, offer):
    """Revalidate all selected deliveries on a worker before releasing the overlay.
    Parameters: self - reviewer; generation - original review identity; action - explicit choice;
        offer - displayed session targets.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} generation={generation} action={action} offer={object.__repr__(offer)}")
    from .controller import build_session_review_candidates

    try:
        require_unchanged(offer.targets, self.repository, build_session_review_candidates)
    except Exception as error:
        with self._lock:
            if self.active and generation == self._generation:
                self.accepting = False
                self.message = f"Session review changed. Reopen F4 before submitting.\n{error}"
                self._present()
        self._log("session_submit_rejected", error=str(error), level="warn")
        print(None)
        return
    with self._lock:
        if self.active and generation == self._generation:
            session = self.sessions[self.session_index]
            if action == "push":
                self.close()
                for target in offer.targets:
                    self._queue_side_push(target)
            else:
                if action == "close":
                    for target in offer.targets:
                        self._record_delivery_review(target)
                self._queue_note_completion(
                    [session.note_id], session.task_description or session.project_name,
                    tmux_name=session.tmux_name, push_candidate=offer if action == "push_close" else None,
                )
    print(None)


def save_requests(candidate, request):
    """Persist every confirmed request before a single task can be closed.
    Parameters: candidate - optional single delivery or session group; request - durable request writer.
    Returns: queued repository paths and their pending messages.
    """
    print(f"candidate={object.__repr__(candidate) if candidate else None} request={request}")
    targets = candidate.targets if isinstance(candidate, SessionDelivery) else (candidate,) if candidate else ()
    waiting = {}
    for target in targets:
        detail = request(target, publish=False)
        if detail.startswith("Queued"):
            waiting[target.delivery_repo] = detail
    print(f"queued={list(waiting)}")
    return waiting
