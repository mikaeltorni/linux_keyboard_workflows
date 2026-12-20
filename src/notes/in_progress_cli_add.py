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
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any
from ..debug_logger import DebugLogger
from ..keyboard_passthrough import (
    disable_keyboard_passthrough,
    enable_keyboard_passthrough,
)
from .browse_filter import FILTER_NONE, BrowseFilterState
from .git_sync import NotesGitConfig, NotesGitSync
from .notes_store import NotesStore
from .session_working_copy import (
    flush_session_working_copy,
    resolve_session_working_copy_path,
    seed_session_working_copy,
)

import importlib as _importlib


def _facade():
    """Return the facade module notes.in_progress_cli (lazy import avoids a cycle).

    Parameters: none.
    Returns: the notes.in_progress_cli module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'in_progress_cli')

from .in_progress_cli_constants import PromptProjectIdentifier, RandomColor


def _env_project_dir() -> Path | None:
    """Return the root pinned by ``PHRASE_AUTOMATION_PROJECT_DIR``, if set."""
    configured = _facade().os.environ.get("PHRASE_AUTOMATION_PROJECT_DIR", "").strip()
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

    Prefer the active worktree / ``PHRASE_AUTOMATION_PROJECT_DIR`` so the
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

def _ensure_terminal_note_visible(
    store: NotesStore,
    *,
    project_id: str | None,
    harness: str | None = None,
    model: str | None = None,
    effort: str | None = None,
    logger: DebugLogger | None = None,
) -> bool:
    """Expand active browse filters so a freshly registered terminal note shows.

    Terminal ``ca``/``cca``/… launches write into ``in_progress_notes`` correctly,
    but the browse overlay applies persisted ``browse_filters`` on every reload.
    When the project (or harness/model/effort) whitelist is non-empty and omits
    the new note's value, the row is stored yet invisible — which looks like
    "terminal ca no longer adds notes." Empty dimensions mean "show all" and
    are left unchanged. Missing metadata uses :data:`FILTER_NONE` so untagged
    rows stay reachable when that sentinel is already part of a selection.

    Args:
        store: Notes store whose ``browse_filters`` section may be expanded.
        project_id: Project tag on the new note, or ``None`` when untagged.
        harness: Launcher front-end recorded on the note (``ca``, …).
        model: Agent model id recorded on the note.
        effort: Reasoning effort recorded on the note.
        logger: Shared bridge logger for diagnostics.

    Returns:
        ``True`` when at least one filter dimension was expanded.
    """
    active_logger = logger or _facade().DebugLogger(console_output=False)
    state = store.read_browse_filters()
    sets = state.as_sets()
    expanded: dict[str, str] = {}

    def _ensure(dimension: str, value: str | None) -> None:
        selected = sets[dimension]
        if not selected:
            return
        token = value if value else _facade().FILTER_NONE
        if token in selected:
            return
        selected.add(token)
        expanded[dimension] = token

    _ensure("projects", project_id)
    _ensure("harness", harness)
    _ensure("model", model)
    _ensure("effort", effort)
    if not expanded:
        return False
    store.write_browse_filters(_facade().BrowseFilterState.from_sets(sets))
    active_logger.file_log(
        "info",
        "in_progress_cli.py:ensure_terminal_note_visible",
        expanded=expanded,
        project=project_id,
        harness=harness,
        model=model,
        effort=effort,
    )
    return True

def add_in_progress_note(
    text: str,
    *,
    project_dir: Path | None = None,
    harness: str | None = None,
    project_path: str | None = None,
    model: str | None = None,
    effort: str | None = None,
    logger: DebugLogger | None = None,
    prompt_project_identifier: PromptProjectIdentifier | None = None,
    confirm_add_project: PromptProjectIdentifier | None = None,
    random_color: RandomColor | None = None,
) -> dict[str, Any]:
    """Add a terminal prompt to ``in_progress_notes`` with agent metadata.

    When ``project_path`` matches no configured project, a modal dialog asks
    for a project identifier (Enter to confirm). The new project gets a random
    color and the launch path is bound. Known paths never prompt. Cancel,
    blank, or a missing display leave the note untagged without blocking.

    After a successful write, active ``browse_filters`` whitelists are expanded
    so the new note is not hidden by a project/harness/model/effort selection
    that omits its tags (see :func:`_ensure_terminal_note_visible`).

    Parameters: text: Original user prompt before ACC-specific enrichment.
        project_dir: Phrase Automation root used for storage resolution.
        harness: Terminal front-end such as ``ca``, ``oa``, or ``cca``.
        project_path: Launch directory used to match a project tag.
        model: Selected model identifier.
        effort: Selected reasoning effort.
        logger: Shared file logger for bridge diagnostics.
        prompt_project_identifier: Optional ``(path, suggested) -> name|None``
            callback for unknown paths; defaults to a modal Zenity entry.
        confirm_add_project: Deprecated alias for ``prompt_project_identifier``.
        random_color: Optional RGB factory for newly accepted projects.

    Returns: A mapping containing the stable ``note_id``, the exact ``notes_file``,
        and ``similar_notes``: the ranked closest existing notes as
        ``score``/``collection``/``text`` mappings (most similar first, empty
        when nothing comparable was stored).
    """
    print(f"text=<private> {project_dir=} {harness=} {project_path=} {model=} {effort=} "
          f"{logger=} {prompt_project_identifier=} {confirm_add_project=} {random_color=}", file=_facade().sys.stderr)
    active_logger = logger or _facade().DebugLogger(console_output=False)
    root = _facade().resolve_project_dir(project_dir)
    notes_path, store = _facade()._resolve_notes_storage(root, logger=active_logger)
    normalized = store._normalize(text)
    note_id = str(_facade().uuid.uuid4()) if normalized else None
    prompt = (
        prompt_project_identifier
        or confirm_add_project
        or _facade()._default_prompt_project_identifier
    )
    project_id = _facade()._resolve_project_id_for_launch(
        store,
        project_path,
        prompt_project_identifier=prompt,
        random_color=random_color or _facade()._random_project_color,
        logger=active_logger,
    )
    stored = bool(
        note_id
        and store.add(
            normalized,
            project=project_id,
            agent_harness=harness,
            agent_model=model,
            agent_effort=effort,
            note_id=note_id,
            terminal_launch=True,
            # Always-on similarity check on creation: logs the closest existing
            # notes with their similarity values (and warns above the duplicate
            # threshold) without ever dropping the note (AGENTS.md "Notes Data
            # Is Sacred"). Left explicit so the intent survives a default change.
            detect_duplicates=True,
        )
    )
    if stored:
        _facade()._ensure_terminal_note_visible(
            store,
            project_id=project_id,
            harness=harness,
            model=model,
            effort=effort,
            logger=active_logger,
        )
    similar = [
        {
            "score": round(match.score, 3),
            "collection": match.collection,
            "text": match.note.text,
        }
        for match in (store.last_similar_notes if stored else [])
    ]
    active_logger.file_log(
        "info",
        "in_progress_cli.py:add_in_progress_note",
        note_id=note_id if stored else None,
        notes_file=str(notes_path),
        harness=harness,
        project=project_id,
        similar_count=len(similar),
        similar=similar,
    )
    result = {
        "note_id": note_id if stored else None,
        "notes_file": str(notes_path),
        "similar_notes": similar,
    }
    print(f"note_id={result['note_id']} notes_file={notes_path} similar_notes=<private>", file=_facade().sys.stderr)
    return result

