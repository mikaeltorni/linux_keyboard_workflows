"""One-press skip of the visible CLI session in CLI and taskbar batch reviews."""

from collections.abc import Callable
from dataclasses import dataclass

from evdev import ecodes

from ..key_routing import UNHANDLED
from ..notes.project_unpushed import UnpushedPushCandidate
from .models import LocalRange


@dataclass(frozen=True)
class SessionSkip:
    """Session-scoped publication and advance callbacks for Ctrl+Enter skip."""

    submit: Callable[[tuple[UnpushedPushCandidate, ...]], object]
    advance: Callable[[], object]


def session_skip_enabled(self) -> bool:
    """Report whether Ctrl+Enter can skip the visible CLI session review.

    Parameters: self - review controller.
    Returns: whether one-press session skip applies. Silent on the input thread.
    """
    return bool(
        self.active and self._push_review and getattr(self, "_session_plan", None)
        and (getattr(self, "_queue_skip", None) is not None or getattr(self, "_session_skip", None) is not None)
    )


def skip_queued_session(self, key):
    """Request every eligible push of the visible session and advance or close.

    Parameters: self - locked review controller; key - review key press.
    Returns: the key decision, or UNHANDLED. Silent on the input thread.
    """
    if (
        not key.ctrl_down or key.alt_down or key.shift_down
        or key.code not in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER)
        or not session_skip_enabled(self)
    ):
        return UNHANDLED
    request_session(self, "Skipping this session...")
    return False, None, None


def request_session(self, notice: str) -> None:
    """Save every eligible push of the visible plan once, then advance or close.

    Parameters: self - locked review controller; notice - progress text shown while saving.
    Returns: None. Silent on the input thread.
    """
    access = getattr(self, "_queue_skip", None) or getattr(self, "_session_skip", None)
    if not self.accepting and access is not None:
        self.accepting = True
        self._review_notice = notice
        self._present()
        generation, plan = self._generation, self._session_plan
        save = self._save_submission
        self._submit(lambda: _save_session(self, generation, plan, save, access), name="review-skip-session")


def _save_session(controller, generation, plan, save, access) -> None:
    """Persist the session's eligible requests, publish them, then advance or report failures.

    Parameters: controller - initiating reviewer; generation - skipped review; plan - its session plan;
        save - optional durable request writer; access - session publisher and advance callback.
    Returns: None.
    """
    print(f"controller={object.__repr__(controller)} generation={generation} patches={len(plan.patches)} save={save} access={access}")
    saved, failed, errors = [], [], []
    for patch in tuple(plan.patches):
        if isinstance(patch.candidate, LocalRange):
            continue
        try:
            if save is not None:
                save(patch.candidate)
            saved.append(patch.candidate)
        except Exception as error:
            failed.append(patch)
            errors.append(f"{patch.candidate.project_name}: {error}")
    if saved:
        access.submit(tuple(saved))
    with controller._lock:
        if controller.active and controller._generation == generation:
            controller.accepting = False
            if failed:
                # Saved patches leave the plan, so a retry requests only the failed ones.
                plan.patches[:] = failed
                plan.index = 0
                controller._load_push_candidate(*plan.select(0), reopen=False)
                controller._review_notice = "Could not skip: " + "; ".join(errors)
                controller._present()
            else:
                access.advance()
                if controller._generation == generation:
                    controller.close()
    print(None)
