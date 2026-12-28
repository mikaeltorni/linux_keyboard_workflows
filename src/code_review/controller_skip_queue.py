"""Twice-confirmed skip of every review left in the taskbar's batch."""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace

from evdev import ecodes

from ..notes.project_unpushed import UnpushedPushCandidate
from .controller_skip import SkipPrompt, current_prompt

CONFIRMATIONS = 2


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


def _repository_rows(targets):
    """List each repository once in queue order, disambiguating shared names.

    Parameters: targets - pinned pending changes in queue order.
    Returns: repository labels. Silent on the input thread.
    """
    names = {}
    for item in targets:
        names.setdefault(item.delivery_repo or item.repo_path, item.project_name)
    counts = Counter(names.values())
    return [root if counts[name] > 1 else name for root, name in names.items()]


def _confirmation(generation: int, targets, step: int) -> QueueSkipPrompt:
    """Summarize repositories while retaining every pending change for approval.

    Parameters: generation - owning review; targets - pinned changes; step - confirmation number.
    Returns: the complete prompt. Silent on the input thread.
    """
    rows = _repository_rows(targets)
    noun = "repository" if len(rows) == 1 else "repositories"
    action = "continue" if step == 1 else "approve unread and request pushes"
    lines = [
        f"Skip review and request pushes for {len(rows)} {noun}? ({step}/{CONFIRMATIONS})",
        f"Enter = {action} · Esc = back to review",
        *rows,
    ]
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
