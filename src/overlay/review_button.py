"""Review actions shared by the GTK helper and the input listener."""

import os
import socket

from .. import native

CODE_REVIEW_OVERLAY_COLOR = "rgba(44, 30, 65, 0.97)"
REVIEW_FOOTER = "\n\ue0f8\n"
DECLINE_BUTTON = "[ Decline file · D ]"
EDITOR_BUTTON = "[ Open repository · Ctrl+Shift+E ]   A agent · Ctrl+Super+J return"


REVIEW_ACTIONS = {EDITOR_BUTTON: b"review-editor", DECLINE_BUTTON: b"review-decline"}


def review_frame(lines: list[str], controls: list[str]) -> str:
    """Separate scrolling review content from the fixed control rows.
    Parameters: lines - private review body; controls - ordered action hints.
    Returns: a marked overlay update.
    """
    print(f"lines_count={len(lines)} controls_count={len(controls)}")
    result = "\n".join(lines) + REVIEW_FOOTER + "\n".join(controls)
    print(f"review_chars={len(result)}")
    return result


def review_inset(pixels: int) -> int:
    """Round two percent of one monitor dimension to the nearest pixel.
    Parameters: pixels - monitor width or height.
    Returns: space reserved on each opposite edge.
    """
    print(f"{pixels=}")
    result = native.call("overlay_review_inset", quiet=True, pixels=pixels)
    print(result)
    return result


def review_address(runtime: str) -> str:
    """Identify this desktop's review listener.
    Parameters: runtime - session runtime directory.
    Returns: Linux abstract socket address.
    """
    print(f"{runtime=}")
    result = native.call("overlay_review_address", quiet=True, runtime=runtime)
    print(result)
    return result


def request_review_action(action: bytes = b"review-editor") -> bool:
    """Request the current selection without transmitting a filename.
    Parameters: action - editor or decline button message.
    Returns: whether the listener received the request.
    """
    print(f"{action=}")
    runtime = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_NONBLOCK) as sender:
            sender.sendto(action, review_address(runtime))
        sent = True
    except OSError:
        sent = False
    print(sent)
    return sent


request_editor = request_review_action
