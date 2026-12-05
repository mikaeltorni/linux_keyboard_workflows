"""Per-provider window icons for agent terminals (kitty).

A terminal opened for a coding agent should carry that provider's mark in the
dock and the task switcher instead of the generic kitty icon. GNOME (and every
other freedesktop shell) picks a window's icon by matching the window's
``WM_CLASS`` against the ``StartupWMClass`` key of an installed desktop entry,
so this module:

    1. derives the agent launcher key from a launch command (``cca …`` → ``cca``),
    2. renders a brand icon SVG from the shared :data:`AGENT_BRANDS` catalog,
    3. writes a hidden (``NoDisplay=true``) desktop entry whose
       ``StartupWMClass`` matches the per-agent WM_CLASS, and
    4. hands the caller that WM_CLASS so it can be passed to ``kitty --class``.

Nothing about the installed kitty application is modified: the icon applies to
the windows this project launches (per instance) and disappears the moment a
window is closed. The generated files live under the user data directory and
are rewritten only when their content changes, so the helper is idempotent.

Every agent WM_CLASS keeps the ``kitty-`` prefix because focus and terminal
detection elsewhere (``src/hotkey/focus_probe.py``) recognizes a terminal by a
``kitty`` substring in WM_CLASS; renaming the class outright would make agent
windows invisible to the § hotkey layer.

Usage example:
    wm_class = ensure_agent_window_icon(agent_key_for_command("cca -m note"))
    argv = ["kitty", "--class", wm_class, ...] if wm_class else ["kitty", ...]
"""

from __future__ import annotations

import json
import os
import re
import shlex

from pathlib import Path

from .debug_logger import get_logger
from .overlay.notes_display import (
    AGENT_BRAND_NAMES,
    AGENT_BRANDS,
    DEFAULT_AGENT_BRAND_NAME,
)

_logger = get_logger("agent_window_icons", "agent_window_icons.log")

# WM_CLASS prefix for agent terminals. The ``kitty`` substring is required by
# the focus/terminal probes; the suffix makes the class unique per provider so
# each one can own a desktop entry (and therefore an icon).
WM_CLASS_PREFIX = "kitty-agent-"

# Dark rounded-square plate behind every mark, matching the overlay chrome so a
# dock icon reads like the notes agent badge it mirrors.
ICON_BACKGROUND_HEX = "#1b1d22"
ICON_SIZE = 64

# Launcher keys whose scalable artwork already exists in the overlay assets.
# Those marks are real logos and look better than the text-safe Pango glyph the
# overlay has to use, so the icon prefers them and falls back to the glyph.
ASSET_MARKS = {
    "ca": "openai-knot.svg",
    "na": "nvidia-eye.svg",
    "cca": "anthropic-burst.svg",
    "ga": "grok-x.svg",
    "cla": "cline-brackets.svg",
    "oa": "openrouter-compass.svg",
    "qa": "qwen-facet.svg",
}
_ASSETS_DIR = Path(__file__).resolve().parent / "overlay" / "assets"

# Executables an agent launcher wrapper ultimately runs, mapped to the launcher
# key that owns the brand. Agent Command Center records the real binary (and a
# provider "kind") rather than the ``cca``-style wrapper, so resuming a session
# has to be translated back to a brand before an icon can be chosen.
BINARY_AGENT_KEYS = {
    "codex": "ca",
    "nvidia": "na",
    "claude": "cca",
    "grok": "ga",
    "cline": "cla",
    "openrouter": "oa",
    "openr": "oa",
    "qwen": "qa",
    "qwen-local": "qa",
}

# Agent Command Center session ``kind`` values mapped to launcher keys. Kinds
# without a brand of their own (e.g. ``opencode``) are intentionally absent so
# their windows keep the plain kitty icon instead of borrowing a wrong logo.
SESSION_KIND_AGENT_KEYS = {
    "codex": "ca",
    "nvidia": "na",
    "claude": "cca",
    "grok": "ga",
    "cline": "cla",
    "openrouter": "oa",
    "qwen": "qa",
}

