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

import re
from dataclasses import dataclass

from .base_component import BaseComponent
from .hotkey_binding import HotkeyBinding
from .service_console import show_message

DEFAULT_PREFIX = "§"
_COMMAND_SEPARATORS = ("&&", "||", ";", "|", "&", "\n")


@dataclass(frozen=True)
class _CommandPayload:
    text: str
    separates_following_command: bool = False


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
        """Initialize the expander.

        Args:
            bindings: Configured hotkey bindings available as variables.
            prefix: Token prefix that introduces a variable (default ``§``).
            logger: Debug logger instance used for entry logs.
        """
        super().__init__(logger)
        self.bindings = bindings or []
        self.prefix = prefix or DEFAULT_PREFIX
        self._payloads = self._build_payload_map(self.bindings)
        self._token_pattern = re.compile(
            re.escape(self.prefix) + r"([a-z0-9]+)", re.IGNORECASE
        )
        self.log_entry(
            "command_variable_expander.py_CommandVariableExpander.__init__",
            prefix=self.prefix,
            expandable_sequences=len(self._payloads),
        )

    def _build_payload_map(
        self,
        bindings: list[HotkeyBinding],
    ) -> dict[str, _CommandPayload]:
        """Map binding sequences to the text they expand to.

        Args:
            bindings: The configured hotkey bindings to derive expansions from.

        Returns:
            A mapping of lower-cased binding sequence to its expansion payload,
            covering ``change_directory`` and ``type_command`` bindings.
        """
        self.log_entry(
            "command_variable_expander.py__build_payload_map",
            bindings_count=len(bindings),
        )
        payloads: dict[str, _CommandPayload] = {}
        for binding in bindings:
            if binding.action == "change_directory" and binding.path:
                payloads[binding.sequence.lower()] = _CommandPayload(
                    text=f"cd {binding.path}",
                    separates_following_command=True,
                )
            elif binding.action == "type_command" and binding.command:
                payloads[binding.sequence.lower()] = _CommandPayload(
                    text=binding.command,
                )
        return payloads

    def _should_insert_separator(self, match: re.Match, payload: _CommandPayload) -> bool:
        """Return whether a cd payload needs ``&&`` before trailing command text.

        Args:
            match: The regex match for the expanded variable token, used to read
                the text that follows it.
            payload: The expansion payload for the matched variable.

        Returns:
            ``True`` when the payload changes directory and is followed by a
            command that is not already joined by a shell separator.
        """
        self.log_entry("command_variable_expander.py__should_insert_separator")
        if not payload.separates_following_command:
            return False
        following_text = match.string[match.end():]
        if not following_text.strip():
            return False
        next_token = following_text.lstrip(" \t")
        return not next_token.startswith(_COMMAND_SEPARATORS)

    def expand(self, command_text: str | None) -> str | None:
        """Expand all variables in a command, leaving unknown tokens verbatim.

        Args:
            command_text: Raw command typed into the command overlay.

        Returns:
            The command with every matching variable replaced, or the input
            unchanged when it is None/empty or contains no known variables.
        """
        self.log_entry("command_variable_expander.py_expand", command_text=command_text)
        if not command_text:
            return command_text

        def _replace(match: re.Match) -> str:
            """Return the expansion for one matched variable token.

            Args:
                match: The regex match for a single ``prefix``-led variable token.

            Returns:
                The payload text (optionally suffixed with ``&&``) for known
                variables, or the original matched text for unknown tokens.
            """
            payload = self._payloads.get(match.group(1).lower())
            if payload is None:
                return match.group(0)
            if self._should_insert_separator(match, payload):
                return f"{payload.text} &&"
            return payload.text

        expanded = self._token_pattern.sub(_replace, command_text)
        if expanded != command_text:
            show_message(f"Expanded command variables: {command_text!r} -> {expanded!r}")
        return expanded
