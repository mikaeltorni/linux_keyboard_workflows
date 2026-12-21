"""Explicit, session-scoped push confirmation without a file walkthrough."""

from dataclasses import dataclass

from evdev import ecodes

from .local_range import LocalRange
from ..notes.project_unpushed import push_session_review_candidate


@dataclass(frozen=True)
class SkipPrompt:
    """A confirmation bound to the review that discovered its targets."""

    generation: int
    text: str
    targets: tuple = ()


def current_prompt(controller):
    """Ignore stale frames after closing or changing sessions.
    Parameters: controller - the review being rendered or routed.
    Returns: its current prompt or None. Silent on the input thread.
    """
    prompt = getattr(controller, "_skip_prompt", None)
    return prompt if prompt and prompt.generation == controller._generation else None


def skip_walkthrough(self):
    """Offer publication for committed session changes without approving them.
    Parameters: self - active review controller.
    Returns: consumed input decision. Silent on the input thread.
    """
    with self._lock:
        if (not self.active or self.accepting or self.pending_completion is not None
                or self._vibe_confirm_ui or self._edits or self._decline_generation == self._generation
                or current_prompt(self)):
            return False, None, None
        if self._push_review:
            plan = None if self._batch_position else self._session_plan
            items = tuple(p.candidate for p in plan.patches) if plan else (self._push_candidate,)
            _offer(self, items)
        elif self.sessions and (self._required_close or self._completion_review):
            from .controller import WINDOW_ACTION_COMPLETE

            session = self.sessions[self.session_index]
            if self._window_action != WINDOW_ACTION_COMPLETE:
                self._skip_review()
                return False, None, None
            paths = session.review_worktrees
            if paths is None:
                paths = (str(self.workspace.root) if self.workspace else session.project_path,)
            self._generation += 1
            generation = self._generation
            self.loading = False
            self._skip_prompt = SkipPrompt(generation, "Finding committed push targets… Esc cancels")
            self._present()
            self._submit(lambda: _discover(self, generation, paths), name="review-skip-targets")
        return False, None, None


def _discover(controller, generation, paths):
    """Resolve the same exact checkout targets as the terminal reviewer off-thread.
    Parameters: controller - owning reviewer; generation - original review; paths - recorded checkout roots.
    Returns: None.
    """
    print(f"controller={object.__repr__(controller)} generation={generation} paths={paths}")
    from .controller import build_session_review_candidates

    try:
        targets = build_session_review_candidates(paths, exact_checkout=True)
    except Exception as error:
        targets = None
        print(type(error).__name__)
    with controller._lock:
        if controller.active and controller._generation == generation:
            if targets is None:
                controller._skip_prompt = SkipPrompt(generation, "Could not check push targets. Esc cancels.")
                controller._present()
            elif targets:
                _offer(controller, targets)
            else:
                controller._skip_prompt = None
                controller._skip_review()
    print(None)


def _offer(controller, items):
    """Display eligible targets without turning local-only ranges into pushes.
    Parameters: controller - locked reviewer; items - session candidates in review order.
    Returns: None. Silent on the input thread.
    """
    targets = tuple(item for item in items if item and not isinstance(item, LocalRange))
    if targets:
        close = not controller._push_review or controller._push_closes_task
        action = " and close task" if close else ""
        lines = [f"Skip walkthrough · {len(targets)} committed target(s)",
                 f"Enter = request push{action} · Esc = cancel",
                 "Only committed changes. Earlier deliveries may still require review."]
        lines.extend(f"{item.project_name} → {item.display_target} {item.review_head[:10]}" for item in targets)
        text = "\n".join(lines)
    else:
        text = "Review only · no push target. Esc = cancel"
    controller._skip_prompt = SkipPrompt(controller._generation, text, targets)
    controller._present()


def handle_skip_key(controller, prompt, code, plain):
    """Consume only a separate plain Enter as approval of the displayed targets.
    Parameters: controller - locked reviewer; prompt - displayed scope; code - physical key; plain - no modifiers.
    Returns: consumed decision. Silent on the input thread.
    """
    if controller.accepting:
        return False, None, None
    if code in (ecodes.KEY_ESC, ecodes.KEY_LEFT, ecodes.KEY_BACKSPACE):
        return controller.close()
    if not plain or not prompt.targets or code not in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
        return False, None, None
    controller._skip_prompt = None
    if controller._push_review:
        if controller._batch_position or not controller._session_plan:
            controller._check_push_approval(push=True)
        else:
            submit = controller._push_on_project
            controller.close()
            for item in prompt.targets:
                submit(item)
    else:
        controller.accepting = True
        controller._skip_prompt = SkipPrompt(prompt.generation, "Requesting pushes…")
        controller._present()
        controller._submit(lambda: _publish(controller, prompt), name="review-skip-push")
    return False, None, None


def _publish(controller, prompt):
    """Request each pinned delivery and leave the task open on failure.
    Parameters: controller - initiating reviewer; prompt - confirmed target snapshot.
    Returns: None.
    """
    print(f"controller={object.__repr__(controller)} prompt={object.__repr__(prompt)}")
    from .controller import request_review_push

    failures = []
    for item in prompt.targets:
        try:
            if item.delivery_repo:
                detail = request_review_push(item)
                if detail.startswith("Push blocked"):
                    failures.append(f"{item.project_name}: {detail}")
                elif detail.startswith("Queued"):
                    controller.refresh_queued_review_hint(item.delivery_repo, waiting=detail, announce=False)
            else:
                results = push_session_review_candidate(item)
                if not results or not all(ok for _, ok, _ in results):
                    failures.append(item.project_name)
        except Exception as error:
            failures.append(f"{item.project_name}: {type(error).__name__}")
    with controller._lock:
        if controller.active and controller._generation == prompt.generation:
            controller.accepting = False
            if failures:
                text = f"{len(failures)} push request(s) failed · task kept open · Esc to exit\n"
                controller._skip_prompt = SkipPrompt(prompt.generation, text + "\n".join(failures))
                controller._present()
            else:
                controller._skip_prompt = None
                controller._completion_without_review = True
                controller._complete_scoped_session(controller.sessions[controller.session_index], silent=True)
    print(None)