# Executable names of the Agent Command Center CLI, plus the subcommand shapes
# that re-open an existing session: ``acc sessions attach <id>`` and the
# shorthand ``acc n <id>``. Both carry the session id as the final argument.
ACC_EXECUTABLES = frozenset({"agent-command-center", "acc"})
ACC_ATTACH_COMMANDS = frozenset({"attach", "n", "open", "resume"})

# Session registry written by Agent Command Center; read-only here.
ACC_STATE_DIR_ENV = "CODEX_AGENT_TRACKER_STATE_DIR"
ACC_DEFAULT_STATE_DIR = Path.home() / ".local/state/codex-agent-tracker"
ACC_REGISTRY_RELATIVE = "sessions/registry.json"


def acc_registry_path(state_dir: Path | None = None) -> Path:
    """Return the Agent Command Center session registry file path.

    Args:
        state_dir: Optional state-directory override (tests, sandboxes).
            Defaults to ``$CODEX_AGENT_TRACKER_STATE_DIR`` or ACC's default.

    Returns:
        Path of ``sessions/registry.json`` inside the resolved state directory.
    """
    root = state_dir or Path(
        os.environ.get(ACC_STATE_DIR_ENV, "") or ACC_DEFAULT_STATE_DIR
    )
    return Path(root) / ACC_REGISTRY_RELATIVE


def agent_key_for_session_id(
    session_id: str | None,
    *,
    state_dir: Path | None = None,
) -> str | None:
    """Return the launcher key of a stored Agent Command Center session.

    Resuming a session runs ``agent-command-center sessions attach <id>``, a
    command that names no provider. The provider is recorded in ACC's session
    registry, so the icon is resolved from the session's ``kind`` (falling back
    to the basename of its recorded launch command).

    Args:
        session_id: ACC session id taken from the attach command.
        state_dir: Optional ACC state-directory override (tests, sandboxes).

    Returns:
        The launcher key (e.g. ``"cca"``), or ``None`` when the id is unknown,
        the registry is unreadable, or the provider has no brand of its own.
    """
    key_id = (session_id or "").strip()
    if not key_id:
        return None
    path = acc_registry_path(state_dir)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        _logger.warning("Cannot read the ACC session registry %s: %s", path, error)
        return None
    sessions = payload.get("sessions") if isinstance(payload, dict) else None
    record = (sessions or {}).get(key_id) if isinstance(sessions, dict) else None
    if not isinstance(record, dict):
        _logger.debug("No ACC session %r in %s", key_id, path)
        return None
    kind = str(record.get("kind") or "").strip().lower()
    key = SESSION_KIND_AGENT_KEYS.get(kind)
    if key is None:
        command = record.get("launch_command") or []
        head = os.path.basename(str(command[0])) if command else ""
        key = BINARY_AGENT_KEYS.get(head) or (head if head in AGENT_BRANDS else None)
    if key is None:
        _logger.debug("ACC session %r (kind %r) has no branded icon", key_id, kind)
        return None
    _logger.debug("ACC session %r resolved to agent key %r", key_id, key)
    return key


def _agent_key_for_tokens(tokens, *, state_dir: Path | None = None) -> str | None:
    """Return the launcher key for already-split command tokens.

    Shared by :func:`agent_key_for_command` and :func:`agent_key_for_argv` so
    both the shell-string and argv launch paths recognize the same commands.

    Args:
        tokens: Command words, e.g. ``["cca", "-m", "note"]``.
        state_dir: Optional ACC state-directory override (tests, sandboxes).

    Returns:
        The launcher key, or ``None`` for a non-agent command.
    """
    items = [str(token) for token in (tokens or [])]
    if not items:
        return None
    head = os.path.basename(items[0])
    if head in AGENT_BRANDS:
        return head
    if head in BINARY_AGENT_KEYS:
        return BINARY_AGENT_KEYS[head]
    if head in ACC_EXECUTABLES:
        words = [item for item in items[1:] if not item.startswith("-")]
        if len(words) >= 2 and words[-2] in ACC_ATTACH_COMMANDS:
            return agent_key_for_session_id(words[-1], state_dir=state_dir)
    return None


