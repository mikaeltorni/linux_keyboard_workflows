"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/in_progress_cli.py (SRP split): add.

The facade in_progress_cli.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import os
import random
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from ..debug_logger import DebugLogger
from ..keyboard_passthrough import (
    disable_keyboard_passthrough,
    enable_keyboard_passthrough,
)
from .git_sync import NotesGitConfig, NotesGitSync
from .notes_store import NotesStore
from .session_working_copy import (
    flush_session_working_copy,
    resolve_session_working_copy_path,
    seed_session_working_copy,
)

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "in_progress_cli")

from .in_progress_cli_constants import PromptProjectIdentifier, RandomColor


def _env_project_dir() -> Path | None:
    """Return the root pinned by ``KBW_PROJECT_DIR``, if set."""
    configured = _facade().os.environ.get("KBW_PROJECT_DIR", "").strip()
    return _facade().Path(configured) if configured else None

def _git_common_root(path: Path) -> Path | None:
    """Return the canonical repository root shared by all linked worktrees."""
    try:
        result = _facade().subprocess.run(
            ["git", "-C", str(path), "rev-parse", "--git-common-dir"],
            stdout=_facade().subprocess.PIPE,
            stderr=_facade().subprocess.DEVNULL,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, _facade().subprocess.SubprocessError):
        return None
    common = result.stdout.strip() if result.returncode == 0 else ""
    return (path / common).resolve().parent if common else None

def _canonical_project_path(project_path: str) -> Path:
    """Resolve a launch directory to the main checkout when git metadata allows.

    Args:
        project_path: Launch cwd (main tree or linked worktree).

    Returns:
        Absolute path preferred for project binding and display naming.
    """
    wanted = _facade().Path(project_path).expanduser().resolve()
    common = _facade()._git_common_root(wanted)
    if common is not None and common.is_dir():
        return common
    return wanted

def _gtk_project_identifier_dialog(path: str, suggested_name: str) -> str | None:
    """Modal always-on-top GTK dialog that stays until Enter/OK or cancel.

    Designed so typing works: the window forces focus, stays above other
    windows, and selects the suggested basename so the next keystroke replaces
    it (instead of appending where focus was lost to another app).

    Args:
        path: Absolute directory that would be bound to the new project.
        suggested_name: Directory basename shown selected in the entry.

    Returns:
        The typed identifier when confirmed non-blank; ``None`` on cancel,
        blank confirm, or dialog failure.
    """
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk  # type: ignore

    outcome: dict[str, str | None] = {"value": None}
    finished = {"done": False}

    window = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
    window.set_title("New project")
    window.set_modal(True)
    window.set_keep_above(True)
    window.set_resizable(False)
    window.set_default_size(560, 220)
    window.set_position(Gtk.WindowPosition.CENTER)
    window.set_type_hint(Gdk.WindowTypeHint.DIALOG)
    window.set_urgency_hint(True)
    window.set_accept_focus(True)
    window.set_focus_on_map(True)
    window.set_skip_taskbar_hint(False)

    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    outer.set_margin_top(16)
    outer.set_margin_bottom(16)
    outer.set_margin_start(16)
    outer.set_margin_end(16)
    window.add(outer)

    heading = Gtk.Label()
    heading.set_markup("<b>Register new project</b>")
    heading.set_halign(Gtk.Align.START)
    outer.pack_start(heading, False, False, 0)

    path_label = Gtk.Label(label=f"Path: {path}")
    path_label.set_halign(Gtk.Align.START)
    path_label.set_line_wrap(True)
    path_label.set_max_width_chars(64)
    outer.pack_start(path_label, False, False, 0)

    hint = Gtk.Label(
        label=(
            "Type a project identifier (e.g. kwad) and press Enter. "
            "That becomes the notes tag and the § jump sequence "
            "(§kwad). Random color. Esc / Cancel skips."
        )
    )
    hint.set_halign(Gtk.Align.START)
    hint.set_line_wrap(True)
    outer.pack_start(hint, False, False, 0)

    entry = Gtk.Entry()
    entry.set_text(suggested_name)
    entry.set_activates_default(True)
    entry.set_visibility(True)
    entry.set_can_focus(True)
    outer.pack_start(entry, False, False, 0)

    buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    buttons.set_halign(Gtk.Align.END)
    outer.pack_start(buttons, False, False, 0)

    cancel_btn = Gtk.Button(label="Cancel")
    ok_btn = Gtk.Button(label="Add project")
    ok_btn.get_style_context().add_class("suggested-action")
    ok_btn.set_can_default(True)
    buttons.pack_start(cancel_btn, False, False, 0)
    buttons.pack_start(ok_btn, False, False, 0)
    window.set_default(ok_btn)

    def finish(value: str | None) -> None:
        if finished["done"]:
            return
        finished["done"] = True
        outcome["value"] = value
        window.destroy()
        Gtk.main_quit()

    def on_ok(*_args: object) -> None:
        finish((entry.get_text() or "").strip() or None)

    def on_cancel(*_args: object) -> None:
        finish(None)

    def on_key(widget: object, event: object) -> bool:
        keyval = getattr(event, "keyval", None)
        if keyval == Gdk.KEY_Escape:
            on_cancel()
            return True
        return False

    def focus_entry() -> bool:
        window.present()
        entry.grab_focus()
        # Select all so typing replaces the suggestion immediately.
        entry.select_region(0, -1)
        return False

    ok_btn.connect("clicked", on_ok)
    cancel_btn.connect("clicked", on_cancel)
    window.connect("delete-event", lambda *_: (on_cancel(), True)[1])
    window.connect("key-press-event", on_key)
    entry.connect("activate", on_ok)

    window.show_all()
    focus_entry()
    GLib.idle_add(focus_entry)
    GLib.timeout_add(150, focus_entry)
    GLib.timeout_add_seconds(
        _facade()._PROJECT_IDENTIFIER_DIALOG_TIMEOUT_S,
        lambda: (finish(None), False)[1],
    )
    Gtk.main()
    return outcome["value"]

