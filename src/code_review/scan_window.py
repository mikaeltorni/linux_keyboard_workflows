"""Own the review window shown while a click's Git scan is still running."""


def close_for_replacement(controller) -> None:
    """Suspend the outgoing review under the caller's controller lock.

    Parameters: controller - reviewer about to start a title lookup or taskbar scan.
    Returns: None.
    """
    print(f"controller={object.__repr__(controller)}")
    if controller.active or controller.preparing_open:
        controller.close()
    else:
        controller._cancel_vibe_result_timer()
    print(None)


def begin_scan(controller, message: str, *, target: str | None = None) -> int:
    """Show a cancellable window immediately, before any Git work.

    Parameters: controller - review controller; message - status text for the window;
        target - terminal identity or None for the queued review.
    Returns: a fresh token, or zero for a duplicate click on the same pending scan.
    """
    print(f"controller={object.__repr__(controller)} message={message} target={target}")
    with controller._lock:
        if controller._scan_message and controller._scan_target == target:
            print(0)
            return 0
        close_for_replacement(controller)
        controller._scan_target = target
        controller._generation += 1
        controller._edits = controller._baseline = None
        controller.pending_completion = None
        controller._open_request = None
        controller._push_review = controller._required_close = False
        controller._vibe_confirm_ui = controller._vibe_result_visible = False
        controller._completion_on_close = controller._push_on_close = None
        controller._scan_message = message
        controller.active = controller.preparing_open = controller.loading = True
        controller._present(reopen=True)
        token = controller._generation
    print(token)
    return token


def scan_is_current(controller, token: int) -> bool:
    """Check that a scan still owns the window.

    Parameters: controller - review controller; token - value from begin_scan.
    Returns: False once the window was cancelled, claimed or replaced.
    """
    print(f"controller={object.__repr__(controller)} token={token}")
    result = bool(controller._scan_message) and controller._generation == token
    print(result)
    return result


def claim_scan(controller, token: int) -> bool:
    """Hand the visible window to the review that the scan prepared.

    Parameters: controller - review controller; token - value from begin_scan.
    Returns: whether the caller may open its review in this window.
    """
    print(f"controller={object.__repr__(controller)} token={token}")
    with controller._lock:
        result = scan_is_current(controller, token)
        if result:
            controller._scan_message = ""
            controller._scan_handoff = True
            controller.active = controller.preparing_open = controller.loading = False
    print(result)
    return result


def cancel_scan(controller, token: int) -> None:
    """Close the window when its scan ended without a review.

    Parameters: controller - review controller; token - value from begin_scan.
    Returns: None.
    """
    print(f"controller={object.__repr__(controller)} token={token}")
    with controller._lock:
        if scan_is_current(controller, token):
            controller.close()
    print(None)