def agent_key_for_command(
    command: str | None,
    *,
    state_dir: Path | None = None,
) -> str | None:
    """Return the agent launcher key a shell command starts with.

    Args:
        command: Shell command line about to run in a new terminal, e.g.
            ``"cca -fable -m 'fix the bug'"``. ``None``/empty is accepted.
        state_dir: Optional ACC state-directory override (tests, sandboxes).

    Returns:
        The launcher key (a :data:`AGENT_BRANDS` key such as ``"cca"``) when
        the command runs a known agent launcher, its underlying binary, or an
        ACC session attach; otherwise ``None`` so callers keep the plain kitty
        class for ordinary shell commands.
    """
    text = (command or "").strip()
    if not text:
        return None
    try:
        tokens = shlex.split(text)
    except ValueError:
        tokens = text.split()
    key = _agent_key_for_tokens(tokens, state_dir=state_dir)
    if key is not None:
        _logger.debug("Command %r resolved to agent key %r", command, key)
    return key


def agent_key_for_argv(argv, *, state_dir: Path | None = None) -> str | None:
    """Return the agent launcher key for an argv sequence.

    Args:
        argv: Command argument list, e.g. ``["cca", "-m", "note text"]`` or
            ``["agent-command-center", "sessions", "attach", "<id>"]``.
        state_dir: Optional ACC state-directory override (tests, sandboxes).

    Returns:
        The launcher key, or ``None`` when ``argv`` is empty or not an agent.
    """
    return _agent_key_for_tokens(list(argv or []), state_dir=state_dir)


def wm_class_for_agent(key: str) -> str:
    """Return the per-agent WM_CLASS used for icon matching.

    Args:
        key: Launcher key such as ``"cca"``.

    Returns:
        WM_CLASS string (``kitty-agent-<key>``) safe for ``kitty --class``.
    """
    return f"{WM_CLASS_PREFIX}{key}"


def _asset_mark_body(key: str, brand_hex: str) -> str | None:
    """Return the inner SVG markup of a brand asset, colored for the icon.

    The assets paint with ``currentColor`` so they can be tinted; the icon
    files must stand alone, so the placeholder is substituted with the literal
    brand color here.

    Args:
        key: Launcher key whose artwork is looked up in :data:`ASSET_MARKS`.
        brand_hex: Brand color without ``#``.

    Returns:
        SVG fragment for the mark, or ``None`` when no artwork exists or it
        cannot be read.
    """
    filename = ASSET_MARKS.get(key)
    if not filename:
        return None
    path = _ASSETS_DIR / filename
    try:
        markup = path.read_text(encoding="utf-8")
    except OSError as error:
        _logger.warning("Brand artwork %s unreadable: %s", path, error)
        return None
    inner = re.sub(r"(?s)^.*?<svg[^>]*>", "", markup)
    inner = re.sub(r"(?s)</svg>\s*$", "", inner)
    inner = re.sub(r"(?s)<title[^>]*>.*?</title>", "", inner)
    inner = re.sub(r"(?s)<desc[^>]*>.*?</desc>", "", inner)
    # Scale the 64x64 artwork down so it sits inside the rounded plate.
    body = inner.replace("currentColor", f"#{brand_hex}").strip()
    return f'<g transform="translate(9.6 9.6) scale(0.7)">{body}</g>'


