"""Twice-confirmed skip of every review left in the taskbar's batch."""

from collections.abc import Callable
from dataclasses import dataclass, replace

from evdev import ecodes

from ..notes.project_unpushed import UnpushedPushCandidate
from .controller_skip import SkipPrompt, current_prompt

CONFIRMATIONS = 2
LISTED_REVIEWS = 12


@dataclass(frozen=True)
class QueueSkip:
    """Batch access that only the taskbar's queue review supplies."""

    remaining: Callable[[], tuple[UnpushedPushCandidate, ...]]
    submit: Callable[[tuple[UnpushedPushCandidate, ...]], object]
    advance: Callable[[], object]


@dataclass(frozen=True)
class QueueSkipPrompt(SkipPrompt):
    """Pinned batch targets and the confirmation being asked; step 0 reports failures."""

    step: int = 1


def queue_skip_enabled(self) -> bool:
    """Report whether the visible review belongs to the taskbar's batch.

    Parameters: self - review controller.
    Returns: whether the skip-all shortcut applies. Silent on the input thread.
    """
    return bool(self.active and self._push_review and self._queue_skip is not None)


def skip_queue(self):
    """Ask for the first confirmation without changing any review.

    Parameters: self - review controller.
    Returns: consumed input decision. Silent on the input thread.
    """
    with self._lock:
        if not queue_skip_enabled(self) or self.accepting or current_prompt(self):
            return False, None, None
        if self._edits or self._decline_generation == self._generation:
            return False, None, None
        targets = self._queue_skip.remaining()
        if targets:
            self._skip_prompt = _confirmation(self._generation, targets, 1)
            self._present()
    return False, None, None


def _confirmation(generation: int, targets, step: int) -> QueueSkipPrompt:
    """Describe one confirmation of the pinned targets.

    Parameters: generation - owning review; targets - reviews to skip; step - confirmation number.
    Returns: the prompt to display. Silent on the input thread.
    """
    count = f"{len(targets)} queued review{'' if len(targets) == 1 else 's'}"
    if step == 1:
        lines = [f"Skip all {count}? (1/{CONFIRMATIONS})", "Enter = continue - Esc = back to review"]
    else:
        lines = [
            f"Really skip all {count}? (2/{CONFIRMATIONS})",
            "Enter = approve unread and request push - Esc = back to review",
        ]
    lines.extend(f"{item.project_name} - {item.display_target} {item.review_head[:10]}" for item in targets[:LISTED_REVIEWS])
    if len(targets) > LISTED_REVIEWS:
        lines.append(f"... and {len(targets) - LISTED_REVIEWS} more")
    return QueueSkipPrompt(generation, "\n".join(lines), tuple(targets), step)


def handle_queue_skip_key(controller, prompt: QueueSkipPrompt, code: int, plain: bool):
    """Advance, confirm or cancel the batch skip.

    Parameters: controller - locked reviewer; prompt - displayed step; code - physical key; plain - no modifiers.
    Returns: consumed input decision. Silent on the input thread.
    """
    if controller.accepting:
        return False, None, None
    if code in (ecodes.KEY_ESC, ecodes.KEY_LEFT, ecodes.KEY_BACKSPACE):
        if not prompt.step:
            # Some reviews were already submitted, so this batch view is stale.
            return controller.close()
        controller._skip_prompt = None
        controller._present()
        return False, None, None
    if not prompt.step or not plain or code not in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
        return False, None, None
    if prompt.step < CONFIRMATIONS:
        controller._skip_prompt = _confirmation(prompt.generation, prompt.targets, prompt.step + 1)
    else:
        controller.accepting = True
        controller._skip_prompt = replace(prompt, text="Skipping queued reviews.")
        save, submit = controller._save_submission, controller._queue_skip.submit
        controller._submit(lambda: _save_all(controller, prompt, save, submit), name="review-skip-queue")
    controller._present()
    return False, None, None


def _save_all(controller, prompt: QueueSkipPrompt, save, submit) -> None:
    """Persist every request, then publish the saved ones and report the rest.

    Parameters: controller - initiating reviewer; prompt - confirmed targets; save - durable request writer; submit - batch publisher.
    Returns: None.
    """
    print(f"controller={object.__repr__(controller)} targets={len(prompt.targets)} save={save} submit={submit}")
    saved, failures = [], []
    for item in prompt.targets:
        try:
            save(item)
            saved.append(item)
        except Exception as error:
            failures.append(f"{item.project_name}: {error}")
    if saved:
        submit(tuple(saved))
    with controller._lock:
        if controller.active and controller._generation == prompt.generation:
            controller.accepting = False
            if failures:
                noun = "review" if len(failures) == 1 else "reviews"
                text = f"{len(failures)} {noun} could not be skipped - Esc to exit\n" + "\n".join(failures)
                controller._skip_prompt = replace(prompt, text=text, step=0)
                controller._present()
            else:
                controller._skip_prompt = None
                controller.close()
    print(None)
