"""Bind the native write plan to custom writer callbacks."""
import sys
from functools import partial

from ...base_component import BaseComponent
from ...native import review_module
from . import ClipboardWriteStrategy


def _build(group, text, command_writer=None):
    """Create callbacks for one platform or the full native fallback order.
    Parameters: group - platform; text - clipboard payload; command_writer - optional utility callback.
    Returns: ordered writer attempts.
    """
    print(f"group={group} text=<redacted> command_writer=<callback>", file=sys.stderr)
    module = review_module()
    result = module.clipboard_strategies(
        group, ClipboardWriteStrategy, module.local_clipboard, command_writer, text
    )
    print([item.name for item in result], file=sys.stderr)
    return result


class ClipboardWriteStrategyBuilder(BaseComponent):
    """Expose the established builder methods as native strategy selections."""

    build_all = staticmethod(partial(_build, "all"))
    _build_wayland_strategies = staticmethod(partial(_build, "wayland"))
    _build_terminal_strategies = staticmethod(partial(_build, "terminal"))
    _build_macos_strategies = staticmethod(partial(_build, "macos"))
    _build_powershell_strategies = staticmethod(partial(_build, "powershell"))
    _build_termux_strategies = staticmethod(partial(_build, "termux"))
    _build_x11_strategies = staticmethod(partial(_build, "x11"))
    _build_toolkit_strategies = staticmethod(partial(_build, "toolkit"))