def build_agent_icon_svg(key: str) -> str:
    """Render the window icon for one agent launcher.

    Args:
        key: Launcher key present in :data:`AGENT_BRANDS`.

    Returns:
        Complete SVG document: the brand mark (scalable artwork when available,
        otherwise the catalog glyph) on a dark rounded plate.

    Raises:
        KeyError: When ``key`` is not a known launcher.
    """
    glyph, brand_hex = AGENT_BRANDS[key]
    mark = _asset_mark_body(key, brand_hex)
    if mark is None:
        mark = (
            f'<text x="32" y="32" fill="#{brand_hex}" font-size="38" '
            'font-family="DejaVu Sans, Symbola, Noto Sans Symbols 2, sans-serif" '
            'text-anchor="middle" dominant-baseline="central">'
            f"{glyph}</text>"
        )
    name = AGENT_BRAND_NAMES.get(key, DEFAULT_AGENT_BRAND_NAME)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {ICON_SIZE} {ICON_SIZE}" '
        f'width="{ICON_SIZE}" height="{ICON_SIZE}" role="img">\n'
        f"  <title>{name} agent terminal</title>\n"
        f'  <rect x="2" y="2" width="60" height="60" rx="14" fill="{ICON_BACKGROUND_HEX}"/>\n'
        f"  {mark}\n"
        "</svg>\n"
    )


def build_desktop_entry(key: str, icon_path: Path) -> str:
    """Render the hidden desktop entry that binds the icon to the WM_CLASS.

    Args:
        key: Launcher key present in :data:`AGENT_BRANDS`.
        icon_path: Absolute path of the generated icon file.

    Returns:
        Desktop-entry file contents. ``NoDisplay=true`` keeps the entry out of
        the application grid — it exists only so the shell can match windows.
    """
    name = AGENT_BRAND_NAMES.get(key, DEFAULT_AGENT_BRAND_NAME)
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={name} ({key})\n"
        f"Comment=Agent terminal launched by phrase automation ({key})\n"
        "Exec=kitty\n"
        "Terminal=false\n"
        "NoDisplay=true\n"
        f"Icon={icon_path}\n"
        f"StartupWMClass={wm_class_for_agent(key)}\n"
    )


def _data_home() -> Path:
    """Return the freedesktop user data directory (``XDG_DATA_HOME``)."""
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def icon_dir(data_home: Path | None = None) -> Path:
    """Return the directory holding the generated agent icons."""
    return (data_home or _data_home()) / "phrase-automation" / "agent-icons"


def applications_dir(data_home: Path | None = None) -> Path:
    """Return the directory holding the generated desktop entries."""
    return (data_home or _data_home()) / "applications"


def _write_if_changed(path: Path, content: str) -> bool:
    """Write ``content`` to ``path`` only when it differs from what is there.

    Args:
        path: Target file; parent directories are created as needed.
        content: Desired file contents.

    Returns:
        True when the file was written, False when it was already current.
    """
    try:
        if path.exists() and path.read_text(encoding="utf-8") == content:
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    except OSError as error:
        _logger.warning("Could not write %s: %s", path, error)
        raise
    return True


def ensure_agent_window_icon(
    key: str | None,
    *,
    data_home: Path | None = None,
) -> str | None:
    """Install the icon + desktop entry for one agent and return its WM_CLASS.

    Best-effort: any filesystem failure is logged and downgraded to ``None`` so
    a terminal still launches (with the default kitty icon) instead of failing.

    Args:
        key: Launcher key from :func:`agent_key_for_command`, or ``None`` for a
            non-agent command.
        data_home: Optional data-directory override (tests, sandboxes).

    Returns:
        The WM_CLASS to pass to ``kitty --class``, or ``None`` when the command
        is not an agent launch or the icon could not be installed.
    """
    if not key or key not in AGENT_BRANDS:
        return None
    icon_path = icon_dir(data_home) / f"{key}.svg"
    entry_path = applications_dir(data_home) / f"phrase-automation-agent-{key}.desktop"
    try:
        icon_written = _write_if_changed(icon_path, build_agent_icon_svg(key))
        entry_written = _write_if_changed(entry_path, build_desktop_entry(key, icon_path))
    except OSError:
        _logger.warning("Falling back to the default kitty icon for %r", key)
        return None
    if icon_written or entry_written:
        _logger.info("Installed window icon for agent %r at %s", key, icon_path)
    return wm_class_for_agent(key)
