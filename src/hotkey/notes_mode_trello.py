"""Trello board-binding submenu for the notes overlay (``T`` in the projects menu).

The wizard walks three steps — workspace number, Trello organization, then
board — and persists a :class:`~src.notes.trello_config.TrelloBinding` keyed by
GNOME workspace. Network calls run on worker threads so the evdev loop never
blocks; :meth:`NotesTrelloMixin._drain_trello` applies a finished fetch on the
hotkey thread, guarded by a generation counter so a stale reply is dropped.

Binding a board also assigns the highlighted project to that workspace, which
is what makes the always-on Ctrl+W workspace filter and the mirrored cards line
up on the same desktop.
"""

from __future__ import annotations

import threading
from typing import Any

from ..notes import trello_sync
from ..notes.trello_config import (
    TrelloBinding,
    clear_binding,
    read_bindings,
    write_binding,
)
from ..trello_client import STATUS_OK, TrelloClient, credentials as trello_credentials
from .notes_mode_constants import RouteDecision, _join_hint_segments

# The wizard steps, in order.
STEP_WORKSPACE = "workspace"
STEP_ORG = "org"
STEP_BOARD = "board"

_MAX_WORKSPACE = 10


class NotesTrelloMixin:
    """Trello board binding wizard mixed into the notes controller."""

    # ------------------------------------------------------------------ entry

    def _enter_trello_menu(self, project_id: str | None) -> RouteDecision:
        """Open the Trello binding wizard for the highlighted project.

        Args:
            project_id: Project to attach to the chosen workspace, or ``None``
                to bind a workspace without touching any project tag.

        Returns:
            A route decision swallowing the key.
        """
        self._trello_project_id = project_id
        self._trello_step = STEP_WORKSPACE
        self._trello_workspace = None
        self._trello_orgs = []
        self._trello_org_cursor = 0
        self._trello_boards = []
        self._trello_all_boards = []
        self._trello_org_id = None
        self._trello_org_name = ""
        self._trello_board_cursor = 0
        self._trello_busy = False
        self._trello_generation += 1
        self._trello_message = (
            "" if trello_credentials().present else _NO_CREDENTIALS
        )
        self.mode = "trello"
        self.log_entry("notes_mode.py__enter_trello_menu", project_id=project_id)
        self.overlay.update(self._render_trello_menu())
        return False, None, None

    def _leave_trello_menu(self) -> RouteDecision:
        """Close the wizard and return to the projects menu."""
        self._trello_step = ""
        self._trello_busy = False
        self._trello_generation += 1
        self._trello_message = ""
        self._projects = self.store.read_projects()
        self.mode = "project"
        self.overlay.update(self._render_project_menu())
        return False, None, None

    # ------------------------------------------------------------- background

    def _start_trello_fetch(self, step: str) -> None:
        """Fetch organizations or boards on a worker thread.

        Args:
            step: ``"org"`` to list the token's Workspaces, ``"board"`` to list
                every open board (the picker filters them by organization,
                because Trello's board endpoint is member-scoped).
        """
        self._trello_generation += 1
        generation = self._trello_generation
        self._trello_busy = True
        self._trello_message = "loading…"

        def _worker() -> None:
            client = TrelloClient()
            result = (
                client.organizations() if step == STEP_ORG else client.boards()
            )
            with self._trello_lock:
                self._trello_result = (generation, step, result)

        threading.Thread(target=_worker, name="trello-menu", daemon=True).start()

    def _drain_trello(self) -> None:
        """Apply a finished Trello fetch on the hotkey thread."""
        with self._trello_lock:
            pending = self._trello_result
            self._trello_result = None
        if pending is None:
            return
        generation, step, result = pending
        if generation != self._trello_generation:
            # The user moved on (or closed the wizard); drop the stale reply.
            return
        self._trello_busy = False
        if result.status != STATUS_OK:
            self._trello_message = _failure_text(result)
            self.logger.warn(
                "notes_mode.py:trello_fetch_failed",
                step=step,
                status=result.status,
                detail=result.detail or "",
            )
        else:
            rows = _rows(result.data)
            self._trello_message = ""
            if step == STEP_ORG:
                # "me" is always offered so a token with no organization (a
                # personal Trello account) can still reach its own boards.
                self._trello_orgs = [
                    {"id": "me", "name": "All boards (personal + shared)"}
                ] + rows
                self._trello_org_cursor = 0
                self._trello_step = STEP_ORG
            else:
                self._trello_all_boards = rows
                self._trello_boards = _boards_for_org(rows, self._trello_org_id)
                self._trello_board_cursor = 0
                self._trello_step = STEP_BOARD
                if not self._trello_boards:
                    self._trello_message = "no open boards in this organization"
        if self.mode == "trello":
            self.overlay.update(self._render_trello_menu())

    # ----------------------------------------------------------------- keys

    def _handle_trello(
        self,
        event: Any,
        shift_down: Any = None,
        ctrl_down: bool = False,
        caps_lock: bool = False,
    ) -> RouteDecision:
        """Route a keypress inside the Trello binding wizard.

        Args:
            event: The evdev key event.
            shift_down: The set of held shift keycodes (unused).
            ctrl_down: Whether Ctrl is held (unused).
            caps_lock: Whether caps lock is on (unused).

        Returns:
            A route decision; every key is swallowed by the wizard.
        """
        from evdev import ecodes  # local import: keeps module import-light

        code = event.code
        if code in (ecodes.KEY_ESC,):
            return self._leave_trello_menu()
        if self._trello_step == STEP_WORKSPACE:
            return self._handle_trello_workspace(code)
        if self._trello_step == STEP_ORG:
            return self._handle_trello_list(
                code,
                rows=self._trello_orgs,
                cursor_attr="_trello_org_cursor",
                on_select=self._select_trello_org,
                on_back=self._back_to_workspace,
            )
        if self._trello_step == STEP_BOARD:
            return self._handle_trello_list(
                code,
                rows=self._trello_boards,
                cursor_attr="_trello_board_cursor",
                on_select=self._select_trello_board,
                on_back=self._back_to_orgs,
            )
        return False, None, None

    def _handle_trello_workspace(self, code: int) -> RouteDecision:
        """Pick the GNOME workspace the board is mirrored onto."""
        from evdev import ecodes

        digits = {
            ecodes.KEY_1: 1,
            ecodes.KEY_2: 2,
            ecodes.KEY_3: 3,
            ecodes.KEY_4: 4,
            ecodes.KEY_5: 5,
            ecodes.KEY_6: 6,
            ecodes.KEY_7: 7,
            ecodes.KEY_8: 8,
            ecodes.KEY_9: 9,
            ecodes.KEY_0: 10,
        }
        if code in (ecodes.KEY_LEFT, ecodes.KEY_BACKSPACE):
            return self._leave_trello_menu()
        if code == ecodes.KEY_DELETE and self._trello_workspace:
            return self._unbind_workspace(self._trello_workspace)
        if code in digits:
            self._trello_workspace = digits[code]
            self.overlay.update(self._render_trello_menu())
            return False, None, None
        if code in (ecodes.KEY_UP, ecodes.KEY_DOWN):
            current = self._trello_workspace or 1
            step = -1 if code == ecodes.KEY_UP else 1
            self._trello_workspace = max(1, min(_MAX_WORKSPACE, current + step))
            self.overlay.update(self._render_trello_menu())
            return False, None, None
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER, ecodes.KEY_RIGHT):
            if not self._trello_workspace:
                self._trello_message = "pick a workspace number first"
            elif not TrelloClient().credentials().present:
                self._trello_message = (
                    "no API credentials — see docs/trello-setup.md (.env)"
                )
            else:
                self._start_trello_fetch(STEP_ORG)
            self.overlay.update(self._render_trello_menu())
        return False, None, None

    def _handle_trello_list(
        self,
        code: int,
        *,
        rows: list[dict[str, str]],
        cursor_attr: str,
        on_select,
        on_back,
    ) -> RouteDecision:
        """Shared cursor handling for the organization and board pickers."""
        from evdev import ecodes

        cursor = getattr(self, cursor_attr)
        if code == ecodes.KEY_UP and rows:
            setattr(self, cursor_attr, (cursor - 1) % len(rows))
        elif code == ecodes.KEY_DOWN and rows:
            setattr(self, cursor_attr, (cursor + 1) % len(rows))
        elif code in (ecodes.KEY_LEFT, ecodes.KEY_BACKSPACE):
            return on_back()
        elif code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER, ecodes.KEY_RIGHT):
            if rows and not self._trello_busy:
                return on_select(rows[getattr(self, cursor_attr)])
        self.overlay.update(self._render_trello_menu())
        return False, None, None

    def _back_to_workspace(self) -> RouteDecision:
        """Step back from the organization picker to the workspace picker."""
        self._trello_generation += 1
        self._trello_busy = False
        self._trello_step = STEP_WORKSPACE
        self._trello_message = ""
        self.overlay.update(self._render_trello_menu())
        return False, None, None

    def _back_to_orgs(self) -> RouteDecision:
        """Step back from the board picker to the organization picker."""
        self._trello_generation += 1
        self._trello_busy = False
        self._trello_step = STEP_ORG
        self._trello_message = ""
        self.overlay.update(self._render_trello_menu())
        return False, None, None

    def _select_trello_org(self, org: dict[str, str]) -> RouteDecision:
        """Load the boards of the highlighted organization."""
        org_id = org.get("id") or "me"
        self._trello_org_name = org.get("name") or ""
        self._trello_org_id = None if org_id == "me" else org_id
        if self._trello_all_boards:
            # Boards are fetched once per wizard run and filtered client-side,
            # so stepping between organizations costs no extra round-trip.
            self._trello_boards = _boards_for_org(
                self._trello_all_boards, self._trello_org_id
            )
            self._trello_board_cursor = 0
            self._trello_step = STEP_BOARD
            self._trello_message = (
                "" if self._trello_boards else "no open boards in this organization"
            )
        else:
            self._start_trello_fetch(STEP_BOARD)
        self.overlay.update(self._render_trello_menu())
        return False, None, None

    def _select_trello_board(self, board: dict[str, str]) -> RouteDecision:
        """Persist the binding for the chosen workspace and close the wizard."""
        workspace = self._trello_workspace
        if not workspace:
            return self._back_to_workspace()
        binding = TrelloBinding(
            workspace=int(workspace),
            board_id=str(board.get("id") or ""),
            board_name=str(board.get("name") or "(board)"),
            org_name=self._trello_org_name or "",
        )
        if not binding.board_id:
            self._trello_message = "that board has no id"
            self.overlay.update(self._render_trello_menu())
            return False, None, None
        update_binding(binding)
        # Bind the project to the same desktop so the always-on Ctrl+W filter
        # and the mirrored cards agree about which workspace owns this board.
        if self._trello_project_id:
            self.store.set_project_workspace(self._trello_project_id, int(workspace))
        trello_sync.invalidate(binding.board_id)
        trello_sync.snapshot_for_workspace(binding)
        self.logger.info(
            "notes_mode.py:trello_bound",
            workspace=int(workspace),
            board=binding.board_name,
        )
        self._refresh_workspace_filter()
        return self._leave_trello_menu()

    def _unbind_workspace(self, workspace: int) -> RouteDecision:
        """Remove the board bound to ``workspace`` (Delete on step one)."""
        clear_binding(int(workspace))
        self._trello_message = f"workspace {workspace} unbound"
        self._refresh_workspace_filter()
        self.overlay.update(self._render_trello_menu())
        return False, None, None

    # ----------------------------------------------------------- write path

    def _trello_push_note(self, text: str) -> bool:
        """Create a card instead of a local note when this desktop is bound.

        Args:
            text: The composed note body.

        Returns:
            ``True`` when the text was handed to Trello (successfully or not) and
            the caller must not write it to ``notes.json``; ``False`` when this
            workspace has no board and normal note storage should proceed.
        """
        cleaned = (text or "").strip()
        if not cleaned:
            return False
        binding = self._trello_binding()
        if binding is None:
            return False
        result = trello_sync.push_note(binding, cleaned)
        if result.status == STATUS_OK:
            self.logger.info("notes_mode.py:trello_card_created", board=binding.board_name)
            trello_sync.invalidate(binding.board_id)
        else:
            self.logger.warning(
                "notes_mode.py:trello_card_failed",
                status=result.status,
                detail=result.detail or "",
            )
        return True

    def _trello_complete_note(self, entry: Any) -> bool:
        """Move a mirrored card to the board's Done list.

        Args:
            entry: The highlighted note; ignored unless it mirrors a card.

        Returns:
            ``True`` when the entry was a Trello card and the local done/archive
            path must be skipped.
        """
        if not trello_sync.is_trello_note(entry):
            return False
        binding = self._trello_binding()
        card_id = trello_sync.card_id_for(getattr(entry, "id", "") or "")
        if binding is None or not card_id:
            return True
        result = trello_sync.complete_card(binding, card_id)
        if result.status != STATUS_OK:
            self.logger.warning(
                "notes_mode.py:trello_done_failed",
                status=result.status,
                detail=result.detail or "",
            )
        trello_sync.invalidate(binding.board_id)
        return True

    # --------------------------------------------------------------- render

    def _render_trello_menu(self) -> str:
        """Return the wizard screen for the current step."""
        project_name = ""
        if self._trello_project_id:
            project_name = next(
                (
                    p.name
                    for p in self.store.read_projects()
                    if p.id == self._trello_project_id
                ),
                "",
            )
        header = "📋 Trello board binding"
        if project_name:
            header += f" — {project_name}"
        lines = [header]
        if self._trello_step == STEP_WORKSPACE:
            lines.extend(self._render_trello_workspace_step())
        elif self._trello_step == STEP_ORG:
            lines.extend(
                _render_rows(self._trello_orgs, self._trello_org_cursor, "organization")
            )
            lines.append(
                _join_hint_segments("↑↓-move", "→/enter-boards", "←-back", "esc-close")
            )
        else:
            lines.extend(
                _render_rows(self._trello_boards, self._trello_board_cursor, "board")
            )
            lines.append(
                _join_hint_segments("↑↓-move", "→/enter-bind", "←-back", "esc-close")
            )
        if self._trello_busy:
            lines.append("   loading…")
        elif self._trello_message:
            lines.append(f"   {self._trello_message}")
        return "\n".join(lines)

    def _render_trello_workspace_step(self) -> list[str]:
        """Return the workspace-picker rows plus their hint line."""
        from ..notes.trello_config import read_bindings

        bindings = read_bindings()
        lines = ["   which GNOME workspace mirrors this board?"]
        for workspace in range(1, _MAX_WORKSPACE + 1):
            marker = "▶ " if workspace == self._trello_workspace else "  "
            bound = bindings.get(workspace)
            label = f"workspace {workspace}"
            if bound is not None:
                label += f"  ✓ {bound.board_name}"
            lines.append(f"{marker}{label}")
        lines.append(
            _join_hint_segments(
                "0-9/↑↓-pick", "→/enter-next", "del-unbind", "esc-close"
            )
        )
        return lines