def _jump_sequence_from_identifier(identifier: str) -> str:
    """Normalize a typed project identifier into a § jump sequence.

    Args:
        identifier: User-typed project name (for example ``kwad``).

    Returns:
        Lowercase alphanumeric sequence suitable for ``change_directory``,
        or an empty string when nothing usable remains.
    """
    return _facade()._JUMP_SEQUENCE_RE.sub("", (identifier or "").strip().lower())

def _hotkey_config_path() -> Path:
    """Return the live checkout ``default.json`` used for § jump bindings.

    Prefer the active worktree / ``KBW_PROJECT_DIR`` so the
    installed ``pa`` tool does not write into a uv-tools package tree.
    """
    return _facade().resolve_project_dir() / "default.json"

def _default_prompt_project_identifier(path: str, suggested_name: str) -> str | None:
    """Show a modal desktop dialog for the project identifier on new paths only.

    Enables keyboard pass-through for the interceptor so typing reaches the
    dialog (including after the § law key). Prefers an always-on-top GTK dialog;
    falls back to Zenity when GTK cannot start. Known paths never call this.

    Args:
        path: Absolute directory that would be bound to the new project.
        suggested_name: Directory basename pre-filled (and selected) in the field.

    Returns:
        The typed identifier when the user confirms a non-blank value;
        ``None`` when cancelled, blank, or the dialog cannot be shown.
    """
    _facade().enable_keyboard_passthrough()
    try:
        try:
            return _facade()._gtk_project_identifier_dialog(path, suggested_name)
        except Exception:
            return _facade()._zenity_project_identifier_dialog(path, suggested_name)
    finally:
        _facade().disable_keyboard_passthrough()

def default_project_display_name(folder_name: str) -> str:
    """Turn a repository folder name into a PascalCase notes project title.

    Splits on non-alphanumeric separators **and** CamelCase / digit boundaries so
    ``prompt_challenge_generator`` and ``FluxImageGenerationAgentSystem`` both
    become multi-word PascalCase titles.

    Args:
        folder_name: Basename of the checkout (e.g. ``prompt_challenge_generator``).

    Returns:
        Concatenated title-cased alphanumeric tokens, or the stripped original
        when no tokens remain.
    """
    raw = (folder_name or "").strip()
    # First split on punctuation/underscores/hyphens, then split CamelCase runs.
    rough = [part for part in _facade().re.split(r"[^A-Za-z0-9]+", raw) if part]
    tokens: list[str] = []
    camel = _facade().re.compile(
        r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+"
    )
    for part in rough:
        pieces = camel.findall(part)
        tokens.extend(pieces if pieces else [part])
    if not tokens:
        return raw
    return "".join(token[:1].upper() + token[1:].lower() for token in tokens)

def _build_store(
    notes_path: Path,
    *,
    project_dir: Path,
    persisted_path: Path | None,
    legacy_current_path: Path,
    config: NotesGitConfig,
    logger: DebugLogger,
) -> NotesStore:
    """Build the in-progress store and optional git synchronization collaborator."""
    sync = None
    if persisted_path is not None and config.mode == "git":

        def flush() -> None:
            """Flush the locked session document into the git-backed document."""
            _facade().flush_session_working_copy(notes_path, persisted_path, logger=logger)

        sync = _facade().NotesGitSync(config, logger=logger, pre_commit_flush=flush)
    return _facade().NotesStore(
        path=notes_path,
        collection=_facade().IN_PROGRESS_COLLECTION,
        legacy_current_path=legacy_current_path,
        legacy_used_path=project_dir / "used_notes.txt",
        logger=logger,
        sync=sync,
    )

def in_progress_options(
    text: str,
    *,
    project_dir: Path | None = None,
    harness: str | None = None,
    project_path: str | None = None,
    model: str | None = None,
    effort: str | None = None,
    logger: DebugLogger | None = None,
    prompt_project_identifier: PromptProjectIdentifier | None = None,
    random_color: RandomColor | None = None,
) -> list[str]:
    """Settle the project of a launched prompt and spell the native command's options.

    An unknown project folder opens a dialog that may register it. The native program
    stores the note, so the project is always named here once a folder was given.

    Parameters: text - the prompt; project_dir - application folder; harness, model, effort - the agent;
        project_path - its working folder; logger - diagnostics; prompt_project_identifier - replacement
        for the dialog; random_color - color source for a new project.
    Returns: the options for ``pa add-in-progress``.
    """
    print("text=<private>", f"{harness=} {project_path=} {model=} {effort=}", file=_facade().sys.stderr)
    values = {"text": text, "harness": harness, "model": model, "effort": effort}
    if project_path and text.strip():
        active_logger = logger or _facade().DebugLogger(console_output=False)
        root = _facade().resolve_project_dir(project_dir)
        _, store = _facade()._resolve_notes_storage(root, logger=active_logger)
        values["project-id"] = _facade()._resolve_project_id_for_launch(
            store,
            project_path,
            prompt_project_identifier=prompt_project_identifier or _facade()._default_prompt_project_identifier,
            random_color=random_color or _facade()._random_project_color,
            logger=active_logger,
        ) or ""
    result = [f"--{name}={value}" for name, value in values.items() if value is not None]
    print("result=<private>", file=_facade().sys.stderr)
    return result
