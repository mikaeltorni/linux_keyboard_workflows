"""Review actions shared by the GTK helper and the input listener."""

import hashlib
import os
import socket

CODE_REVIEW_OVERLAY_COLOR = "rgba(44, 30, 65, 0.97)"
DECLINE_BUTTON = "[ Decline file · D ]"
EDITOR_BUTTON = "[ Open repository · Ctrl+Shift+E ]   A agent · Super+J return"


REVIEW_ACTIONS = {EDITOR_BUTTON: b"review-editor", DECLINE_BUTTON: b"review-decline"}


def review_inset(pixels: int) -> int:
    """Round two percent of one monitor dimension to the nearest pixel.
    Parameters: pixels - monitor width or height.
    Returns: space reserved on each opposite edge.
    """
    print(f"{pixels=}")
    result = (pixels + 25) // 50
    print(result)
    return result


def review_address(runtime: str) -> str:
    """Identify this desktop's review listener.
    Parameters: runtime - session runtime directory.
    Returns: Linux abstract socket address.
    """
    print(f"{runtime=}")
    address = "\0acc-terminal-review-" + hashlib.sha256(os.fsencode(runtime)).hexdigest()
    print(address)
    return address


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
