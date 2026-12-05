"""Persisted GNOME-workspace → Trello-board bindings.

The Trello integration is deliberately *scoped to one workspace*: the user
picks a desktop workspace in the projects submenu (``T``), drills through
organizations → boards, and from then on that workspace mirrors exactly that
board — its lists become categories, its cards become ephemeral notes, and new
notes written there become Trello cards.

Only the *binding* lives here (board id, human names, the id of the list that
means "Done"). It is configuration, not a secret, and not note content, so it
sits next to the other small JSON settings files under
``$PHRASE_AUTOMATION_CONFIG_DIR`` / ``$XDG_CONFIG_HOME`` — never inside
``notes.json`` (which sibling worktrees share) and never inside the repository.
Credentials stay in ``.env`` (see ``docs/trello-setup.md``).

* :func:`trello_config_path` — where bindings are stored.
* :func:`read_bindings` / :func:`binding_for_workspace` — readers used by the
  browse pipeline on every reload, so they must never raise.
* :func:`write_binding` / :func:`clear_binding` — setters behind the picker UI.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

# File name under the phrase-automation config directory.
_CONFIG_FILE_NAME = "trello.json"

# Top-level key holding the per-workspace map inside the document.
_WORKSPACES_KEY = "workspaces"

# List names treated as "done" when a board is first bound. The Done list is
# excluded from the mirrored categories and lives on its own submenu.
DONE_LIST_NAMES = ("done", "complete", "completed", "finished", "shipped")


@dataclass(frozen=True)
class TrelloBinding:
    """One workspace ↔ board binding.

    Attributes:
        workspace: 1-based GNOME workspace number the board is mirrored on.
        board_id: Trello board id (stable, survives renames).
        board_name: Board name at bind time, shown in menus.
        org_name: Organization/Workspace display name, shown for context.
        done_list_id: List id treated as Done; its cards are hidden from the
            main view and shown on the Done submenu instead. ``None`` until a
            list named like :data:`DONE_LIST_NAMES` is discovered.
        inbox_list_id: List new notes are pushed to as cards. ``None`` means
            "first non-done list on the board", resolved at write time.
    """

    workspace: int
    board_id: str
    board_name: str = ""
    org_name: str = ""
    done_list_id: str | None = None
    inbox_list_id: str | None = None

    def as_dict(self) -> dict[str, Any]:
        """Serialize, omitting unset optional keys for a small, stable file."""
        document: dict[str, Any] = {"board_id": self.board_id}
        if self.board_name:
            document["board_name"] = self.board_name
        if self.org_name:
            document["org_name"] = self.org_name
        if self.done_list_id:
            document["done_list_id"] = self.done_list_id
        if self.inbox_list_id:
            document["inbox_list_id"] = self.inbox_list_id
        return document

    @classmethod
    def from_dict(cls, workspace: int, document: Any) -> "TrelloBinding | None":
        """Rebuild a binding from stored JSON, or ``None`` when unusable."""
        if not isinstance(document, dict):
            return None
        board_id = document.get("board_id")
        if not isinstance(board_id, str) or not board_id:
            return None
        return cls(
            workspace=workspace,
            board_id=board_id,
            board_name=str(document.get("board_name") or ""),
            org_name=str(document.get("org_name") or ""),
            done_list_id=document.get("done_list_id") or None,
            inbox_list_id=document.get("inbox_list_id") or None,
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


def trello_config_path(path: str | Path | None = None) -> Path:
    """Return the JSON file holding the workspace → board bindings.

    Args:
        path: Optional explicit file path (tests, alternate profiles).
    """
    if path is not None:
        return Path(path)
    return config_dir() / _CONFIG_FILE_NAME


def _read_document(path: str | Path | None) -> dict[str, Any]:
    """Return the parsed settings document, ``{}`` when missing or malformed."""
    config_path = trello_config_path(path)
    try:
        raw = config_path.read_text(encoding="utf-8")
        document = json.loads(raw)
    except (OSError, ValueError):
        return {}
    return document if isinstance(document, dict) else {}


def read_bindings(path: str | Path | None = None) -> dict[int, TrelloBinding]:
    """Return every stored binding keyed by workspace number.

    Never raises: the browse pipeline calls this on every reload, and a broken
    config must degrade to "no Trello board" rather than break note taking.
    """
    workspaces = _read_document(path).get(_WORKSPACES_KEY)
    if not isinstance(workspaces, dict):
        return {}
    bindings: dict[int, TrelloBinding] = {}
    for key, value in workspaces.items():
        try:
            workspace = int(key)
        except (TypeError, ValueError):
            continue
        binding = TrelloBinding.from_dict(workspace, value)
        if binding is not None:
            bindings[workspace] = binding
    return bindings


def binding_for_workspace(
    workspace: int | None, path: str | Path | None = None
) -> TrelloBinding | None:
    """Return the binding for one workspace, or ``None`` when unbound."""
    if workspace is None:
        return None
    return read_bindings(path).get(int(workspace))


def write_binding(
    binding: TrelloBinding, path: str | Path | None = None
) -> TrelloBinding:
    """Persist one binding, replacing any previous board on that workspace.

    Returns:
        The binding as stored, so callers can keep an in-memory copy.
    """
    config_path = trello_config_path(path)
    document = _read_document(path)
    workspaces = document.get(_WORKSPACES_KEY)
    if not isinstance(workspaces, dict):
        workspaces = {}
    workspaces[str(binding.workspace)] = binding.as_dict()
    document[_WORKSPACES_KEY] = workspaces
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return binding


def update_binding(
    workspace: int, path: str | Path | None = None, **fields: Any
) -> TrelloBinding | None:
    """Patch stored fields of one binding (Done/inbox list choices).

    Returns:
        The updated binding, or ``None`` when the workspace has no board.
    """
    binding = binding_for_workspace(workspace, path)
    if binding is None:
        return None
    return write_binding(replace(binding, **fields), path)


def clear_binding(workspace: int, path: str | Path | None = None) -> bool:
    """Remove the board bound to ``workspace``.

    Returns:
        ``True`` when a binding was removed, ``False`` when there was none.
    """
    config_path = trello_config_path(path)
    document = _read_document(path)
    workspaces = document.get(_WORKSPACES_KEY)
    if not isinstance(workspaces, dict) or str(workspace) not in workspaces:
        return False
    workspaces.pop(str(workspace))
    document[_WORKSPACES_KEY] = workspaces
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return True


def guess_done_list_id(lists: list[dict[str, Any]]) -> str | None:
    """Return the id of the list that means "Done", if one is obvious.

    Args:
        lists: Raw Trello list dicts in board order.
    """
    for entry in lists:
        name = str(entry.get("name") or "").strip().lower()
        if name in DONE_LIST_NAMES:
            identifier = entry.get("id")
            if isinstance(identifier, str) and identifier:
                return identifier
    return None
