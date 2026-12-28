"""Codex account picker for live panes and per-note launch overrides.

The Nordic ISO key immediately right of ``å`` is evdev ``KEY_RIGHTBRACE``
(the ¨ / ``^`` dead key). After the § prefix it opens a notes-overlay list
of registered ChatGPT Codex logins with live remaining-percent windows from
the agentic-cli-status snapshot. Arrow keys move; Enter runs
``acc ca instance retarget N`` so the focused ``acc-*`` pane reloads on that
login. Inside the Notes list, bare ``¨`` opens the same dynamic rows for the
selected note: 1-9 sets a one-launch ``ACC_CODEX_INSTANCE`` override and 0
clears it without changing ACC's persisted default.

This module is mixed into ``NotesModeController``. Rendering lives in
``notes_mode_rendering`` (every ``_render_*`` must stay there) and the
input dispatcher in ``notes_mode_input`` routes the mode here.
"""

from __future__ import annotations

import sys
from .notes_mode_rendering_constants import rendering_diagnostics_enabled
import json
import re
import shutil
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from evdev import InputEvent, ecodes

from ..notes.codex_accounts import selectable_codex_instances
from ..notes.kitty_targets import environ_from_pid
from ..notes.reset_schedule import default_status_path
from .focus_probe import FocusedKittyWindow, xprop_active_kitty_window
from .notes_agent_launch import ACC_CODEX_INSTANCE_ENV
from .notes_keymap import CODEX_INSTANCE_OVERRIDE_DIGITS
from .notes_mode_constants import NOTES_OVERLAY_COLOR, RouteDecision

# Kitty / tmux titles often start with the wrapped session name
# (``acc-codex0:…``). Used to retarget the focused agent without a picker
# of every live pane.
_ACC_TMUX_NAME = re.compile(r"\b(acc-[A-Za-z0-9_-]+)")


def tmux_name_from_kitty_title(title: str | None) -> str:
    """Return an ``acc-*`` tmux name embedded in a Kitty window title.

    Args:
        title: Focused window title from xprop, or empty.

    Returns:
        The first ``acc-*`` token, or ``""`` when the title has none.
    """
    match = _ACC_TMUX_NAME.search(title or "")
    return match.group(1) if match else ""


