"""Choose the monitor the code-review overlay is placed on.

Prefer the tallest portrait monitor and fall back to the primary monitor.
Set PHRASE_AUTOMATION_REVIEW_MONITOR=primary to keep reviews on primary.

Set the variable during installation
(``PHRASE_AUTOMATION_REVIEW_MONITOR=primary bash install.sh``, or answer the
installer prompt) or afterwards in ``~/.config/phrase-automation/env``, which
the ``phrase-automation-tmux`` user service loads through its
``EnvironmentFile=`` line; restart the service to apply a post-install edit.

The monitor is detected from cached RandR state (``xrandr --current
--query``), which never triggers hardware probing. Placement itself is done
by the overlay helper: the controller anchors the overlay at the selected
monitor's centre through ``CENTER_AT``; when no anchor is selected the
helper keeps its configured-primary-monitor placement.

Public surface:

  - :data:`REVIEW_MONITOR_ENV` — the environment variable name.
  - :func:`parse_review_monitor_mode` — normalize the env var to a mode.
  - :func:`is_vertical_output` — portrait test for one output.
  - :func:`select_vertical_output` — pick the tallest vertical output.
  - :func:`review_target_center` — screen-centre anchor of a geometry.
  - :func:`probe_review_target` — resolve the full review placement target.
  - :class:`ReviewTarget` — resolved geometry, anchor, mode and source.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from collections.abc import Callable, Mapping
from typing import NamedTuple

from ..notes.xrandr_current import (
    ConnectedOutput,
    cached_connected_outputs,
    cached_monitor_geometry,
    xrandr_current_argv,
)

#: Environment variable overriding the review-overlay monitor choice.
REVIEW_MONITOR_ENV = "PHRASE_AUTOMATION_REVIEW_MONITOR"

#: Override: always keep the review overlay on the primary monitor.
REVIEW_MONITOR_PRIMARY = "primary"
#: Default: use the vertical monitor when one is connected (primary fallback).
REVIEW_MONITOR_VERTICAL = "vertical"

#: All accepted mode values.
REVIEW_MONITOR_MODES = (
    REVIEW_MONITOR_PRIMARY,
    REVIEW_MONITOR_VERTICAL,
)

#: Seconds the cached RandR query may take before it is abandoned.
_PROBE_TIMEOUT_SECONDS = 2.0


class ReviewTarget(NamedTuple):
    """Resolved review-overlay placement.

    Fields: geometry - selected monitor ``(x, y, width, height)`` or ``None``
    when the probe failed; anchor_center - screen centre the overlay should be
    anchored to (``None`` leaves placement to the helper's primary monitor);
    mode - the normalized ``PHRASE_AUTOMATION_REVIEW_MONITOR`` mode; source -
    ``"vertical"``, ``"primary"`` or ``"probe-failed"``.
    """

    geometry: tuple[int, int, int, int] | None
    anchor_center: tuple[int, int] | None
    mode: str
    source: str


def _saved_review_mode() -> str:
    """Read the installer preference even when tmux omitted the service environment.
    Parameters: none.
    Returns: the last saved value or an empty string when unavailable.
    """
    print("parameters=none")
    path = Path.home() / ".config/phrase-automation/env"
    value = ""
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            key, separator, setting = line.partition("=")
            if separator and key.strip() == REVIEW_MONITOR_ENV:
                value = setting.strip().strip("'\"")
    except (OSError, UnicodeError):
        pass
    print(value)
    return value


def parse_review_monitor_mode(
    environ: Mapping[str, str] | None = None,
    *,
    logger=None,
) -> str:
    """Normalize the review-monitor env var to one of the mode constants.

    Parameters: environ - environment mapping (defaults to ``os.environ``);
        logger - optional centralized project logger for invalid values.
    Returns: vertical by default, primary for explicit or invalid overrides.
    """
    print(f"environ={None if environ is None else environ.get(REVIEW_MONITOR_ENV)!r} logger={logger}")
    env = os.environ if environ is None else environ
    setting = env.get(REVIEW_MONITOR_ENV)
    if setting is None and environ is None:
        setting = _saved_review_mode()
    raw = (setting or "").strip().lower() or REVIEW_MONITOR_VERTICAL
    mode = raw if raw in REVIEW_MONITOR_MODES else REVIEW_MONITOR_PRIMARY
    if raw and mode != raw and logger is not None:
        logger.warn(
            "review_monitor.py:invalid_review_monitor_mode",
            value=raw,
            fallback=REVIEW_MONITOR_PRIMARY,
        )
    print(mode)
    return mode


def is_vertical_output(output: ConnectedOutput) -> bool:
    """Return whether one output is portrait (height greater than width).

    Parameters: output - parsed connected output with active geometry.
    Returns: True when the output is taller than wide.
    """
    print(f"output={output}")
    result = output.height > output.width
    print(result)
    return result


def select_vertical_output(
    outputs: list[ConnectedOutput],
) -> ConnectedOutput | None:
    """Pick the tallest vertical output from cached RandR outputs.

    Parameters: outputs - every active connected output.
    Returns: the vertical output with the greatest height (first on ties), or
        ``None`` when no output is portrait.
    """
    print(f"outputs={outputs}")
    vertical = [output for output in outputs if is_vertical_output(output)]
    result = max(vertical, key=lambda output: (output.height, output.width), default=None)
    print(result)
    return result


def review_target_center(
    geometry: tuple[int, int, int, int],
) -> tuple[int, int]:
    """Return the screen-centre anchor of a monitor geometry.

    Parameters: geometry - ``(x, y, width, height)`` monitor rectangle.
    Returns: ``(x + width // 2, y + height // 2)``.
    """
    print(f"geometry={geometry}")
    x, y, width, height = (int(value) for value in geometry)
    result = (x + width // 2, y + height // 2)
    print(result)
    return result


def probe_review_target(
    *,
    environ: Mapping[str, str] | None = None,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    logger=None,
) -> ReviewTarget:
    """Resolve where the code-review overlay should be placed.

    Parameters: environ - environment mapping (defaults to ``os.environ``);
        run - injectable ``subprocess.run`` replacement; logger - optional
        centralized project logger for probe failures.
    Returns: the ReviewTarget with the selected geometry, anchor centre, mode
        and source; a failed probe yields ``None`` geometry/anchor so the
        overlay helper keeps its primary-monitor placement.
    """
    print(f"environ={None if environ is None else environ.get(REVIEW_MONITOR_ENV)!r} run={run} logger={logger}")
    mode = parse_review_monitor_mode(environ, logger=logger)
    try:
        output = run(
            xrandr_current_argv("--query"),
            capture_output=True,
            text=True,
            timeout=_PROBE_TIMEOUT_SECONDS,
            check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError) as error:
        if logger is not None:
            logger.warn("review_monitor.py:probe_failed", error=str(error))
        result = ReviewTarget(None, None, mode, "probe-failed")
        print(result)
        return result
    outputs = cached_connected_outputs(output or "")
    primary = cached_monitor_geometry(output or "", fallback=True)
    if mode != REVIEW_MONITOR_PRIMARY:
        vertical = select_vertical_output(outputs)
        if vertical is not None:
            geometry = (vertical.x, vertical.y, vertical.width, vertical.height)
            result = ReviewTarget(
                geometry, review_target_center(geometry), mode, "vertical"
            )
            print(result)
            return result
    result = ReviewTarget(primary, None, mode, "primary")
    print(result)
    return result
