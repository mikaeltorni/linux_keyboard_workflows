"""Expand § sequence variables inside command-overlay commands.

Commands typed into the colored §ki/§km overlay can embed other configured
hotkey sequences as variables: ``§cat ls`` expands ``§cat`` to that binding's
payload (``cd /home/mk/projects/linux_automatic_window_tiling``) and inserts
``&&`` before ``ls`` before the command is handed to the kitty launcher.
Explicit separators such as ``§cat && ls`` are also preserved. The trigger
prefix is configurable through the ``command_variable_prefix`` config key
(default ``§``), so layouts that cannot type § inside the overlay can pick
e.g. ``$``.

Components:
    - CommandVariableExpander: Token-based expander over the configured bindings.

Usage example:
    expander = CommandVariableExpander(bindings=bindings, prefix="§")
    expander.expand("§cat ls")
    # -> "cd /home/mk/projects/linux_automatic_window_tiling && ls"
"""

from __future__ import annotations

import sys

from . import native
from .base_component import BaseComponent
from .hotkey_binding import HotkeyBinding
from .service_console import show_message

DEFAULT_PREFIX = "§"


class CommandVariableExpander(BaseComponent):
    """Replaces ``<prefix><sequence>`` tokens with binding payloads.

    A variable is the prefix followed by a whole alphanumeric token that
    exactly matches a configured binding sequence. Expansion by action:

    - ``change_directory`` -> ``cd <path>``
    - ``type_command``     -> the binding's command

    Unknown sequences, partial matches, and bindings without a textual payload
    are left verbatim so a typo never corrupts the command silently.
    """

    def __init__(
        self,
        bindings: list[HotkeyBinding] | None = None,
        prefix: str = DEFAULT_PREFIX,
        logger=None,
    ):
        """Initialize the expander and its native payload map.
        Parameters: self - new expander; bindings - configured bindings; prefix - variable prefix; logger - debug logger.
        Returns: None.
        """
        print(
            f"self={object.__repr__(self)} bindings=<redacted count={len(bindings) if bindings else 0}> "
            f"prefix={prefix!r} logger={logger.__class__.__name__}",
            file=sys.stderr,
        )
        super().__init__(logger)
        self.bindings = bindings or []
        self.prefix = prefix or DEFAULT_PREFIX
        self._payloads = native.call(
            "command_variable_payloads",
            quiet=True,
            bindings=[
                {
                    "sequence": binding.sequence,
                    "action": binding.action,
                    "path": binding.path,
                    "command": binding.command,
                }
                for binding in self.bindings
            ],
        )
        self.log_entry(
            "command_variable_expander.py_CommandVariableExpander.__init__",
            prefix=self.prefix,
            expandable_sequences=len(self._payloads),
        )
        print(None, file=sys.stderr)

    def expand(self, command_text: str | None) -> str | None:
        """Expand all variables in a command, leaving unknown tokens verbatim.
        Parameters: self - initialized expander; command_text - raw command or None.
        Returns: the expanded command, or the original falsy input.
        """
        print(
            f"self={object.__repr__(self)} command_text=<redacted chars={len(command_text) if command_text else 0}>",
            file=sys.stderr,
        )
        self.log_entry("command_variable_expander.py_expand", command_text=command_text)
        if not command_text:
            print(command_text, file=sys.stderr)
            return command_text
        expanded = native.call(
            "command_variable_expand",
            quiet=True,
            command_text=command_text,
            prefix=self.prefix,
            payloads=self._payloads,
        )
        if expanded != command_text:
            show_message(f"Expanded command variables: {command_text!r} -> {expanded!r}")
        print(f"expanded=<redacted chars={len(expanded)}>", file=sys.stderr)
        return expanded