def tmux_name_for_kitty_pid(
    kitty_pid: int,
    window_id: int = 0,
    *,
    prefix: str = "acc-codex-",
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    which: Callable[[str], str | None] | None = None,
    environ_provider: Callable[[int], Mapping[str, str]] = environ_from_pid,
) -> str:
    """Resolve a Kitty process/window to its attached ACC tmux session.

    The outer Kitty title is intentionally not an identifier: ACC publishes a
    human task title there. Tmux clients retain ``KITTY_PID`` and ``WINDOWID``
    in ``/proc/<client_pid>/environ``, so one bounded ``list-clients`` query can
    identify the exact focused session without scanning or mutating panes.

    Parameters: kitty_pid - Kitty process, window_id - optional X11 window, prefix - harness filter,
        run - subprocess runner, which - executable lookup, environ_provider - client metadata reader.
    Returns: unique matching session name or an empty string.
    """
    print(f"{kitty_pid=} {window_id=} {prefix=} {run=} {which=} {environ_provider=}")
    if kitty_pid <= 0:
        print("")
        return ""
    executable_lookup = which or shutil.which
    tmux = executable_lookup("tmux")
    if not tmux:
        print("")
        return ""
    try:
        result = run(
            [
                tmux,
                "list-clients",
                "-F",
                "#{client_pid}\t#{session_name}",
            ],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        print("")
        return ""
    if result.returncode != 0:
        print("")
        return ""

    pid_matches: list[str] = []
    window_matches: list[str] = []
    for line in (result.stdout or "").splitlines():
        client_pid_text, separator, session_name = line.strip().partition("\t")
        if not separator or not client_pid_text.isdigit():
            continue
        session_name = session_name.strip()
        if not session_name.startswith(prefix):
            continue
        client_env = environ_provider(int(client_pid_text))
        if client_env.get("KITTY_PID") != str(kitty_pid):
            continue
        pid_matches.append(session_name)
        if window_id and client_env.get("WINDOWID") == str(window_id):
            window_matches.append(session_name)

    if len(window_matches) == 1:
        print(window_matches[0])
        return window_matches[0]
    if len(pid_matches) == 1:
        print(pid_matches[0])
        return pid_matches[0]
    print("")
    return ""


def focused_codex_tmux_name(
    *,
    window_provider: Callable[[], FocusedKittyWindow | None] = xprop_active_kitty_window,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    which: Callable[[str], str | None] | None = None,
    environ_provider: Callable[[int], Mapping[str, str]] = environ_from_pid,
) -> str:
    """Return the ACC Codex tmux session attached to the focused Kitty window.

    Args:
        window_provider: Focused Kitty identity provider.
        run: Injectable subprocess runner used for tmux.
        which: Injectable executable lookup.
        environ_provider: Injectable process-environment reader.

    Returns:
        An exact PID/window-matched session. Legacy titles containing an
        ``acc-*`` token are retained as a compatibility fallback.
    """
    try:
        focused = window_provider()
    except Exception:
        return ""
    if focused is None:
        return ""
    resolved = tmux_name_for_kitty_pid(
        focused.pid,
        focused.window_id,
        run=run,
        which=which,
        environ_provider=environ_provider,
    )
    return resolved or tmux_name_from_kitty_title(focused.title)


def remaining_window_percents(windows: list[Any] | None) -> str:
    """Format remaining capacity as the status-bar ``54·36`` digits.
    Parameters: windows - usage windows.
    Returns: display text.
    """
    if rendering_diagnostics_enabled():
        print(f"windows=<private>", file=sys.stderr)
    parts: list[str] = []
    for window in windows or []:
        if not isinstance(window, dict):
            continue
        raw = window.get("used_percent")
        if raw is None:
            continue
        try:
            used = float(raw)
        except (TypeError, ValueError):
            continue
        left = max(0, min(100, int(round(100.0 - used))))
        parts.append(str(left))
    result = '·'.join(parts) if parts else '—'
    if rendering_diagnostics_enabled():
        print("result=<private>", file=sys.stderr)
    return result


def load_codex_instance_rows(status_path: Path | None = None) -> list[dict[str, Any]]:
    """Build eligible picker rows from ACC's registry and optional usage snapshot.
    Parameters: status_path - optional status snapshot.
    Returns: eligible account rows.
    """
    if rendering_diagnostics_enabled():
        print(f"status_path=<private>", file=sys.stderr)
    registered = selectable_codex_instances()
    if registered is None:
        result = []
        if rendering_diagnostics_enabled():
            print("result=<private>", file=sys.stderr)
        return result
    path = Path(status_path) if status_path else default_status_path()
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        cli = (document.get("clis") or {}).get("codex") or {}
        if not isinstance(cli, dict):
            cli = {}
    except (OSError, ValueError, TypeError, AttributeError):
        cli = {}
    try:
        selected = int(cli.get("selected") or 1)
    except (ValueError, TypeError):
        selected = 1
    raw_rows = cli.get("instances")
    raw_rows = raw_rows if isinstance(raw_rows, list) else []
    usage = {}
    for raw in raw_rows:
        if not isinstance(raw, dict):
            continue
        try:
            instance_id = int(raw.get("id") or 0)
        except (TypeError, ValueError):
            continue
        usage[instance_id] = raw
    if not usage and cli.get("windows"):
        usage[selected] = cli
    rows = []
    for instance_id in sorted(registered):
        raw = usage.get(instance_id, {})
        rows.append({
            "id": instance_id,
            "label": str(raw.get("label") or "").strip(),
            "plan": str(raw.get("plan") or "").strip(),
            "remaining": remaining_window_percents(raw.get("windows")),
            "selected": bool(raw.get("selected")) or instance_id == selected,
        })
    result = rows
    if rendering_diagnostics_enabled():
        print("result=<private>", file=sys.stderr)
    return result


def format_codex_instance_row(row: dict[str, Any], *, marked: bool) -> str:
    """Return one picker line: cursor, CXN, remaining percents, plan.
    Parameters: row - account metadata; marked - cursor selection.
    Returns: display text.
    """
    if rendering_diagnostics_enabled():
        print(f"row=<private> marked={marked}", file=sys.stderr)
    marker = "▶ " if marked else "  "
    instance_id = row.get("id") or "?"
    label = str(row.get("label") or "").strip()
    plan = str(row.get("plan") or "").strip()
    remaining = str(row.get("remaining") or "—")
    extra = " ".join(part for part in (label, plan) if part)
    suffix = f"  {extra}" if extra else ""
    result = f'{marker}CX{instance_id}  {remaining}{suffix}'
    if rendering_diagnostics_enabled():
        print("result=<private>", file=sys.stderr)
    return result


def apply_codex_instance_retarget(
    instance_id: int,
    tmux_name: str = "",
    *,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> tuple[int, str]:
    """Switch the focused wrapped pane onto Codex instance ``instance_id``.

    Args:
        instance_id: Registry id (``1`` is ``~/.codex``).
        tmux_name: Focused ``acc-*`` session. An empty value is forwarded and
            ACC rejects it because only numbered ``caN`` launches may change
            the persisted default.
        run: Injectable subprocess runner.

    Returns:
        ``(returncode, message)`` from ``acc ca instance retarget``.
    """
    command = ["acc", "ca", "instance", "retarget", str(instance_id)]
    if tmux_name:
        command.extend(["--tmux", tmux_name])
    try:
        result = run(
            command,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        return 1, str(exc)
    stdout = (result.stdout or "").strip()
    stderr = (result.stderr or "").strip()
    return int(result.returncode), stderr or stdout


class NotesCodexInstanceMixin:
    """Shared live-pane and selected-note Codex login picker."""

    def _effective_codex_instance(self, entry: Any) -> int | None:
        """Resolve note override before project default using cached projects.
        Parameters: self - controller; entry - selected note.
        Returns: effective account or None.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private> entry=<private>", file=sys.stderr)
        if entry is None:
            result = None
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        if entry.agent_codex_instance is not None:
            result = entry.agent_codex_instance
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        project = next((p for p in self._projects if p.id == entry.project), None)
        result = project.agent_codex_instance if project else None
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def _codex_instance_rows(self) -> list[dict[str, Any]]:
        """Return current status rows using the controller's injected path.
        Parameters: self - controller.
        Returns: eligible account rows.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private>", file=sys.stderr)
        path = None
        provider = getattr(self, "_reset_schedule", None)
        if provider is not None:
            path = getattr(provider, "_status_path", None)
        result = load_codex_instance_rows(path)
        if rendering_diagnostics_enabled():
            print("result=<private>", file=sys.stderr)
        return result

    def _open_codex_instance_picker(
        self,
        *,
        purpose: str,
        tmux_name: str = "",
        note_id: str = "",
        store: Any = None,
        override_id: int | None = None,
    ) -> RouteDecision:
        """Open the shared picker for a pane retarget or note override.
        Parameters: self - controller; purpose - picker operation; tmux_name - target session; note_id - note or project identifier; store - owning store; override_id - preferred account.
        Returns: the input routing decision.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private> purpose={purpose} tmux_name=<private> note_id=<private> store=<private> override_id={override_id}", file=sys.stderr)
        # Notes close suppresses UPDATEs to prevent late background redraws.
        # This direct entry bypasses enter_view(), so resume before painting
        # or SHOW only produces an empty blue box after the first Notes close.
        self._resume_browse_overlay()
        rows = self._codex_instance_rows()
        cursor = 0
        preferred_id = override_id
        for index, row in enumerate(rows):
            if preferred_id is not None and row.get("id") == preferred_id:
                cursor = index
                break
            if preferred_id is None and row.get("selected"):
                cursor = index
                break
        self._codex_instance_picker = {
            "purpose": purpose,
            "rows": rows,
            "cursor": cursor,
            "tmux_name": str(tmux_name or "").strip(),
            "note_id": note_id,
            "store": store,
            "override_id": override_id,
        }
        if purpose == "note_override" or (
            purpose == "project_default" and self._project_return != "compose"
        ):
            entry = self._entry_at_unified_index(self.cursor)
            if entry is not None and (
                (purpose == "note_override" and entry.id == note_id)
                or (purpose == "project_default" and entry.project == note_id)
            ):
                self._codex_instance_picker["entry"] = entry
        self.mode = "codex_instance"
        self.active = True
        self.log_entry(
            "notes_mode_codex_instance.py:open",
            purpose=purpose,
            rows=len(rows),
            tmux_name=str(tmux_name or ""),
            note_id=note_id,
            override_id=override_id,
        )
        self.overlay.set_color(NOTES_OVERLAY_COLOR)
        self.overlay.show("", centered=True)
        self.overlay.update(self._render_codex_instance_picker())
        result = (False, None, None)
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def open_codex_instance_menu(self, tmux_name: str = "") -> RouteDecision:
        """Open the Codex account picker over the notes overlay.
        Parameters: self - controller; tmux_name - target session.
        Returns: the input routing decision.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private> tmux_name=<private>", file=sys.stderr)
        result = self._open_codex_instance_picker(purpose='retarget', tmux_name=tmux_name)
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def open_codex_instance_override_menu(self) -> RouteDecision:
        """Open dynamic CX rows for the note under the browse cursor.
        Parameters: self - controller.
        Returns: the input routing decision.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private>", file=sys.stderr)
        entry = self._entry_at_unified_index(self.cursor)
        if entry is None:
            self.log_entry("notes_mode_codex_instance.py:open_note_missing")
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        result = self._open_codex_instance_picker(purpose='note_override', note_id=entry.id, store=self._active_store_for_cursor(), override_id=entry.agent_codex_instance)
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def open_project_codex_instance_menu(self) -> RouteDecision:
        """Reuse the CX picker for the highlighted project's launch default.
        Parameters: self - controller.
        Returns: the input routing decision.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private>", file=sys.stderr)
        if not self._projects:
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        project = self._projects[self._project_cursor]
        result = self._open_codex_instance_picker(
            purpose="project_default", note_id=project.id, store=self.store,
            override_id=project.agent_codex_instance,
        )
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def _quick_assign_codex_instance(self, instance_id: int | None) -> RouteDecision:
        """Apply a registered CX id through the same path as the account picker.
        Parameters: self - controller; instance_id - account or None to clear.
        Returns: the input routing decision.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private> instance_id={instance_id}", file=sys.stderr)
        if instance_id is not None and not any(
            row.get("id") == instance_id for row in self._codex_instance_rows()
        ):
            self.log_entry("notes_mode_codex_instance.py:unavailable", instance_id=instance_id)
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        entry = None
        if self.mode == "project":
            project = self._projects[self._project_cursor] if self._projects else None
            selected = self._entry_at_unified_index(self.cursor)
            if (selected and project and selected.project == project.id
                    and self._project_return != "compose"):
                entry = selected
        else:
            entry = self._entry_at_unified_index(self.cursor)
            project = next((p for p in self._projects if entry and p.id == entry.project), None)
        if project is None and entry is None:
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        pending = {
            "purpose": "project_default" if project else "note_override",
            "note_id": project.id if project else entry.id,
            "store": self.store if project else self._active_store_for_cursor(),
            "return_mode": self.mode,
            "selected_note_id": entry.id if entry else "",
            "entry": entry,
        }
        result = self._apply_note_codex_instance(pending, instance_id)
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def _close_codex_instance_picker(self, pending: dict[str, Any]) -> None:
        """Close the picker, restoring Notes for note-level operations.
        Parameters: self - controller; pending - picker state.
        Returns: None.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private> pending=<private>", file=sys.stderr)
        if pending.get("purpose") == "project_default":
            self._codex_instance_picker = None
            self._projects = self.store.read_projects()
            self.mode = pending.get("return_mode", "project")
            if self.mode == "view":
                self._reload_active_selection(pending["selected_note_id"])
                self.overlay.update(self._render_view())
            else:
                self.overlay.update(self._render_project_menu())
            result = None
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        if pending.get("purpose") != "note_override":
            self.reset()
            result = None
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        note_id = str(pending.get("note_id") or "")
        self._codex_instance_picker = None
        self.mode = "view"
        self.active = True
        if note_id:
            self._reload_active_selection(note_id)
        self.overlay.update(self._render_view())
        if rendering_diagnostics_enabled():
            print(None, file=sys.stderr)

    def _prepare_codex_model(self, pending: dict[str, Any]) -> bool:
        """Activate the first enabled GPT model only when the target needs it.
        Parameters: self - controller; pending - picker state.
        Returns: whether an enabled GPT model is available.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private> pending=<private>", file=sys.stderr)
        entry = pending.get("entry")
        if entry is None:
            result = True
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        option = self._model_option_for_selection(entry.agent_harness or "", entry.agent_model)
        if entry.agent_harness == "ca" and option and option.model_id.startswith("gpt-"):
            result = True
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        first = next((o for o in self._enabled_catalog_options("ca")
                      if o.model_id.startswith("gpt-")), None)
        if first is None:
            self.log_entry("notes_mode_codex_instance.py:no_enabled_gpt", note_id=entry.id)
            pending["error"] = "Enable a GPT model in Ctrl+Shift+M before assigning CX"
            if self.mode == "codex_instance":
                self.overlay.update(self._render_codex_instance_picker())
            result = False
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        self._persist_model_selection(
            self.cursor, entry, first.model_id, "ca", "forward",
            action="codex_instance_model", apply_to_marked=False,
        )
        result = True
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def _apply_note_codex_instance(
        self, pending: dict[str, Any], instance_id: int | None
    ) -> RouteDecision:
        """Persist an available CX assignment after selecting a compatible model.
        Parameters: self - controller; pending - picker state; instance_id - account or None to clear.
        Returns: the input routing decision.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private> pending=<private> instance_id={instance_id}", file=sys.stderr)
        registered = selectable_codex_instances() if instance_id is not None else None
        if instance_id is not None and (registered is None or instance_id not in registered):
            self.log_entry("notes_mode_codex_instance.py:unavailable", instance_id=instance_id)
            result = False, None, None
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        note_id = str(pending.get("note_id") or "")
        store = pending.get("store")
        if not note_id or store is None:
            self.log_entry(
                "notes_mode_codex_instance.py:apply_note_missing_target",
                instance_id=instance_id,
            )
            self._close_codex_instance_picker(pending)
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        try:
            if instance_id is not None and not self._prepare_codex_model(pending):
                result = (False, None, None)
                if rendering_diagnostics_enabled():
                    print(result, file=sys.stderr)
                return result
            if pending.get("purpose") == "project_default":
                updated = store.set_project_codex_instance(note_id, instance_id)
            else:
                updated = store.update_agent_codex_instance_by_id(note_id, instance_id)
        except (OSError, ValueError) as error:
            self.log_entry(
                "notes_mode_codex_instance.py:apply_note_failed",
                note_id=note_id,
                instance_id=instance_id,
                error=str(error),
            )
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        self.log_entry(
            "notes_mode_codex_instance.py:apply_note",
            note_id=note_id,
            instance_id=instance_id,
            updated=updated is not None,
        )
        self._close_codex_instance_picker(pending)
        result = (False, None, None)
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def _handle_codex_instance(self, event: InputEvent) -> RouteDecision:
        """Arrow-select a Codex login, or Enter to retarget the focused pane.
        Parameters: self - controller; event - key press.
        Returns: the input routing decision.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private> event=<private>", file=sys.stderr)
        pending = getattr(self, "_codex_instance_picker", None) or {}
        rows = list(pending.get("rows") or [])
        cursor = int(pending.get("cursor") or 0)
        tmux_name = str(pending.get("tmux_name") or "")
        note_override = pending.get("purpose") in ("note_override", "project_default")
        if event.code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
            self.log_entry(
                "notes_mode_codex_instance.py:cancel",
                purpose=pending.get("purpose", "retarget"),
            )
            self._close_codex_instance_picker(pending)
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        if note_override and event.code in CODEX_INSTANCE_OVERRIDE_DIGITS:
            instance_id = CODEX_INSTANCE_OVERRIDE_DIGITS[event.code]
            if instance_id is None:
                result = self._apply_note_codex_instance(pending, None)
                if rendering_diagnostics_enabled():
                    print(result, file=sys.stderr)
                return result
            if any(int(row.get("id") or 0) == instance_id for row in rows):
                result = self._apply_note_codex_instance(pending, instance_id)
                if rendering_diagnostics_enabled():
                    print(result, file=sys.stderr)
                return result
            self.log_entry(
                "notes_mode_codex_instance.py:digit_unavailable",
                instance_id=instance_id,
                available=[int(row.get("id") or 0) for row in rows],
            )
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        if event.code == ecodes.KEY_UP and rows:
            cursor = (cursor - 1) % len(rows)
            pending["cursor"] = cursor
            self._codex_instance_picker = pending
            self.overlay.update(self._render_codex_instance_picker())
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        if event.code == ecodes.KEY_DOWN and rows:
            cursor = (cursor + 1) % len(rows)
            pending["cursor"] = cursor
            self._codex_instance_picker = pending
            self.overlay.update(self._render_codex_instance_picker())
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        if event.code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER) and rows:
            row = rows[cursor]
            instance_id = int(row["id"])
            if note_override:
                result = self._apply_note_codex_instance(pending, instance_id)
                if rendering_diagnostics_enabled():
                    print(result, file=sys.stderr)
                return result
            runner = getattr(self, "_codex_retarget_run", None) or subprocess.run
            code, message = apply_codex_instance_retarget(
                instance_id,
                tmux_name,
                run=runner,
            )
            self.log_entry(
                "notes_mode_codex_instance.py:apply",
                instance_id=instance_id,
                tmux_name=tmux_name,
                returncode=code,
                message=message,
            )
            if code:
                # Keep ACC's preflight/reload failure visible for correction
                # or retry; closing here falsely suggests the switch worked.
                pending["error"] = message or f"ACC exited with status {code}"
                self.overlay.update(self._render_codex_instance_picker())
                result = (False, None, None)
                if rendering_diagnostics_enabled():
                    print(result, file=sys.stderr)
                return result
            self._close_codex_instance_picker(pending)
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        result = (False, None, None)
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result
