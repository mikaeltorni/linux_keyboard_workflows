"""Read-through mirror of a bound Trello board into ephemeral notes.

The browse pipeline reloads on every keystroke, so this module never blocks on
the network from the render path: :func:`snapshot_for_workspace` answers from a
process-local cache and schedules a background refresh when the cache is stale.
The very first call therefore returns an empty snapshot and the board appears a
moment later, the same way the GitHub clone browser paints from its disk cache
before its fetch lands.

Mirrored cards are turned into :class:`~notes.notes_store.NoteEntry` values that
are **never written to ``notes.json``** — they are built fresh from the snapshot
on each reload and carry the synthetic id ``trello:<card id>`` so downstream
code (and :func:`card_id_for` in particular) can tell them apart from real,
persisted notes.

* :func:`snapshot_for_workspace` — non-blocking cached read used while rendering.
* :func:`refresh_now` — blocking refresh used right after the picker binds a board.
* :func:`entries_for_snapshot` — cards → ephemeral notes, Done list excluded.
* :func:`push_note` / :func:`complete_card` — the write path back to Trello.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from ..trello_client import STATUS_OK, TrelloClient, TrelloResult
from .notes_store import NoteEntry
from .trello_config import TrelloBinding, guess_done_list_id, update_binding

LOGGER = logging.getLogger(__name__)

# Prefix marking an ephemeral, Trello-backed note id.
NOTE_ID_PREFIX = "trello:"

# How long a snapshot is served before a background refresh is scheduled.
CACHE_TTL_SECONDS = 45.0

# Upper bound on cards mirrored from one board, so a huge board cannot wedge
# the overlay's render loop.
MAX_CARDS = 400


@dataclass(frozen=True)
class BoardSnapshot:
    """One fetched view of a board.

    Attributes:
        board_id: Board the snapshot belongs to.
        lists: ``(list id, list name)`` pairs in board order.
        cards: Raw Trello card dicts, board order within each list.
        done_list_id: List treated as Done, excluded from the main view.
        fetched_at: Monotonic clock stamp of the fetch, ``0.0`` when empty.
        status: Status of the last attempt (:data:`trello_client.STATUS_OK`
            when the data is trustworthy).
        detail: Human-readable failure reason, empty when healthy.
    """

    board_id: str
    lists: list[tuple[str, str]] = field(default_factory=list)
    cards: list[dict[str, Any]] = field(default_factory=list)
    done_list_id: str | None = None
    fetched_at: float = 0.0
    status: str = STATUS_OK
    detail: str = ""

    @property
    def loaded(self) -> bool:
        """Whether this snapshot ever completed a successful fetch."""
        return self.fetched_at > 0.0

    @property
    def healthy(self) -> bool:
        """Whether the last attempt succeeded."""
        return self.status == STATUS_OK

    def list_name(self, list_id: str | None) -> str:
        """Return the display name of ``list_id``, or an empty string."""
        for identifier, name in self.lists:
            if identifier == list_id:
                return name
        return ""

    def category_names(self) -> list[str]:
        """Return mirrored list names in board order, Done excluded."""
        return [
            name
            for identifier, name in self.lists
            if identifier != self.done_list_id
        ]


_EMPTY = BoardSnapshot(board_id="")

# board id -> snapshot. Guarded by _LOCK; refreshed off the hotkey thread.
_CACHE: dict[str, BoardSnapshot] = {}
_INFLIGHT: set[str] = set()
_LOCK = threading.Lock()

# Called (with no arguments) after a background refresh changes the cache, so
# the overlay can repaint. Set by the notes controller.
_ON_REFRESH: Callable[[], None] | None = None


def set_refresh_callback(callback: Callable[[], None] | None) -> None:
    """Install the repaint hook fired when a background refresh lands."""
    global _ON_REFRESH
    _ON_REFRESH = callback


def invalidate(board_id: str | None = None) -> None:
    """Drop cached snapshots so the next read refetches.

    Args:
        board_id: Board to forget; ``None`` clears every board.
    """
    with _LOCK:
        if board_id is None:
            _CACHE.clear()
        else:
            _CACHE.pop(board_id, None)


def cached_snapshot(board_id: str) -> BoardSnapshot:
    """Return the cached snapshot for ``board_id`` without any network I/O."""
    with _LOCK:
        return _CACHE.get(board_id, _EMPTY)


def _store(snapshot: BoardSnapshot) -> BoardSnapshot:
    """Cache ``snapshot`` and return what is now cached for its board."""
    with _LOCK:
        previous = _CACHE.get(snapshot.board_id)
        # A failed refresh must not erase data we already have on screen.
        if not snapshot.healthy and previous is not None and previous.loaded:
            snapshot = BoardSnapshot(
                board_id=previous.board_id,
                lists=previous.lists,
                cards=previous.cards,
                done_list_id=previous.done_list_id,
                fetched_at=previous.fetched_at,
                status=snapshot.status,
                detail=snapshot.detail,
            )
        _CACHE[snapshot.board_id] = snapshot
        return snapshot


def _failed(binding: TrelloBinding, result: TrelloResult) -> BoardSnapshot:
    return BoardSnapshot(
        board_id=binding.board_id,
        done_list_id=binding.done_list_id,
        status=result.status,
        detail=result.detail or result.status,
    )


def fetch_snapshot(
    binding: TrelloBinding, client: TrelloClient | None = None
) -> BoardSnapshot:
    """Fetch lists and open cards for ``binding``. Blocking; never raises."""
    api = client or TrelloClient()
    lists_result = api.lists(binding.board_id)
    if lists_result.status != STATUS_OK:
        return _failed(binding, lists_result)
    cards_result = api.cards(binding.board_id)
    if cards_result.status != STATUS_OK:
        return _failed(binding, cards_result)

    raw_lists = [entry for entry in (lists_result.data or []) if isinstance(entry, dict)]
    ordered: list[tuple[str, str]] = []
    for entry in raw_lists:
        identifier = entry.get("id")
        if isinstance(identifier, str) and identifier:
            ordered.append((identifier, str(entry.get("name") or "").strip()))

    done_list_id = binding.done_list_id or guess_done_list_id(raw_lists)
    if done_list_id and done_list_id != binding.done_list_id:
        # Remember the discovery so the Done submenu survives a restart.
        try:
            update_binding(binding.workspace, done_list_id=done_list_id)
        except OSError as exc:  # pragma: no cover - config dir unwritable
            LOGGER.debug("Trello: could not persist done list: %s", exc)

    cards = [
        entry
        for entry in (cards_result.data or [])
        if isinstance(entry, dict) and entry.get("id")
    ][:MAX_CARDS]

    return BoardSnapshot(
        board_id=binding.board_id,
        lists=ordered,
        cards=cards,
        done_list_id=done_list_id,
        fetched_at=time.monotonic(),
        status=STATUS_OK,
    )


def refresh_now(
    binding: TrelloBinding, client: TrelloClient | None = None
) -> BoardSnapshot:
    """Fetch and cache a snapshot synchronously (used after binding a board)."""
    return _store(fetch_snapshot(binding, client=client))


def _refresh_in_background(binding: TrelloBinding) -> None:
    board_id = binding.board_id
    with _LOCK:
        if board_id in _INFLIGHT:
            return
        _INFLIGHT.add(board_id)

    def worker() -> None:
        try:
            snapshot = fetch_snapshot(binding)
            _store(snapshot)
        except Exception as exc:  # pragma: no cover - defensive: worker thread
            LOGGER.debug("Trello refresh failed: %s", exc)
        finally:
            with _LOCK:
                _INFLIGHT.discard(board_id)
        callback = _ON_REFRESH
        if callback is not None:
            try:
                callback()
            except Exception as exc:  # pragma: no cover - defensive
                LOGGER.debug("Trello refresh callback failed: %s", exc)

    threading.Thread(target=worker, name="trello-refresh", daemon=True).start()


def snapshot_for_workspace(
    binding: TrelloBinding | None, refresh: bool = True
) -> BoardSnapshot:
    """Return the cached snapshot for ``binding``, refreshing in the background.

    Args:
        binding: Board binding for the active workspace, or ``None``.
        refresh: When ``False``, never touch the network (used by tests and by
            render passes that only want what is already known).
    """
    if binding is None:
        return _EMPTY
    snapshot = cached_snapshot(binding.board_id)
    if refresh:
        stale = (
            not snapshot.loaded
            or (time.monotonic() - snapshot.fetched_at) >= CACHE_TTL_SECONDS
        )
        if stale:
            _refresh_in_background(binding)
    return snapshot


def card_id_for(note_id: str) -> str | None:
    """Return the Trello card id behind an ephemeral note id, else ``None``."""
    if isinstance(note_id, str) and note_id.startswith(NOTE_ID_PREFIX):
        return note_id[len(NOTE_ID_PREFIX) :] or None
    return None


def is_trello_note(entry: Any) -> bool:
    """Whether ``entry`` is a mirrored Trello card rather than a stored note."""
    return card_id_for(getattr(entry, "id", "") or "") is not None


def _card_text(card: dict[str, Any]) -> str:
    name = str(card.get("name") or "").strip()
    return name or "(untitled card)"


def _card_created_at(card: dict[str, Any]) -> str:
    raw = card.get("dateLastActivity")
    if isinstance(raw, str) and raw:
        try:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            parsed = datetime.now(timezone.utc)
    else:
        parsed = datetime.now(timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _card_deadline(card: dict[str, Any]) -> str | None:
    raw = card.get("due")
    if not isinstance(raw, str) or not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone().isoformat(timespec="minutes")


def entries_for_snapshot(
    snapshot: BoardSnapshot,
    project_id: str | None = None,
    done: bool = False,
) -> list[NoteEntry]:
    """Build ephemeral notes for a snapshot's cards.

    Args:
        snapshot: Board data to mirror.
        project_id: Project tag stamped on every mirrored note so the Ctrl+W
            workspace filter keeps them visible.
        done: When ``True`` return *only* the Done list's cards (the separate
            Done submenu); otherwise return every other list's cards.
    """
    if not snapshot.loaded:
        return []
    order = {identifier: index for index, (identifier, _) in enumerate(snapshot.lists)}
    selected: list[tuple[int, dict[str, Any]]] = []
    for card in snapshot.cards:
        list_id = card.get("idList")
        is_done = bool(list_id) and list_id == snapshot.done_list_id
        if is_done != done:
            continue
        selected.append((order.get(str(list_id), len(order)), card))
    selected.sort(key=lambda pair: pair[0])

    entries: list[NoteEntry] = []
    for _, card in selected:
        category = snapshot.list_name(card.get("idList"))
        tags = [category] if category else []
        entries.append(
            NoteEntry(
                id=f"{NOTE_ID_PREFIX}{card['id']}",
                text=_card_text(card),
                created_at=_card_created_at(card),
                deadline=_card_deadline(card),
                project=project_id,
                tags=tags,
                notify=False,
            )
        )
    return entries


def push_note(
    binding: TrelloBinding,
    text: str,
    snapshot: BoardSnapshot | None = None,
    client: TrelloClient | None = None,
) -> TrelloResult:
    """Create a card for ``text`` on the bound board's inbox list."""
    api = client or TrelloClient()
    view = snapshot if snapshot is not None else cached_snapshot(binding.board_id)
    list_id = binding.inbox_list_id
    if not list_id:
        for identifier, _name in view.lists:
            if identifier != view.done_list_id:
                list_id = identifier
                break
    if not list_id:
        fetched = fetch_snapshot(binding, client=api)
        _store(fetched)
        for identifier, _name in fetched.lists:
            if identifier != fetched.done_list_id:
                list_id = identifier
                break
    if not list_id:
        return TrelloResult(status="no_list", data=None, detail="board has no list")
    result = api.create_card(list_id, text.strip())
    if result.status == STATUS_OK:
        invalidate(binding.board_id)
    return result


def complete_card(
    binding: TrelloBinding, card_id: str, client: TrelloClient | None = None
) -> TrelloResult:
    """Move a card to the Done list, or archive it when no Done list exists."""
    api = client or TrelloClient()
    # The Done list may have been discovered by a fetch after this binding was
    # loaded, so prefer the freshest answer available.
    done_list_id = binding.done_list_id or cached_snapshot(binding.board_id).done_list_id
    if done_list_id:
        result = api.update_card(card_id, list_id=done_list_id)
    else:
        result = api.archive_card(card_id)
    if result.status == STATUS_OK:
        invalidate(binding.board_id)
    return result
