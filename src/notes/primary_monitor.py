"""Discover the desktop's main monitor for default agent-window placement.

Agent terminals are placed with the ``MoveToMonitorN`` D-Bus methods of the
MonitorWindowHotkeys extension (see :mod:`.workspace_monitor_placement`). When
no monitor was configured for a project the terminals were left wherever the
window manager put them, which is the monitor holding the focused window — so
launching agents while a media player was focused on a side screen threw every
new window onto that screen. This module answers "which monitor is the main
one?" as a 1-based index in exactly the ``MoveToMonitorN`` numbering, so the
launch paths can default to it instead of following the focus.

Resolution order:

1. ``PHRASE_AUTOMATION_PRIMARY_MONITOR`` — explicit override (also used by
   tests and headless runs).
2. ``org.gnome.Mutter.DisplayConfig.GetCurrentState`` — authoritative. Its
   logical-monitor array is the same list, in the same order, that the Shell
   indexes with ``global.display``/``win.move_to_monitor``, and it carries the
   ``primary`` flag, so ``index + 1`` is the matching monitor number.
3. ``xrandr --current --query`` — X11 fallback for sessions without the Mutter service.
   Connected outputs with a geometry are listed in the same order Mutter builds
   its monitors from, so the position of the ``primary`` output maps the same
   way. (``xrandr --listmonitors`` must NOT be used for this: it reports the
   primary output *first*, which is a different numbering.)

The answer is cached against a cheap layout signature so callers can re-check
on every notes-menu open: :func:`refresh_primary_monitor` spawns one tiny
``xrandr --current --query`` (cached RandR state) and
only re-runs the real probe when the monitor layout actually changed.

Public surface:

  - :func:`monitor_layout_signature` — cheap fingerprint of the current layout.
  - :func:`probe_primary_monitor` — uncached probe (DisplayConfig, then xrandr).
  - :func:`resolve_primary_monitor` — cached primary monitor number.
  - :func:`refresh_primary_monitor` — fast re-check; re-probes on layout change.
  - :func:`default_placement_monitor` — configured monitor, else the primary one.
  - :func:`reset_primary_monitor_cache` — drop the cache (tests, layout resets).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
from collections.abc import Callable

from .workspace_monitor_placement import MONITOR_COUNT, normalize_monitor
from .xrandr_current import xrandr_current_argv

#: Explicit override for the main monitor number, e.g. ``PHRASE_AUTOMATION_PRIMARY_MONITOR=2``.
PRIMARY_MONITOR_ENV = "PHRASE_AUTOMATION_PRIMARY_MONITOR"

MUTTER_DISPLAY_CONFIG_BUS = "org.gnome.Mutter.DisplayConfig"
MUTTER_DISPLAY_CONFIG_PATH = "/org/gnome/Mutter/DisplayConfig"
MUTTER_DISPLAY_CONFIG_INTERFACE = "org.gnome.Mutter.DisplayConfig"

#: Seconds any monitor probe may take before it is abandoned. The probes run on
#: the hotkey thread when the notes menu opens, so they must never hang it.
_PROBE_TIMEOUT_SECONDS = 3.0

# One logical monitor inside ``GetCurrentState``:
#   (x, y, scale, uint32 transform, primary, [(connector, vendor, product, serial)], props)
# Only the first array element carries the ``uint32``/``@a{sv}`` type
# annotations, so the transform prefix is optional. Mode tuples inside the same
# payload start with a quoted string and therefore cannot match this shape.
_LOGICAL_MONITOR_RE = re.compile(
    r"\(-?\d+, -?\d+, [\d.]+, (?:uint32 )?\d+, (true|false), \[\('"
)

# ``xrandr --query`` line for a connected output that is actually active, e.g.
# ``DP-3 connected primary 3840x2160+0+2160 (normal ...)``.
_XRANDR_CONNECTED_RE = re.compile(
    r"^(?P<name>\S+) connected (?P<primary>primary )?\d+x\d+\+\d+\+\d+"
)

_CACHE_LOCK = threading.Lock()
_CACHED_MONITOR: int | None = None
_CACHED_SIGNATURE: str | None = None
_CACHE_VALID = False


def _run_command(
    argv: list[str],
    *,
    run: Callable[..., subprocess.CompletedProcess[str]],
    which: Callable[[str], str | None],
    logger=None,
) -> str | None:
    """Run one short probe command and return its stdout, or ``None``.

    Args:
        argv: Command line whose first element is looked up on ``PATH``.
        run: Injectable ``subprocess.run`` replacement.
        which: Injectable executable lookup.
        logger: Optional centralized project logger.

    Returns:
        Captured stdout when the command exists and exited ``0``, else ``None``.
    """
    executable = which(argv[0])
    if not executable:
        if logger is not None:
            logger.warn("primary_monitor.py:probe_missing_tool", tool=argv[0])
        return None
    try:
        result = run(
            [executable, *argv[1:]],
            check=False,
            capture_output=True,
            text=True,
            timeout=_PROBE_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError) as error:
        if logger is not None:
            logger.warn(
                "primary_monitor.py:probe_failed",
                tool=argv[0],
                error=str(error),
            )
        return None
    if result.returncode != 0:
        if logger is not None:
            logger.warn(
                "primary_monitor.py:probe_rejected",
                tool=argv[0],
                status=result.returncode,
            )
        return None
    return result.stdout or ""


def monitor_layout_signature(
    *,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    which: Callable[[str], str | None] | None = None,
    logger=None,
) -> str | None:
    """Return a cheap fingerprint of the current monitor layout.

    ``xrandr --current --query`` includes connected outputs, geometry and
    the primary marker. Monitor enumeration (``--listmonitors`` and
    ``--listactivemonitors``) still triggers NVIDIA hardware detection even
    with ``--current``, so it must not be used on this frequent path.

    Args:
        run: Injectable ``subprocess.run`` replacement.
        which: Injectable executable lookup.
        logger: Optional centralized project logger.

    Returns:
        The normalized command output, or ``None`` when the layout cannot be
        fingerprinted (no ``xrandr``, or the probe failed).
    """
    stdout = _run_command(
        xrandr_current_argv("--query"),
        run=run,
        which=which or shutil.which,
        logger=logger,
    )
    if stdout is None:
        return None
    return " ".join(stdout.split())


def _primary_from_display_config(payload: str) -> int | None:
    """Return the 1-based primary monitor from a ``GetCurrentState`` payload."""
    flags = [match.group(1) for match in _LOGICAL_MONITOR_RE.finditer(payload)]
    if not flags:
        return None
    for index, flag in enumerate(flags):
        if flag == "true":
            return normalize_monitor(index + 1) if index < MONITOR_COUNT else None
    return None


def _primary_from_xrandr(payload: str) -> int | None:
    """Return the 1-based primary monitor from ``xrandr --query`` output."""
    primary_index: int | None = None
    active = 0
    for line in payload.splitlines():
        match = _XRANDR_CONNECTED_RE.match(line.strip())
        if match is None:
            continue
        if match.group("primary") and primary_index is None:
            primary_index = active
        active += 1
    if primary_index is None or primary_index >= MONITOR_COUNT:
        return None
    return normalize_monitor(primary_index + 1)


def _env_override(environ: dict[str, str] | None, *, logger=None) -> int | None:
    """Return the explicitly configured main monitor, or ``None``.

    Args:
        environ: Injectable environment mapping (defaults to ``os.environ``).
        logger: Optional centralized project logger.

    Returns:
        The 1-based monitor from ``PHRASE_AUTOMATION_PRIMARY_MONITOR``, or
        ``None`` when it is unset or not a usable monitor number.
    """
    source_env = os.environ if environ is None else environ
    raw = (source_env.get(PRIMARY_MONITOR_ENV) or "").strip()
    if not raw:
        return None
    try:
        return normalize_monitor(int(raw))
    except ValueError:
        if logger is not None:
            logger.warn("primary_monitor.py:override_invalid", value=raw)
        return None


def probe_primary_monitor(
    *,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    which: Callable[[str], str | None] | None = None,
    environ: dict[str, str] | None = None,
    logger=None,
) -> int | None:
    """Probe the desktop for its main monitor, ignoring any cached answer.

    Args:
        run: Injectable ``subprocess.run`` replacement.
        which: Injectable executable lookup.
        environ: Injectable environment mapping (defaults to ``os.environ``).
        logger: Optional centralized project logger.

    Returns:
        The 1-based ``MoveToMonitorN`` number of the main monitor, or ``None``
        when the desktop cannot be probed (headless runs, missing tools). A
        ``None`` result must leave placement untouched rather than guess.
    """
    resolved_which = which or shutil.which
    override = _env_override(environ, logger=logger)
    if override is not None:
        if logger is not None:
            logger.info(
                "primary_monitor.py:resolved",
                probe="env",
                monitor=override,
            )
        return override
    payload = _run_command(
        [
            "gdbus",
            "call",
            "--session",
            "--dest",
            MUTTER_DISPLAY_CONFIG_BUS,
            "--object-path",
            MUTTER_DISPLAY_CONFIG_PATH,
            "--method",
            f"{MUTTER_DISPLAY_CONFIG_INTERFACE}.GetCurrentState",
        ],
        run=run,
        which=resolved_which,
        logger=logger,
    )
    if payload:
        monitor = _primary_from_display_config(payload)
        if monitor is not None:
            if logger is not None:
                logger.info(
                    "primary_monitor.py:resolved",
                    probe="display_config",
                    monitor=monitor,
                )
            return monitor
    payload = _run_command(
        xrandr_current_argv("--query"), run=run, which=resolved_which, logger=logger
    )
    if payload:
        monitor = _primary_from_xrandr(payload)
        if monitor is not None:
            if logger is not None:
                logger.info(
                    "primary_monitor.py:resolved",
                    probe="xrandr",
                    monitor=monitor,
                )
            return monitor
    if logger is not None:
        logger.warn("primary_monitor.py:unresolved")
    return None


def resolve_primary_monitor(
    *,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    which: Callable[[str], str | None] | None = None,
    environ: dict[str, str] | None = None,
    logger=None,
) -> int | None:
    """Return the cached main-monitor number, probing once when unknown.

    Cheap enough to call on every launch: after the first probe this is a
    dictionary read. Use :func:`refresh_primary_monitor` to also notice a
    monitor layout that changed since that probe.

    Args:
        run: Injectable ``subprocess.run`` replacement.
        which: Injectable executable lookup.
        environ: Injectable environment mapping (defaults to ``os.environ``).
        logger: Optional centralized project logger.

    Returns:
        The 1-based main monitor number, or ``None`` when it is unknown.
    """
    global _CACHED_MONITOR, _CACHED_SIGNATURE, _CACHE_VALID
    override = _env_override(environ, logger=logger)
    if override is not None:
        # Overrides are authoritative and never require a layout fingerprint.
        # Keep the automatic cache intact so removing an override can reuse it.
        return override
    with _CACHE_LOCK:
        if _CACHE_VALID:
            return _CACHED_MONITOR
    monitor = probe_primary_monitor(
        run=run, which=which, environ=environ, logger=logger
    )
    signature = monitor_layout_signature(run=run, which=which, logger=logger)
    with _CACHE_LOCK:
        _CACHED_MONITOR = monitor
        _CACHED_SIGNATURE = signature
        _CACHE_VALID = True
    return monitor


def refresh_primary_monitor(
    *,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    which: Callable[[str], str | None] | None = None,
    environ: dict[str, str] | None = None,
    logger=None,
) -> int | None:
    """Re-check the layout cheaply and re-probe only when it changed.

    Called when the notes menu opens so a monitor that was unplugged, added, or
    re-primaried since the last launch is picked up without making every menu
    open pay for the full probe. The common (unchanged) case costs one
    ``xrandr --current --query`` spawn.

    Args:
        run: Injectable ``subprocess.run`` replacement.
        which: Injectable executable lookup.
        environ: Injectable environment mapping (defaults to ``os.environ``).
        logger: Optional centralized project logger.

    Returns:
        The 1-based main monitor number in effect after the check, or ``None``.
    """
    global _CACHED_MONITOR, _CACHED_SIGNATURE, _CACHE_VALID
    if _env_override(environ, logger=logger) is not None:
        # An explicit override is authoritative and cannot go stale, so skip
        # the layout fingerprint entirely.
        return resolve_primary_monitor(
            run=run, which=which, environ=environ, logger=logger
        )
    signature = monitor_layout_signature(run=run, which=which, logger=logger)
    with _CACHE_LOCK:
        cached_valid = _CACHE_VALID
        cached_signature = _CACHED_SIGNATURE
        cached_monitor = _CACHED_MONITOR
    if cached_valid and (signature is None or signature == cached_signature):
        # Unchanged layout (or no way to fingerprint it): keep the probed value
        # instead of paying for a D-Bus round trip on every menu open.
        return cached_monitor
    monitor = probe_primary_monitor(
        run=run, which=which, environ=environ, logger=logger
    )
    with _CACHE_LOCK:
        _CACHED_MONITOR = monitor
        _CACHED_SIGNATURE = signature
        _CACHE_VALID = True
    if logger is not None and cached_valid and monitor != cached_monitor:
        logger.info(
            "primary_monitor.py:layout_changed",
            previous=cached_monitor,
            monitor=monitor,
        )
    return monitor


def default_placement_monitor(
    configured: int | None,
    *,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    which: Callable[[str], str | None] | None = None,
    environ: dict[str, str] | None = None,
    logger=None,
) -> int | None:
    """Return the monitor a window should be placed on.

    Args:
        configured: Monitor explicitly assigned to the project's workspace, or
            ``None`` when the user never picked one.
        run: Injectable ``subprocess.run`` replacement.
        which: Injectable executable lookup.
        environ: Injectable environment mapping (defaults to ``os.environ``).
        logger: Optional centralized project logger.

    Returns:
        The configured monitor when set, otherwise the main monitor, otherwise
        ``None`` (leave placement to the window manager).
    """
    resolved = normalize_monitor(configured)
    if resolved is not None:
        return resolved
    return resolve_primary_monitor(
        run=run, which=which, environ=environ, logger=logger
    )


def reset_primary_monitor_cache() -> None:
    """Forget the cached main monitor so the next call probes again."""
    global _CACHED_MONITOR, _CACHED_SIGNATURE, _CACHE_VALID
    with _CACHE_LOCK:
        _CACHED_MONITOR = None
        _CACHED_SIGNATURE = None
        _CACHE_VALID = False
