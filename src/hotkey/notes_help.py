"""Categorized hotkey help screen for the notes browse overlay.

The browse list used to trail a single very long one-line key legend. That line
grew past what any overlay width can show, so the legend now lives here as a
*data* catalog of categories (``HELP_SECTIONS``) that the notes controller
renders as a full-screen help page reached with F1.

Components:

* ``HelpEntry`` / ``HelpSection`` — the catalog rows and their category.
* ``notes_hotkeys.HOTKEYS`` — shortcut definitions grouped by task. The
  ``HELP_SECTIONS`` catalog is built from them automatically.
* ``help_request`` / ``run_help_renderer`` — ask the native ``kbw-help``
  program to search the catalog and lay it out in columns and pages. The
  notes overlay is fixed height and cannot scroll, so help is paged, never
  clipped.
* ``render_help_page`` / ``render_terminal_help_page`` — one page as text.

Usage::

    from .notes_help import render_help_page

    text = render_help_page(page_index=0, row_budget=40)
    hits = render_help_page(0, 40, query="agent", search_active=True)
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Sequence
from pathlib import Path


from .notes_hotkeys import (
    HELP_KEY_LABEL,
    HELP_SEARCH_KEY_LABEL,
    INLINE_HELP_KEY_LABEL,
    HelpEntry,
    HelpSection,
    HOTKEYS,
    build_help_sections,
    build_project_help,
)


HELP_SECTIONS: tuple[HelpSection, ...] = build_help_sections(HOTKEYS)

# The desktop entry point ``§ then F1`` deliberately uses a smaller catalog
# than the notes F1 sheet. It documents only actions that operate on the
# focused terminal/session or on a configured terminal phrase, so discovering
# the terminal controls never opens or advertises the notes menu.
TERMINAL_HELP_SECTIONS: tuple[HelpSection, ...] = build_help_sections(HOTKEYS, terminal=True)

# Width of the key column; keys longer than this simply push their description
# one space to the right instead of being truncated.
_KEY_COLUMN = 20

# The pointer the list footers show instead of the old full key legend.
HELP_HINT = f"{HELP_KEY_LABEL}-hotkeys"

# Inline editor panels and F1 share the same shortcut definitions.
INLINE_EDIT_HELP_MODES: frozenset[str] = frozenset(
    {"event", "deadline", "notify_before", "schedule"}
)
_INLINE_EDIT_HELP_ENTRIES: dict[str, tuple[HelpEntry, ...]] = {
    mode: tuple(
        HelpEntry(keys, action)
        for _, keys, action in sorted(
            (order, keys, hotkey.action if action is None else action)
            for hotkey in HOTKEYS
            for entry_mode, order, keys, action in hotkey.inline_entries
            if entry_mode == mode
        )
    )
    for mode in INLINE_EDIT_HELP_MODES
}
EVENT_EDIT_HELP_ENTRIES = _INLINE_EDIT_HELP_ENTRIES["event"]
DEADLINE_EDIT_HELP_ENTRIES = _INLINE_EDIT_HELP_ENTRIES["deadline"]
NOTIFY_BEFORE_EDIT_HELP_ENTRIES = _INLINE_EDIT_HELP_ENTRIES["notify_before"]
SCHEDULE_EDIT_HELP_ENTRIES = _INLINE_EDIT_HELP_ENTRIES["schedule"]

# Keys live on the project selector submenu (P). They used to render as one
# very long hint line under the project rows, which read as clutter; the menu
# now draws them as a multi-column grid (see ``render_key_grid``) directly
# below the list. The entries are generated from the shared shortcut list.
PROJECT_MENU_HELP_ENTRIES: tuple[HelpEntry, ...] = build_project_help(HOTKEYS)

_TITLE = "⌨  NOTES HOTKEYS"
_FOOTER = f"←/→ page   ·   Ctrl+{HELP_SEARCH_KEY_LABEL} search   ·   {HELP_KEY_LABEL}/Esc close"
# Footer shown while the Ctrl+F search box owns the keyboard: typing filters,
# Enter keeps the filter and closes the box, Esc clears it.
_SEARCH_FOOTER = f"type to filter   ·   Enter keep   ·   Esc clear   ·   {HELP_KEY_LABEL} close"
_INLINE_EDIT_HELP_TITLES: dict[str, str] = {
    "event": f"⌨  event edit keys  ·  {INLINE_HELP_KEY_LABEL} hide",
    "deadline": f"⌨  time edit keys  ·  {INLINE_HELP_KEY_LABEL} hide",
    "notify_before": f"⌨  notify-before keys  ·  {INLINE_HELP_KEY_LABEL} hide",
    "schedule": f"⌨  schedule edit keys  ·  {INLINE_HELP_KEY_LABEL} hide",
}
# Backward-compatible alias used by older call sites / tests.
_EVENT_EDIT_HELP_TITLE = _INLINE_EDIT_HELP_TITLES["event"]
# The overlay is far wider than one key column, so the catalog is laid out in
# newspaper columns: categories fill column 1 top-down, then column 2, and so
# on; only a *fifth* column's worth of content starts a new page.
_COLUMNS = 4
# Blank spaces between two rendered columns.
_COLUMN_GUTTER = 3
# Characters per column in a direct render. The background worker uses the
# narrower width so four columns fit small displays.
_HELP_CELL_WIDTH = 37
COMPACT_CELL_WIDTH = 21

_TERMINAL_TITLE = "⌨  TERMINAL HOTKEYS"
_TERMINAL_FOOTER = "←/→ page   ·   F1/Esc close"

# Shown when the renderer is missing or fails.
HELP_UNAVAILABLE = "Could not load hotkey help. Close and retry."

# Built from rust/ by install.sh.
_RENDERER = Path(__file__).resolve().parents[2] / "dist" / "kbw-help"
_RENDER_TIMEOUT_SECONDS = 10


def help_request(
    page_index: int,
    row_budget: int,
    query: str = "",
    search_active: bool = False,
    sections: Sequence[HelpSection] = HELP_SECTIONS,
    title: str = _TITLE,
    footer: str = _FOOTER,
    width: int | None = None,
) -> dict:
    """Describe one help page for the native renderer.

    Parameters: page_index - zero-based page, clamped by the renderer; row_budget - overlay rows
        including title and footer; query - Ctrl+F text; search_active - whether the search box owns
        the keyboard; sections - catalog; title - heading; footer - closing key hint;
        width - characters per column, None for the direct-render width.
    Returns: the renderer's JSON request.
    """
    print(f"page_index={page_index} row_budget={row_budget} query={query!r} search_active={search_active}")
    result = {
        "page": page_index,
        "rows": max(row_budget, 0),
        "query": query,
        "active": search_active,
        "width": _HELP_CELL_WIDTH if width is None else width,
        "title": title,
        "footer": _SEARCH_FOOTER if search_active else footer,
        "sections": sections,
    }
    print(f"sections={len(sections)}")
    return result


def terminal_help_request(page_index: int, row_budget: int, width: int | None = None) -> dict:
    """Describe one page of the terminal-only sheet behind the desktop ``§ then F1``.

    Parameters: page_index - zero-based page; row_budget - overlay rows; width - characters per column.
    Returns: the renderer's JSON request.
    """
    print(f"page_index={page_index} row_budget={row_budget} width={width}")
    return help_request(
        page_index, row_budget, sections=TERMINAL_HELP_SECTIONS,
        title=_TERMINAL_TITLE, footer=_TERMINAL_FOOTER, width=width,
    )


def run_help_renderer(request: dict) -> dict:
    """Lay out one help page with the native renderer.

    Parameters: request - a request from ``help_request``.
    Returns: ``text`` and the ``pages`` count, or ``error`` when rendering failed.
    """
    print(f"page={request['page']} rows={request['rows']}")
    try:
        child = subprocess.run(
            [str(_RENDERER)], input=json.dumps(request), text=True,
            capture_output=True, timeout=_RENDER_TIMEOUT_SECONDS, check=False,
        )
        if child.returncode:
            result = {"error": f"help renderer exited {child.returncode}"}
        else:
            result = json.loads(child.stdout)
            if (not isinstance(result, dict) or not isinstance(result.get("text"), str)
                    or not isinstance(result.get("pages"), int) or result["pages"] < 1):
                raise ValueError("invalid help renderer response")
    except (OSError, subprocess.TimeoutExpired, ValueError) as error:
        result = {"error": str(error)}
    print(f"pages={result.get('pages')} error={result.get('error')}")
    return result


def render_help_page(page_index: int, row_budget: int, query: str = "", search_active: bool = False) -> str:
    """Render one page of the notes help as overlay text.

    Parameters: page_index - zero-based page, clamped; row_budget - overlay rows;
        query - Ctrl+F text; search_active - whether the search box owns the keyboard.
    Returns: the page, or a short message when it cannot be rendered.
    """
    print(f"page_index={page_index} row_budget={row_budget}")
    result = run_help_renderer(help_request(page_index, row_budget, query, search_active))
    text = result.get("text", HELP_UNAVAILABLE)
    print(f"length={len(text)}")
    return text


def render_terminal_help_page(page_index: int, row_budget: int) -> str:
    """Render one page of the terminal-only help as overlay text.

    Parameters: page_index - zero-based page, clamped; row_budget - overlay rows.
    Returns: the page, or a short message when it cannot be rendered.
    """
    print(f"page_index={page_index} row_budget={row_budget}")
    result = run_help_renderer(terminal_help_request(page_index, row_budget))
    text = result.get("text", HELP_UNAVAILABLE)
    print(f"length={len(text)}")
    return text


def _side_by_side(columns: list[list[str]]) -> list[str]:
    """Join up to ``_COLUMNS`` column blocks into one set of wide body lines.

    Each column is padded to its own widest line plus ``_COLUMN_GUTTER`` so the
    key/action alignment inside a column survives, and trailing padding is
    stripped to keep the overlay payload short.

    Args:
        columns: The column blocks to render next to each other.

    Returns:
        One line per row of the tallest column.
    """
    height = max((len(column) for column in columns), default=0)
    widths = [
        max((len(line) for line in column), default=0) for column in columns
    ]
    lines: list[str] = []
    for row in range(height):
        cells = []
        for column, width in zip(columns, widths):
            cell = column[row] if row < len(column) else ""
            cells.append(cell.ljust(width + _COLUMN_GUTTER))
        lines.append("".join(cells).rstrip())
    return lines


def render_inline_edit_help_lines(mode: str) -> list[str]:
    """Return the compact multi-line F4 panel for an inline editor mode.

    The panel sits under the edited note (not a full-screen F1 sheet) and lists
    only the live chords for that editor (event, deadline, notify-before, or
    schedule). Callers join the lines into the browse body.

    Args:
        mode: One of ``INLINE_EDIT_HELP_MODES`` (``event``, ``deadline``,
            ``notify_before``, ``schedule``).

    Returns:
        Title line plus one indented ``keys  action`` line per entry, or an
        empty list when ``mode`` has no F4 panel.
    """
    entries = _INLINE_EDIT_HELP_ENTRIES.get(mode)
    title = _INLINE_EDIT_HELP_TITLES.get(mode)
    if not entries or not title:
        return []
    lines = [f"   {title}"]
    for entry in entries:
        lines.append(f"   {entry.keys.ljust(_KEY_COLUMN)} {entry.action}")
    return lines


def render_key_grid(
    entries: Sequence[HelpEntry],
    columns: int = _COLUMNS,
    indent: str = "   ",
) -> list[str]:
    """Lay out compact ``keys → action`` pairs in newspaper columns.

    Used by submenus (e.g. the project selector) that used to trail one very
    long single-line legend: the same catalog reads far better as a few short
    columns under the list. Entries fill column 1 top-down, then column 2, and
    so on — the same reading order as the F1 sheet — and each column aligns its
    own key width so the actions line up per column.

    Args:
        entries: The key/action pairs to render, in catalog order.
        columns: How many columns to spread the entries over (at least 1).
        indent: Prefix drawn before every cell, matching the menu's list rows.

    Returns:
        One line per grid row, ready to append to an overlay body. Empty when
        ``entries`` is empty.
    """
    items = list(entries)
    if not items:
        return []
    column_count = max(int(columns), 1)
    height = -(-len(items) // column_count)
    blocks: list[list[str]] = []
    for start in range(0, len(items), height):
        chunk = items[start:start + height]
        width = max(len(entry.keys) for entry in chunk)
        blocks.append(
            [f"{indent}{entry.keys.ljust(width)}  {entry.action}" for entry in chunk]
        )
    return _side_by_side(blocks)


def render_event_edit_help_lines() -> list[str]:
    """Return the compact multi-line F4 panel for the inline event editor.

    Thin wrapper around :func:`render_inline_edit_help_lines` kept for call
    sites and tests that still name the event-only panel.

    Returns:
        Title line plus one indented ``keys  action`` line per entry.
    """
    return render_inline_edit_help_lines("event")
