"""Environment variable-based clipboard read strategies."""

import os


def build_strategies():  # noqa: ANN202
    """Return clipboard read strategies sourced from environment variables.

    Returns:
        List of ClipboardReadStrategy instances.
    """
    from . import ClipboardReadStrategy  # noqa: F811

    return [
        ClipboardReadStrategy(
            "env",
            lambda: os.environ.get("PHRASE_AUTOMATION_CLIPBOARD", "").strip() or None,
        )
    ]
