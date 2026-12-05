"""Detect whether the current process runs inside a kitty terminal.

The kitty clipboard kitten (``kitty +kitten clipboard``) talks to its
controlling terminal over an OSC-52 escape sequence. When invoked from a
process that is *not* attached to a kitty terminal — for example the detached
``phrase-automation-tmux.service`` interceptor — the kitten waits for a reply
that never arrives and blocks for several seconds before timing out. Gating the
kitty clipboard strategies on this check keeps both the read and write paths
fast and reliable off-terminal, while still using kitty when it genuinely owns
the clipboard.
"""

import os


def in_kitty_terminal() -> bool:
    """Return whether the process appears to run inside a kitty terminal.

    Returns:
        ``True`` when kitty-specific environment variables indicate an attached
        kitty terminal, ``False`` otherwise (including detached services).
    """
    if os.environ.get("KITTY_WINDOW_ID") or os.environ.get("KITTY_LISTEN_ON"):
        return True
    return "kitty" in os.environ.get("TERM", "")
