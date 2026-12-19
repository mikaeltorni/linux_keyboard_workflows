"""Bridge terminal agent launches into the shared in-progress notes store.

Console agent launches (``pa add-in-progress``) record the user prompt and match
the launch directory to a configured project tag. When the path is unknown, a
modal dialog asks for a project identifier (Enter to confirm); a random color
is assigned and the path is bound so the note is tagged without the notes UI.
Known paths never open the dialog.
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

IN_PROGRESS_COLLECTION = "in_progress_notes"
PHRASE_AUTOMATION_NOTES_FILE_ENV = "PHRASE_AUTOMATION_NOTES_FILE"

# How long the identifier dialog may stay open before failing closed.
_PROJECT_IDENTIFIER_DIALOG_TIMEOUT_S = 600
# Jump sequences after § must stay short and alphanumeric.
_JUMP_SEQUENCE_RE = re.compile(r"[^a-z0-9]+")

# Callback: (absolute path to bind, suggested basename) -> typed identifier or None.
PromptProjectIdentifier = Callable[[str, str], str | None]
# Back-compat alias used by older tests/callers that still pass confirm_add_project.
ConfirmAddProject = PromptProjectIdentifier
RandomColor = Callable[[], tuple[int, int, int]]


def _tmux_environment_dir(variable: str) -> Path | None:
    """Return a directory stored in the Phrase Automation tmux session env.

    Args:
        variable: Session environment variable name.

    Returns:
        The resolved directory when the variable is set to an existing path.
    """
    session = os.environ.get("PHRASE_AUTOMATION_TMUX_SESSION", "phrase_automation")
    try:
        result = subprocess.run(
            [
                "tmux",
                "show-environment",
                "-t",
                session,
                variable,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    prefix = f"{variable}="
    value = result.stdout.strip() if result.returncode == 0 else ""
    if not value.startswith(prefix):
        return None
    candidate = Path(value.removeprefix(prefix)).expanduser()
    return candidate.resolve() if candidate.is_dir() else None


def _tmux_active_project_dir() -> Path | None:
    """Return the worktree used as the launch directory for agent terminals."""
    return _tmux_environment_dir("PHRASE_AUTOMATION_ACTIVE_WORKTREE")


def _tmux_interceptor_project_dir() -> Path | None:
    """Return the service checkout that owns the desktop interceptor."""
    return _tmux_environment_dir("PHRASE_AUTOMATION_PROJECT_DIR")


def _package_checkout_root() -> Path:
    """Return the checkout this package was imported from.

    Split out from :func:`resolve_project_dir` so the last-resort fallback can
    be exercised (and canonicalized) independently of the explicit selectors.
    """
    return Path(__file__).resolve().parents[2]


def resolve_project_dir(project_dir: Path | None = None) -> Path:
    """Resolve the Phrase Automation root used by terminal bridge commands.

    The last resort — the checkout this package was imported from — is mapped
    back to the canonical repository root when it is a linked git worktree. The
    installed ``pa`` console script is an editable install pinned to whatever
    checkout it was created from, so a `pa` installed from a task worktree kept
    resolving that worktree even after it went stale. Terminal ``ca``/``cca``
    launches then wrote their in-progress note into the worktree's own
    ``.notes-session`` document and never showed up in the running app.
    Explicit selections (an in-process root, the tmux active worktree, or
    ``PHRASE_AUTOMATION_PROJECT_DIR``) are deliberate and stay untouched.

    Args:
        project_dir: Explicit root supplied by an in-process caller.

    Returns:
        The explicit root, active tmux worktree, or configured root when one is
        given; otherwise the canonical repository root of the package checkout.
    """
    explicit_root = (
        project_dir
        or _tmux_active_project_dir()
        or _env_project_dir()
    )
    if explicit_root is not None:
        return explicit_root.expanduser().resolve()

    checkout = _package_checkout_root()
    canonical = _git_common_root(checkout)
    if canonical is not None and canonical != checkout and canonical.is_dir():
        DebugLogger(console_output=False).file_log(
            "info",
            "in_progress_cli.py:resolve_project_dir_canonicalized",
            package_checkout=str(checkout),
            canonical_root=str(canonical),
        )
        return canonical
    return checkout


def _env_project_dir() -> Path | None:
    """Return the root pinned by ``PHRASE_AUTOMATION_PROJECT_DIR``, if set."""
    configured = os.environ.get("PHRASE_AUTOMATION_PROJECT_DIR", "").strip()
    return Path(configured) if configured else None


def _git_common_root(path: Path) -> Path | None:
    """Return the canonical repository root shared by all linked worktrees."""
    try:
        result = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "--git-common-dir"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    common = result.stdout.strip() if result.returncode == 0 else ""
    return (path / common).resolve().parent if common else None


def _project_id_for_path(store: NotesStore, project_path: str | None) -> str | None:
    """Match a launch directory or linked worktree to a configured project tag."""
    if not project_path:
        return None
    wanted = Path(project_path).expanduser().resolve()
    wanted_common = _git_common_root(wanted)
    for project in store.read_projects():
        if not project.path:
            continue
        candidate = Path(project.path).expanduser().resolve()
        if candidate == wanted:
            return project.id
        candidate_common = _git_common_root(candidate)
        if wanted_common is not None and candidate_common == wanted_common:
            return project.id
    return None


def _canonical_project_path(project_path: str) -> Path:
    """Resolve a launch directory to the main checkout when git metadata allows.

    Args:
        project_path: Launch cwd (main tree or linked worktree).

    Returns:
        Absolute path preferred for project binding and display naming.
    """
    wanted = Path(project_path).expanduser().resolve()
    common = _git_common_root(wanted)
    if common is not None and common.is_dir():
        return common
    return wanted


def _random_project_color() -> tuple[int, int, int]:
    """Return a random RGB triple suitable for a new project tag."""
    return (
        random.randint(0, 255),
        random.randint(0, 255),
        random.randint(0, 255),
    )


def _zenity_project_identifier_dialog(path: str, suggested_name: str) -> str | None:
    """Fallback Zenity entry dialog when GTK is unavailable.

    Args:
        path: Absolute directory that would be bound.
        suggested_name: Basename pre-filled in the entry.

    Returns:
        Typed identifier, or ``None`` when cancelled/unavailable.
    """
    body = (
        f"Unknown project path:\n{path}\n\n"
        "Type a project identifier and press Enter "
        "(random color). Cancel or clear to skip."
    )
    try:
        result = subprocess.run(
            [
                "zenity",
                "--entry",
                "--title=New project",
                f"--text={body}",
                f"--entry-text={suggested_name}",
                "--width=560",
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=_PROJECT_IDENTIFIER_DIALOG_TIMEOUT_S,
        )
    except (FileNotFoundError, OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return (result.stdout or "").strip() or None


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
        _PROJECT_IDENTIFIER_DIALOG_TIMEOUT_S,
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
    return _JUMP_SEQUENCE_RE.sub("", (identifier or "").strip().lower())


def _hotkey_config_path() -> Path:
    """Return the live checkout ``default.json`` used for § jump bindings.

    Prefer the active worktree / ``PHRASE_AUTOMATION_PROJECT_DIR`` so the
    installed ``pa`` tool does not write into a uv-tools package tree.
    """
    return resolve_project_dir() / "default.json"


def _register_project_jump_binding(
    sequence: str,
    path: str,
    *,
    logger: DebugLogger,
) -> bool:
    """Persist ``§sequence`` → ``path`` in the live hotkey config (no push).

    Writes ``default.json`` directly so the installed ``pa`` entrypoint does not
    need ``scripts.bind_directory`` on ``sys.path`` (that import was failing in
    production and left projects without a jump sequence).

    Args:
        sequence: Shorthand typed after the law/§ key (e.g. ``kwad``).
        path: Absolute project directory to open.
        logger: Shared bridge logger.

    Returns:
        ``True`` when the binding was saved.
    """
    import json

    from ..sequence_generator import SequenceGenerator

    normalized = _jump_sequence_from_identifier(sequence)
    if not normalized:
        logger.file_log(
            "warning",
            "in_progress_cli.py:jump_sequence_empty",
            sequence=sequence,
            path=path,
        )
        return False
    expanded = str(Path(path).expanduser().resolve())
    if not Path(expanded).is_dir():
        logger.file_log(
            "warning",
            "in_progress_cli.py:jump_bind_missing_path",
            sequence=normalized,
            path=expanded,
        )
        return False
    config_path = _hotkey_config_path()
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.file_log(
            "warning",
            "in_progress_cli.py:jump_bind_read_failed",
            config=str(config_path),
            error=str(exc),
        )
        return False
    bindings = data.get("bindings")
    if not isinstance(bindings, list):
        bindings = []
        data["bindings"] = bindings

    # Drop any prior entry for this sequence or this path so replace is reliable.
    kept: list[object] = []
    for entry in bindings:
        if not isinstance(entry, dict):
            kept.append(entry)
            continue
        seq = str(entry.get("sequence") or "").lower()
        entry_path = entry.get("path") or ""
        try:
            entry_resolved = (
                str(Path(str(entry_path)).expanduser().resolve()) if entry_path else ""
            )
        except OSError:
            entry_resolved = str(entry_path)
        if seq == normalized or entry_resolved == expanded:
            continue
        kept.append(entry)
    bindings = kept
    data["bindings"] = bindings

    reserved = {
        str(entry.get("sequence") or "").lower()
        for entry in bindings
        if isinstance(entry, dict) and entry.get("sequence")
    }
    generator = SequenceGenerator(logger=None)
    if generator.has_prefix_conflict(normalized, reserved):
        logger.file_log(
            "warning",
            "in_progress_cli.py:jump_bind_prefix_conflict",
            sequence=normalized,
            path=expanded,
        )
        return False

    bindings.append(
        {
            "sequence": normalized,
            "description": f"Open {Path(expanded).name} directory",
            "action": "change_directory",
            "path": expanded,
            "project_name": Path(expanded).name,
        }
    )
    try:
        config_path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        logger.file_log(
            "warning",
            "in_progress_cli.py:jump_bind_write_failed",
            config=str(config_path),
            error=str(exc),
        )
        return False

    # Commit config only (never push) when the live checkout is a git repo.
    try:
        repo = config_path.parent
        if (repo / ".git").exists() or (repo / ".git").is_file():
            subprocess.run(
                ["git", "add", "--", str(config_path)],
                cwd=repo,
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
            )
            subprocess.run(
                [
                    "git",
                    "commit",
                    "-m",
                    f"chore(bind-directory): bind {normalized} -> {expanded}",
                ],
                cwd=repo,
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=15,
            )
    except (OSError, subprocess.SubprocessError):
        pass

    logger.file_log(
        "info",
        "in_progress_cli.py:jump_bind",
        sequence=normalized,
        path=expanded,
        config=str(config_path),
        ok=True,
    )
    return True


def _soft_reload_app_bindings(logger: DebugLogger) -> None:
    """Do not respawn the interceptor; a tmux restart destroys uinput.

    Jump bindings are read at interceptor start. Respawning ``phrase_automation:app``
    to pick up a new bind hotplugs ``section-interceptor`` into Xorg and starts
    mutter's NVIDIA RandR probe loop. Log only; the next natural start loads
    the bind. Failures never raise.

    Args:
        logger: Shared bridge logger.
    """
    logger.file_log(
        "info",
        "in_progress_cli.py:soft_reload_app_skipped",
        reason="respawn_creates_uinput_nvidia_dfp_loop",
    )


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
    enable_keyboard_passthrough()
    try:
        try:
            return _gtk_project_identifier_dialog(path, suggested_name)
        except Exception:
            return _zenity_project_identifier_dialog(path, suggested_name)
    finally:
        disable_keyboard_passthrough()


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
    rough = [part for part in re.split(r"[^A-Za-z0-9]+", raw) if part]
    tokens: list[str] = []
    camel = re.compile(
        r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+"
    )
    for part in rough:
        pieces = camel.findall(part)
        tokens.extend(pieces if pieces else [part])
    if not tokens:
        return raw
    return "".join(token[:1].upper() + token[1:].lower() for token in tokens)


def _suggest_jump_sequence(folder_name: str, *, logger: DebugLogger) -> str:
    """Pick a short § jump sequence from a folder name using SequenceGenerator.

    Falls back to the alphanumeric slug of ``folder_name`` when generation
    cannot reserve a short candidate against the live config (e.g. empty name).

    Args:
        folder_name: Checkout basename used for tokenization.
        logger: Shared bridge logger.

    Returns:
        Lowercase alphanumeric sequence (may still conflict; binding validates).
    """
    import json

    from ..sequence_generator import SequenceGenerator

    reserved: set[str] = set()
    config_path = _hotkey_config_path()
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
        for entry in data.get("bindings") or []:
            if isinstance(entry, dict) and entry.get("sequence"):
                reserved.add(str(entry["sequence"]).lower())
    except (OSError, json.JSONDecodeError, TypeError):
        reserved = set()
    generator = SequenceGenerator(logger=None)
    generated = generator.generate_sequence(folder_name, reserved)
    if generated:
        return generated
    fallback = _jump_sequence_from_identifier(folder_name)
    logger.file_log(
        "info",
        "in_progress_cli.py:jump_sequence_fallback",
        folder_name=folder_name,
        sequence=fallback or None,
    )
    return fallback


def register_project_for_path(
    project_path: str,
    *,
    name: str | None = None,
    label: str = "",
    project_dir: Path | None = None,
    random_color: RandomColor | None = None,
    bind_jump: bool = True,
    reload_bindings: bool = True,
    logger: DebugLogger | None = None,
) -> dict[str, Any]:
    """Register a notes project for a repository path without a UI dialog.

    Idempotent: when ``project_path`` (or a linked worktree of the same git
    common root) already matches a project tag, that existing project is
    returned with ``status="exists"`` and nothing is mutated.

    Args:
        project_path: Absolute or ``~``-relative directory to bind.
        name: Optional display name; defaults to PascalCase of the folder basename.
        label: Optional short external label left of the project color square.
        project_dir: Phrase Automation root for notes storage resolution.
        random_color: RGB factory; defaults to :func:`_random_project_color`.
        bind_jump: When True, also write a ``§`` jump binding into ``default.json``.
        reload_bindings: When True and a jump bind succeeds, soft-reload the app
            window so the new sequence is live (set False for bulk registration).
        logger: Shared bridge logger.

    Returns:
        Machine-readable mapping with at least ``status`` (``created``,
        ``exists``, or ``error``), plus project fields when successful.
    """
    active_logger = logger or DebugLogger(console_output=False)
    color_factory = random_color or _random_project_color
    root = resolve_project_dir(project_dir)
    notes_path, store = _resolve_notes_storage(root, logger=active_logger)

    try:
        wanted = Path(project_path).expanduser().resolve()
    except (OSError, RuntimeError) as exc:
        return {
            "status": "error",
            "detail": f"invalid path: {exc}",
            "notes_file": str(notes_path),
        }
    if not wanted.is_dir():
        active_logger.file_log(
            "warning",
            "in_progress_cli.py:register_project_missing_dir",
            project_path=str(wanted),
        )
        return {
            "status": "error",
            "detail": f"not a directory: {wanted}",
            "notes_file": str(notes_path),
        }

    existing_id = _project_id_for_path(store, str(wanted))
    if existing_id is not None:
        existing = next(
            (project for project in store.read_projects() if project.id == existing_id),
            None,
        )
        active_logger.file_log(
            "info",
            "in_progress_cli.py:register_project_exists",
            project_id=existing_id,
            project_path=str(wanted),
        )
        return {
            "status": "exists",
            "project_id": existing_id,
            "name": existing.name if existing is not None else None,
            "path": existing.path if existing is not None else str(wanted),
            "color": list(existing.color) if existing is not None else None,
            "label": existing.label if existing is not None else "",
            "jump_sequence": None,
            "jump_bound": False,
            "notes_file": str(notes_path),
        }

    bind_path = _canonical_project_path(str(wanted))
    display_name = (name or "").strip() or default_project_display_name(bind_path.name)
    if not display_name:
        return {
            "status": "error",
            "detail": "blank project name",
            "notes_file": str(notes_path),
        }

    color = color_factory()
    created = store.add_project(display_name, color, label=label)
    if created is None:
        active_logger.file_log(
            "warning",
            "in_progress_cli.py:register_project_create_failed",
            project_path=str(bind_path),
            name=display_name,
        )
        return {
            "status": "error",
            "detail": "project create failed (blank name or project list full)",
            "notes_file": str(notes_path),
        }
    updated = store.set_project_path(created.id, str(bind_path))
    project_id = updated.id if updated is not None else created.id
    jump = _suggest_jump_sequence(bind_path.name, logger=active_logger) if bind_jump else ""
    bound = False
    if bind_jump and jump:
        bound = _register_project_jump_binding(jump, str(bind_path), logger=active_logger)
        if bound and reload_bindings:
            _soft_reload_app_bindings(active_logger)
    active_logger.file_log(
        "info",
        "in_progress_cli.py:register_project_created",
        project_id=project_id,
        name=created.name,
        path=str(bind_path),
        color=list(color),
        label=label or None,
        jump_sequence=jump or None,
        jump_bound=bound,
    )
    return {
        "status": "created",
        "project_id": project_id,
        "name": created.name,
        "path": str(bind_path),
        "color": list(color),
        "label": label or "",
        "jump_sequence": jump or None,
        "jump_bound": bound,
        "notes_file": str(notes_path),
    }


def _offer_new_project_for_path(
    store: NotesStore,
    project_path: str,
    *,
    prompt_project_identifier: PromptProjectIdentifier,
    random_color: RandomColor,
    logger: DebugLogger,
) -> str | None:
    """Offer to register an unknown launch path as a project tag.

    Args:
        store: Live notes store receiving the optional new project.
        project_path: Launch directory that did not match any project.
        prompt_project_identifier: Modal callback returning the typed
            identifier, or ``None`` to skip (dialog by default).
        random_color: RGB factory for the new project.
        logger: Shared bridge logger.

    Returns:
        New project id when the user confirms and creation succeeds; otherwise
        ``None`` (cancel, blank, full list, or create failure).
    """
    bind_path = _canonical_project_path(project_path)
    suggested = bind_path.name
    if not suggested:
        logger.file_log(
            "warning",
            "in_progress_cli.py:offer_new_project_blank_name",
            project_path=project_path,
        )
        return None
    logger.file_log(
        "info",
        "in_progress_cli.py:offer_new_project",
        project_path=str(bind_path),
        suggested_name=suggested,
    )
    try:
        identifier = prompt_project_identifier(str(bind_path), suggested)
    except Exception as exc:  # pragma: no cover - defensive boundary
        logger.file_log(
            "warning",
            "in_progress_cli.py:offer_new_project_confirm_failed",
            project_path=str(bind_path),
            error=str(exc),
        )
        return None
    if isinstance(identifier, bool):
        # Legacy yes/no callbacks: True keeps the basename, False cancels.
        name = suggested if identifier else None
    else:
        name = (identifier or "").strip() or None
    if not name:
        logger.file_log(
            "info",
            "in_progress_cli.py:offer_new_project_declined",
            project_path=str(bind_path),
            suggested_name=suggested,
        )
        return None
    color = random_color()
    created = store.add_project(name, color)
    if created is None:
        logger.file_log(
            "warning",
            "in_progress_cli.py:offer_new_project_create_failed",
            project_path=str(bind_path),
            name=name,
        )
        return None
    updated = store.set_project_path(created.id, str(bind_path))
    project_id = updated.id if updated is not None else created.id
    # Prefer the typed identifier as the § sequence (users often type a short
    # mnemonic such as ``kwad``); fall back to a path-derived sequence.
    jump = _jump_sequence_from_identifier(created.name) or _suggest_jump_sequence(
        bind_path.name, logger=logger
    )
    bound = _register_project_jump_binding(jump, str(bind_path), logger=logger)
    if bound:
        _soft_reload_app_bindings(logger)
    logger.file_log(
        "info",
        "in_progress_cli.py:offer_new_project_created",
        project_id=project_id,
        name=created.name,
        path=str(bind_path),
        color=list(color),
        jump_sequence=jump or None,
        jump_bound=bound,
    )
    return project_id


def _resolve_project_id_for_launch(
    store: NotesStore,
    project_path: str | None,
    *,
    prompt_project_identifier: PromptProjectIdentifier,
    random_color: RandomColor,
    logger: DebugLogger,
) -> str | None:
    """Match or optionally create a project tag for a console launch path.

    Args:
        store: Notes store with the shared projects catalog.
        project_path: Launch cwd from the terminal bridge, or ``None``.
        prompt_project_identifier: Modal identifier callback used only when
            the path matches no existing project.
        random_color: RGB factory used when the user confirms a new project.
        logger: Shared bridge logger.

    Returns:
        Matching or newly created project id, or ``None`` when untagged.
    """
    if not project_path:
        return None
    matched = _project_id_for_path(store, project_path)
    if matched is not None:
        return matched
    # Only offer when the path exists as a directory; garbage paths stay silent.
    try:
        resolved = Path(project_path).expanduser().resolve()
    except (OSError, RuntimeError):
        return None
    if not resolved.is_dir():
        logger.file_log(
            "info",
            "in_progress_cli.py:unknown_project_path_missing",
            project_path=project_path,
        )
        return None
    return _offer_new_project_for_path(
        store,
        str(resolved),
        prompt_project_identifier=prompt_project_identifier,
        random_color=random_color,
        logger=logger,
    )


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
            flush_session_working_copy(notes_path, persisted_path, logger=logger)

        sync = NotesGitSync(config, logger=logger, pre_commit_flush=flush)
    return NotesStore(
        path=notes_path,
        collection=IN_PROGRESS_COLLECTION,
        legacy_current_path=legacy_current_path,
        legacy_used_path=project_dir / "used_notes.txt",
        logger=logger,
        sync=sync,
    )


def _resolve_notes_storage(
    project_dir: Path,
    *,
    logger: DebugLogger,
) -> tuple[Path, NotesStore]:
    """Resolve explicit or managed notes storage with its configured Git sync.

    Parameters: project_dir - physical Phrase Automation service checkout; logger - shared diagnostics.
    Returns: exact document path and its in-progress store, with sync for a managed session path.
    """
    print(f"project_dir={project_dir}, logger={logger}", file=sys.stderr)
    override = os.environ.get(PHRASE_AUTOMATION_NOTES_FILE_ENV)
    if override:
        override_path = Path(override).expanduser()
        if (
            override_path.parent.name == ".notes-session"
            and override_path.parent.parent.resolve() != project_dir.resolve()
        ):
            override = None
    config = NotesGitConfig.load()
    session_path = resolve_session_working_copy_path(project_dir)
    if override:
        legacy_current_path = Path(override).expanduser()
        notes_path = legacy_current_path
        if notes_path.suffix == ".txt":
            notes_path = notes_path.with_suffix(".json")
        managed_session = notes_path.resolve() == session_path.resolve()
        result = notes_path, _build_store(
            notes_path,
            project_dir=project_dir,
            persisted_path=config.notes_path(project_dir / "notes.json") if managed_session else None,
            legacy_current_path=legacy_current_path,
            config=config,
            logger=logger,
        )
        print(result, file=sys.stderr)
        return result

    persisted_path = config.notes_path(project_dir / "notes.json")
    # Synchronize the assigned repository before seeding the session copy, so
    # this machine command sees the same remote state as the interactive app.
    if config.mode == "git":
        NotesGitSync(config, logger=logger).pull()
    if not session_path.exists():
        seed_session_working_copy(persisted_path, session_path, logger=logger)
    result = session_path, _build_store(
        session_path,
        project_dir=project_dir,
        persisted_path=persisted_path,
        legacy_current_path=project_dir / "notes.txt",
        config=config,
        logger=logger,
    )
    print(result, file=sys.stderr)
    return result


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
    active_logger = logger or DebugLogger(console_output=False)
    state = store.read_browse_filters()
    sets = state.as_sets()
    expanded: dict[str, str] = {}

    def _ensure(dimension: str, value: str | None) -> None:
        selected = sets[dimension]
        if not selected:
            return
        token = value if value else FILTER_NONE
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
    store.write_browse_filters(BrowseFilterState.from_sets(sets))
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
          f"{logger=} {prompt_project_identifier=} {confirm_add_project=} {random_color=}", file=sys.stderr)
    active_logger = logger or DebugLogger(console_output=False)
    root = resolve_project_dir(project_dir)
    notes_path, store = _resolve_notes_storage(root, logger=active_logger)
    normalized = store._normalize(text)
    note_id = str(uuid.uuid4()) if normalized else None
    prompt = (
        prompt_project_identifier
        or confirm_add_project
        or _default_prompt_project_identifier
    )
    project_id = _resolve_project_id_for_launch(
        store,
        project_path,
        prompt_project_identifier=prompt,
        random_color=random_color or _random_project_color,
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
        _ensure_terminal_note_visible(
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
    print(f"note_id={result['note_id']} notes_file={notes_path} similar_notes=<private>", file=sys.stderr)
    return result


def mark_in_progress_done(
    note_id: str,
    *,
    notes_file: Path,
    done_max_entries: int | None = 200,
    logger: DebugLogger | None = None,
) -> bool:
    """Move one linked in-progress note to ``done_notes`` by stable id.

    Args:
        note_id: Stable id returned by :func:`add_in_progress_note`.
        notes_file: Exact JSON document returned with the note id.
        done_max_entries: Optional retention cap for ``done_notes``.
        logger: Shared file logger for bridge diagnostics.

    Returns:
        ``True`` when the note moved; ``False`` when it was absent or invalid.
    """
    path = Path(notes_file).expanduser()
    if path.suffix == ".txt":
        path = path.with_suffix(".json")
    active_logger = logger or DebugLogger(console_output=False)
    source = _linked_in_progress_store(path, active_logger)
    try:
        moved = source.move_by_id(
            note_id,
            "done_notes",
            target_cap=done_max_entries if done_max_entries and done_max_entries > 0 else None,
        )
    except (OSError, ValueError) as exc:
        active_logger.file_log(
            "error",
            "in_progress_cli.py:mark_in_progress_done",
            note_id=note_id,
            notes_file=str(path),
            moved=False,
            error=str(exc),
        )
        return False
    active_logger.file_log(
        "info" if moved is not None else "warning",
        "in_progress_cli.py:mark_in_progress_done",
        note_id=note_id,
        notes_file=str(path),
        moved=moved is not None,
    )
    return moved is not None


def mark_in_progress_transferred(
    note_id: str,
    *,
    notes_file: Path,
    harness: str | None = None,
    model: str | None = None,
    effort: str | None = None,
    codex_instance: int | None = None,
    worktree: str | None = None,
    logger: DebugLogger | None = None,
) -> bool:
    """Apply transfer provenance and optional receiver ownership to one note.

    Args:
        note_id: Stable id carried by the ACC source session.
        notes_file: Exact shared JSON document carried by that session.
        harness: Receiving launcher id. When omitted, retain the legacy
            provenance-only behavior.
        model: Receiving model id, or empty to clear its override.
        effort: Receiving reasoning effort, or empty to clear its override.
        codex_instance: Positive receiving CX instance, or ``None``.
        worktree: Receiving worktree path, or empty to clear its assignment.
        logger: Shared file logger for bridge diagnostics.

    Returns:
        ``True`` when the note was found and marked, otherwise ``False``.
    """
    path = Path(notes_file).expanduser()
    if path.suffix == ".txt":
        path = path.with_suffix(".json")
    active_logger = logger or DebugLogger(console_output=False)
    source = _linked_in_progress_store(path, active_logger)
    try:
        if str(harness or "").strip():
            updated = source.retarget_transferred_agent_by_id(
                note_id,
                harness=str(harness),
                model=model,
                effort=effort,
                codex_instance=codex_instance,
                worktree=worktree,
            )
        else:
            updated = source.set_agent_transferred_by_id(note_id, True)
    except (OSError, ValueError) as exc:
        active_logger.file_log(
            "error",
            "in_progress_cli.py:mark_in_progress_transferred",
            note_id=note_id,
            notes_file=str(path),
            marked=False,
            error=str(exc),
        )
        return False
    active_logger.file_log(
        "info" if updated is not None else "warning",
        "in_progress_cli.py:mark_in_progress_transferred",
        note_id=note_id,
        notes_file=str(path),
        marked=updated is not None,
        receiver_harness=str(harness or "").strip() or None,
        receiver_worktree=str(worktree or "").strip() or None,
    )
    return updated is not None


def _linked_in_progress_store(path: Path, logger: DebugLogger) -> NotesStore:
    """Build the Git-sync-aware store for an exact linked notes document."""
    project_dir = path.parent.parent if path.parent.name == ".notes-session" else path.parent
    config = NotesGitConfig.load()
    persisted_path = config.notes_path(project_dir / "notes.json")
    return _build_store(
        path,
        project_dir=project_dir,
        persisted_path=(
            persisted_path
            if config.mode == "git"
            and path.resolve() == resolve_session_working_copy_path(project_dir).resolve()
            else None
        ),
        legacy_current_path=project_dir / "notes.txt",
        config=config,
        logger=logger,
    )
