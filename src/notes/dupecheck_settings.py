"""Persisted refresh interval for the live duplicate-check preview.

The notes compose editor shows a live "closest existing notes" list under the
typing field (see :meth:`src.hotkey.notes_mode.NotesModeController._render_compose`).
Rescanning the store on literally every keystroke is wasteful, so the preview is
throttled to a user-configurable interval that lives in one small JSON file:

* :func:`dupecheck_settings_path` — where the value is stored
  (``$PHRASE_AUTOMATION_CONFIG_DIR`` / ``$XDG_CONFIG_HOME`` aware).
* :func:`read_dupecheck_interval` — the interval used by the compose preview;
  falls back to :data:`DEFAULT_DUPECHECK_INTERVAL_SECONDS` for a missing or
  malformed file so a bad edit never breaks note taking.
* :func:`write_dupecheck_interval` — the setter behind ``pa dupecheck_interval``.

:data:`INITIAL_DUPECHECK_DELAY_SECONDS` additionally delays the very first scan
of a draft, counted from the moment the user starts writing the sentence.

Values are seconds and are clamped to :data:`MIN_DUPECHECK_INTERVAL_SECONDS` ..
:data:`MAX_DUPECHECK_INTERVAL_SECONDS` so the preview can neither hammer the
store nor appear frozen.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

# Seconds between live duplicate-check rescans when the user has not chosen a
# value. Ten seconds keeps the list current while typing without rescanning on
# every keystroke.
DEFAULT_DUPECHECK_INTERVAL_SECONDS = 10.0

# Grace period before the *first* live duplicate check of a draft runs. The
# timer starts when the user begins writing the sentence (the compose buffer
# first becomes non-empty), so a half-typed word is not ranked against the
# store; every later refresh is governed by the interval above.
INITIAL_DUPECHECK_DELAY_SECONDS = 5.0

# Guard rails for the configured interval: below the minimum the scan would run
# on nearly every keystroke, above the maximum the list would look stale.
MIN_DUPECHECK_INTERVAL_SECONDS = 0.5
MAX_DUPECHECK_INTERVAL_SECONDS = 600.0

# JSON key holding the interval inside the settings document.
_INTERVAL_KEY = "interval_seconds"

# File name under the phrase-automation config directory.
_SETTINGS_FILE_NAME = "dupecheck.json"


def clamp_dupecheck_interval(seconds: float) -> float:
    """Return ``seconds`` limited to the supported interval range.

    Args:
        seconds: Requested refresh interval in seconds.

    Returns:
        The value clamped to
        ``[MIN_DUPECHECK_INTERVAL_SECONDS, MAX_DUPECHECK_INTERVAL_SECONDS]``.
    """
    return max(
        MIN_DUPECHECK_INTERVAL_SECONDS,
        min(MAX_DUPECHECK_INTERVAL_SECONDS, float(seconds)),
    )


def config_dir() -> Path:
    """Return the phrase-automation configuration directory.

    Honors ``PHRASE_AUTOMATION_CONFIG_DIR`` first (tests and sandboxed installs
    point it at a temporary directory), then ``XDG_CONFIG_HOME``, then
    ``~/.config/phrase-automation``.
    """
    explicit = os.environ.get("PHRASE_AUTOMATION_CONFIG_DIR")
    if explicit:
        return Path(explicit)
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base) if base else Path.home() / ".config"
    return root / "phrase-automation"


def dupecheck_settings_path(path: str | Path | None = None) -> Path:
    """Return the JSON file holding the duplicate-check settings.

    Args:
        path: Optional explicit file path (tests, alternate profiles).
    """
    if path is not None:
        return Path(path)
    return config_dir() / _SETTINGS_FILE_NAME


def read_dupecheck_interval(
    path: str | Path | None = None, *, logger: Any = None
) -> float:
    """Return the configured live duplicate-check interval in seconds.

    A missing, unreadable, or malformed settings file yields
    :data:`DEFAULT_DUPECHECK_INTERVAL_SECONDS`: the preview is a convenience,
    so a broken config must never raise into the compose editor.

    Args:
        path: Optional explicit settings file path.
        logger: Optional debug logger for a best-effort diagnostic on fallback.

    Returns:
        The clamped interval in seconds.
    """
    settings_path = dupecheck_settings_path(path)
    try:
        raw = settings_path.read_text(encoding="utf-8")
        value = float(json.loads(raw)[_INTERVAL_KEY])
    except (OSError, ValueError, TypeError, KeyError) as error:
        if logger is not None:
            # Best effort only: config diagnostics never abort note taking.
            logger.file_log(
                "info",
                "dupecheck_settings.py:interval_default",
                path=str(settings_path),
                reason=type(error).__name__,
                interval=DEFAULT_DUPECHECK_INTERVAL_SECONDS,
            )
        return DEFAULT_DUPECHECK_INTERVAL_SECONDS
    return clamp_dupecheck_interval(value)


def write_dupecheck_interval(
    seconds: float, path: str | Path | None = None, *, logger: Any = None
) -> float:
    """Persist the live duplicate-check interval and return the stored value.

    Args:
        seconds: Requested interval in seconds; clamped before writing.
        path: Optional explicit settings file path.
        logger: Optional debug logger for a best-effort write diagnostic.

    Returns:
        The clamped interval actually written to disk.

    Raises:
        OSError: When the settings file cannot be created or written; the CLI
            surfaces that to the user rather than silently dropping the setting.
    """
    stored = clamp_dupecheck_interval(seconds)
    settings_path = dupecheck_settings_path(path)
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings_path.write_text(
        json.dumps({_INTERVAL_KEY: stored}, indent=2) + "\n", encoding="utf-8"
    )
    if logger is not None:
        logger.file_log(
            "info",
            "dupecheck_settings.py:interval_written",
            path=str(settings_path),
            interval=stored,
        )
    return stored
