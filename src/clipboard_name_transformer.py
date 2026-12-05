"""Transform clipboard text into tool-friendly underscore-separated names."""

import re

from .base_component import BaseComponent


class ClipboardNameTransformer(BaseComponent):
    """Converts arbitrary clipboard names into underscore-delimited identifiers."""

    def __init__(self, logger=None):
        """
        Initialize the transformer with optional debug logging.

        Args:
            logger: Debug logger instance used for entry logs.
        """
        super().__init__(logger)
        self.log_entry("clipboard_name_transformer.py_ClipboardNameTransformer.__init__")

    def transform(self, raw_text: str) -> str:
        """
        Convert a raw clipboard string into an underscore-separated identifier.

        Non-alphanumeric separators are treated as boundaries. Tokens preserve the
        original letter casing to keep acronyms intact (e.g., SOC, SIEM).

        Args:
            raw_text: The raw clipboard text to convert.

        Returns:
            An underscore-separated identifier built from the alphanumeric tokens.
        """
        self.log_entry(
            "clipboard_name_transformer.py_transform",
            raw_length=len(raw_text),
        )
        tokens = re.findall(r"[A-Za-z0-9]+", raw_text)
        normalized_tokens = [self._normalize_token(token) for token in tokens if token]
        return "_".join(token for token in normalized_tokens if token)

    def _normalize_token(self, token: str) -> str:
        """Normalize a single token while preserving intent and acronyms.

        Args:
            token: A single alphanumeric token to normalize.

        Returns:
            The token unchanged when all-caps or numeric, capitalized when
            lower-case, otherwise left as-is to preserve mixed-case intent.
        """
        self.log_entry(
            "clipboard_name_transformer.py__normalize_token",
            token=token,
        )
        if token.isupper() or token.isnumeric():
            return token
        if token.islower():
            return token.capitalize()
        return token