def _rows(data: Any) -> list[dict[str, str]]:
    """Normalize a Trello list payload into ``{"id", "name", "org"}`` rows.

    ``org`` is the owning organization id for boards (empty for personal
    boards and for organization rows themselves); the board picker filters on
    it because Trello's ``/members/me/boards`` endpoint is member-scoped and
    returns every board at once.
    """
    rows: list[dict[str, str]] = []
    if not isinstance(data, list):
        return rows
    for item in data:
        if not isinstance(item, dict):
            continue
        identifier = str(item.get("id") or "")
        name = str(item.get("displayName") or item.get("name") or "").strip()
        if identifier:
            rows.append(
                {
                    "id": identifier,
                    "name": name or "(unnamed)",
                    "org": str(item.get("idOrganization") or ""),
                }
            )
    return rows


def _boards_for_org(
    boards: list[dict[str, str]], org_id: str | None
) -> list[dict[str, str]]:
    """Select the boards owned by ``org_id``, or all of them when ``None``."""
    if not org_id:
        return list(boards)
    return [board for board in boards if board.get("org") == org_id]


def _render_rows(
    rows: list[dict[str, str]], cursor: int, noun: str
) -> list[str]:
    """Render a cursor list, or a placeholder when the fetch found nothing."""
    if not rows:
        return [f"   no {noun} available"]
    return [
        f"{'▶ ' if index == cursor else '  '}{row['name']}"
        for index, row in enumerate(rows)
    ]


def _failure_text(result: Any) -> str:
    """Turn a failed :class:`TrelloResult` into one readable status line."""
    status = getattr(result, "status", "error")
    detail = getattr(result, "detail", "") or ""
    if status == "unauthorized":
        return "Trello rejected the credentials — check .env key/token"
    if status == "rate_limited":
        return "Trello rate limited the request — try again shortly"
    if status == "no_credentials":
        return "no API credentials — see docs/trello-setup.md (.env)"
    return f"Trello request failed ({status}){f': {detail}' if detail else ''}"
