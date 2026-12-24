"""One push confirmation for every queued change that has no files left to review."""

from evdev import ecodes

from ..key_routing import UNHANDLED
from ..lazy_facade import facade_loader
from ..overlay.review_button import review_frame
from .controller_skip_queue import queue_skip_enabled
from .controller_skip_session import request_session

# hotkey.__init__ imports the review controller; resolve the keymap lazily.
_keymap = facade_loader(f"{__package__.rpartition('.')[0]}.hotkey", "notes_keymap")


def confirmation_open(self) -> bool:
    """Report whether the visible queue page is the shared confirmation.

    Parameters: self - review controller.
    Returns: whether its plan holds only changes without files. Silent on the input thread.
    """
    return bool(queue_skip_enabled(self) and self._session_plan and self._session_plan.confirm_only)


def confirm_empty_reviews(self, key):
    """Request every listed push with one plain Enter or P.

    Parameters: self - locked review controller; key - review key press.
    Returns: the key decision, or UNHANDLED. Silent on the input thread.
    """
    if (
        not confirmation_open(self) or key.ctrl_down or key.alt_down or key.shift_down
        or key.code not in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER, _keymap().REVIEW_PUSH_KEYCODE)
    ):
        return UNHANDLED
    request_session(self, "Requesting pushes...")
    return False, None, None


def render_confirmation(self) -> str:
    """List the waiting pushes by project instead of opening an empty diff for each.

    Parameters: self - review controller showing the confirmation.
    Returns: overlay text with its controls.
    """
    print(f"self={object.__repr__(self)}")
    current, total = self._batch_position
    candidates = [patch.candidate for patch in self._session_plan.patches]
    targets = {}
    for item in candidates:
        targets.setdefault((item.project_name, item.display_target), []).append(item)
    noun = "change" if len(candidates) == 1 else "changes"
    lines = [
        f"Queued review {current}/{total} · {len(candidates)} {noun} with no files left to review",
        "Already skipped, submitted or without a diff. Pushing still needs your approval.",
        "",
    ]
    for (project, target), items in targets.items():
        heads = ", ".join(item.review_head[:8] for item in items[:4])
        more = f" and {len(items) - 4} more" if len(items) > 4 else ""
        lines.append(f"{project} → {target} · {heads}{more}")
    if self._review_notice:
        lines.extend(("", self._review_notice))
    result = review_frame(lines, ["P / Enter = approve and push all · Esc end review"])
    print(f"review_chars={len(result)}")
    return result
