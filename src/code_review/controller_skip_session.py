"""One-press skip of the visible CLI session in the taskbar's batch."""

from evdev import ecodes

from ..key_routing import UNHANDLED
from .controller_skip_queue import queue_skip_enabled


def skip_queued_session(self, key):
    """Request every push of the visible session and open the next one.

    Parameters: self - locked review controller; key - review key press.
    Returns: the key decision, or UNHANDLED. Silent on the input thread.
    """
    if (
        not key.ctrl_down or key.alt_down or key.shift_down
        or key.code not in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER)
        or not queue_skip_enabled(self) or not self._session_plan
    ):
        return UNHANDLED
    request_session(self, "Skipping this session...")
    return False, None, None


def request_session(self, notice: str) -> None:
    """Save every push of the visible plan once, then open the next plan.

    Parameters: self - locked review controller; notice - progress text shown while saving.
    Returns: None. Silent on the input thread.
    """
    if not self.accepting:
        self.accepting = True
        self._review_notice = notice
        self._present()
        generation, plan = self._generation, self._session_plan
        save, access = self._save_submission, self._queue_skip
        self._submit(lambda: _save_session(self, generation, plan, save, access), name="review-skip-session")


def _save_session(controller, generation, plan, save, access) -> None:
    """Persist the session's requests, publish them, then advance or report failures.

    Parameters: controller - initiating reviewer; generation - skipped review; plan - its session plan;
        save - durable request writer; access - batch publisher and advance callback.
    Returns: None.
    """
    print(f"controller={object.__repr__(controller)} generation={generation} patches={len(plan.patches)} save={save} access={access}")
    saved, failed, errors = [], [], []
    for patch in tuple(plan.patches):
        try:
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
