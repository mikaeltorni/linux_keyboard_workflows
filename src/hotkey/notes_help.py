"""Categorized hotkey help screen for the notes browse overlay.

The browse list used to trail a single very long one-line key legend. That line
grew past what any overlay width can show, so the legend now lives here as a
*data* catalog of categories (``HELP_SECTIONS``) that the notes controller
renders as a full-screen help page reached with F1.

Components:

* ``HelpEntry`` / ``HelpSection`` — the catalog rows and their category.
* ``notes_hotkeys.HOTKEYS`` — shortcut definitions grouped by task. The
  ``HELP_SECTIONS`` catalog is built from them automatically.
* ``help_columns`` — pack the catalog into newspaper columns of the overlay's
  row budget.
* ``help_pages`` / ``render_help_page`` / ``help_page_count`` — group those
  columns four-per-page and render them side by side. The notes overlay is
  fixed height and cannot scroll, so a fifth column's worth of content starts
  a new page (walked with ←/→); help is paged, never clipped.
* ``filter_help_sections`` / ``help_match_count`` — the Ctrl+F incremental
  search over the catalog. Every layout/render entry point takes the same
  optional ``query``, so a filtered sheet pages exactly like the full one.

Usage::

    from .notes_help import help_page_count, render_help_page

    text = render_help_page(page_index=0, row_budget=40)
    hits = render_help_page(0, 40, query="agent", search_active=True)
"""

from __future__ import annotations

from collections.abc import Sequence
from textwrap import wrap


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
# Caret drawn at the end of the live search query.
_SEARCH_CARET = "▌"
# Shown instead of the catalog when a query matches no documented hotkey.
_NO_MATCH_LINE = "   (no hotkey matches that search)"
_INLINE_EDIT_HELP_TITLES: dict[str, str] = {
    "event": f"⌨  event edit keys  ·  {INLINE_HELP_KEY_LABEL} hide",
    "deadline": f"⌨  time edit keys  ·  {INLINE_HELP_KEY_LABEL} hide",
    "notify_before": f"⌨  notify-before keys  ·  {INLINE_HELP_KEY_LABEL} hide",
    "schedule": f"⌨  schedule edit keys  ·  {INLINE_HELP_KEY_LABEL} hide",
}
# Backward-compatible alias used by older call sites / tests.
_EVENT_EDIT_HELP_TITLE = _INLINE_EDIT_HELP_TITLES["event"]
# Header, blank spacer and footer lines the renderer always draws.
_CHROME_LINES = 3


def _chrome_lines(query: str = "", search_active: bool = False) -> int:
    """Return the rows the help chrome eats before the catalog body.

    Args:
        query: The active Ctrl+F query, if any.
        search_active: True while the search box owns the keyboard.

    Returns:
        ``_CHROME_LINES``, plus one row for the search line when it is shown.
    """
    return _CHROME_LINES + (1 if search_active or query else 0)

# The overlay is far wider than one key column, so the catalog is laid out in
# newspaper columns: categories fill column 1 top-down, then column 2, and so
# on; only a *fifth* column's worth of content starts a new page.
_COLUMNS = 4
# Blank spaces between two rendered columns.
_COLUMN_GUTTER = 3
# The isolated renderer selects a narrower width so four columns fit small displays.
_HELP_CELL_WIDTH = 37


def _section_lines(section: HelpSection) -> list[str]:
    """Format a category in compact, automatically wrapped columns.

    Parameters: section - category and its hotkey entries.
    Returns: category header followed by compact key and description lines.
    """
    print(f"section={section}")
    width = _HELP_CELL_WIDTH
    title = wrap(section.title, width=width - 2) or [""]
    lines = [f"▌ {title[0]}"]
    lines.extend(f"  {part}" for part in title[1:])
    for entry in section.entries:
        key = entry.keys.strip()
        keys = [key] if len(key) <= width else wrap(key, width=width - 1)
        combined = f" {key}  {entry.action}"
        if len(combined) <= width:
            lines.append(combined)
            continue
        lines.append(f" {keys[0]}")
        lines.extend(f"  {part}" for part in keys[1:])
        lines.extend(f"  {part}" for part in wrap(entry.action, width=width - 3))
    print(lines)
    return lines


def filter_help_sections(
    query: str, sections: Sequence[HelpSection] = HELP_SECTIONS
) -> tuple[HelpSection, ...]:
    """Return ``sections`` narrowed to the entries matching ``query``.

    The query is split on whitespace and every term must match (AND), so
    ``"ctrl agent"`` finds the agent chords only. A term matches when it is a
    case-insensitive substring of the entry's keys, its action text, or the
    category title — the last one keeps a whole category discoverable by name
    (e.g. ``"archive"``). Categories left without entries are dropped.

    Args:
        query: Raw text the user typed into the Ctrl+F box; may be empty.
        sections: Catalog to filter; defaults to the shipped ``HELP_SECTIONS``.

    Returns:
        The matching sections, in catalog order. An empty query returns the
        catalog unchanged.
    """
    terms = query.lower().split()
    if not terms:
        return tuple(sections)
    matched: list[HelpSection] = []
    for section in sections:
        title = section.title.lower()
        entries = tuple(
            entry
            for entry in section.entries
            if all(
                term in title
                or term in entry.keys.lower()
                or term in entry.action.lower()
                for term in terms
            )
        )
        if entries:
            matched.append(HelpSection(section.title, entries))
    return tuple(matched)


def help_match_count(
    query: str, sections: Sequence[HelpSection] = HELP_SECTIONS
) -> int:
    """Return how many documented hotkeys match ``query``.

    Args:
        query: Raw Ctrl+F query text; empty counts the whole catalog.
        sections: Catalog to count; defaults to the notes catalog.

    Returns:
        The number of matching ``HelpEntry`` rows.
    """
    return sum(
        len(section.entries) for section in filter_help_sections(query, sections)
    )


def _pack_columns(blocks: list[list[str]], height: int) -> list[list[str]]:
    """Pack categories into columns without separating keys from descriptions.

    Parameters: blocks - formatted category lines; height - maximum column rows.
    Returns: ordered columns bounded by the requested height.
    """
    print(f"blocks={blocks} height={height}")
    columns: list[list[str]] = []
    current: list[str] = []
    for block in blocks:
        rest = list(block)
        if current and len(current) + 1 + len(rest) > height:
            columns.append(current)
            current = []
        if current:
            current.append("")
        while len(rest) > height:
            cut = height
            while cut > 1 and rest[cut].startswith("  "):
                cut -= 1
            head, rest = rest[:cut], rest[cut:]
            columns.append(current + head if current else head)
            current = []
        current = current + rest if current else rest
    if current:
        columns.append(current)
    print(columns)
    return columns


def help_columns(
    row_budget: int,
    query: str = "",
    search_active: bool = False,
    sections: Sequence[HelpSection] = HELP_SECTIONS,
) -> list[list[str]]:
    """Pack the catalog into balanced columns of at most ``row_budget``.

    The column height is the *shortest* height that still fits the catalog in
    ``_COLUMNS`` columns, so the hotkeys spread across the full overlay width
    instead of piling into one tall column. When even full-height columns need
    more than ``_COLUMNS`` of them, the extra columns spill onto further pages.

    Args:
        row_budget: Total rows the overlay can show, chrome included.
        query: Ctrl+F search text; only matching hotkeys are packed.
        search_active: True while the search box occupies one chrome row.
        sections: Catalog to pack; defaults to the notes catalog.

    Returns:
        A list of columns, each a list of body lines (no header or footer).
    """
    body_budget = max(row_budget - _chrome_lines(query, search_active), 1)
    blocks = [
        _section_lines(section)
        for section in filter_help_sections(query, sections)
    ]
    if not blocks:
        return [[_NO_MATCH_LINE]]
    total = sum(len(block) for block in blocks) + max(len(blocks) - 1, 0)
    tallest = max((len(block) for block in blocks), default=1)
    ideal = max(-(-total // _COLUMNS), tallest, 1)
    for height in range(min(ideal, body_budget), body_budget + 1):
        columns = _pack_columns(blocks, height)
        if len(columns) <= _COLUMNS:
            return columns or [[]]
    return _pack_columns(blocks, body_budget) or [[]]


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


def help_pages(
    row_budget: int,
    query: str = "",
    search_active: bool = False,
    sections: Sequence[HelpSection] = HELP_SECTIONS,
) -> list[list[str]]:
    """Split the hotkey catalog into pages that fit ``row_budget`` rows.

    A page is ``_COLUMNS`` columns wide; the catalog only spills onto a second
    page once every column of the current one is full. Left/right paging
    in the notes controller walks these pages.

    Args:
        row_budget: Total rows the overlay can show, chrome included.
        query: Ctrl+F search text; only matching hotkeys are paged.
        search_active: True while the search box occupies one chrome row.
        sections: Catalog to page; defaults to the notes catalog.

    Returns:
        A list of pages, each a list of body lines (no header or footer).
    """
    columns = help_columns(row_budget, query, search_active, sections)
    pages = [
        _side_by_side(columns[start:start + _COLUMNS])
        for start in range(0, len(columns), _COLUMNS)
    ]
    return pages or [[]]


def help_page_count(
    row_budget: int,
    query: str = "",
    search_active: bool = False,
    sections: Sequence[HelpSection] = HELP_SECTIONS,
) -> int:
    """Return how many help pages the catalog needs at ``row_budget`` rows.

    Args:
        row_budget: Total rows the overlay can show, chrome included.
        query: Ctrl+F search text; only matching hotkeys are counted.
        search_active: True while the search box occupies one chrome row.
        sections: Catalog to count; defaults to the notes catalog.

    Returns:
        The page count, always at least ``1``.
    """
    return len(help_pages(row_budget, query, search_active, sections))


def render_help_page(
    page_index: int,
    row_budget: int,
    query: str = "",
    search_active: bool = False,
    sections: Sequence[HelpSection] = HELP_SECTIONS,
    title: str = _TITLE,
    footer: str = _FOOTER,
) -> str:
    """Render one help page as overlay text.

    Args:
        page_index: Zero-based page to show; clamped into range.
        row_budget: Total rows the overlay can show, chrome included.
        query: Ctrl+F search text; the sheet shows only matching hotkeys and
            gains a search line reporting the hit count.
        search_active: True while the search box owns the keyboard, which draws
            a caret after the query and swaps in the search key hints.
        sections: Catalog to render; defaults to the notes catalog.
        title: Header text for the catalog.
        footer: Closing key hint for the catalog.

    Returns:
        The page text: title with the page counter, the optional search line,
        the categorized hotkeys, and the closing key hint.
    """
    pages = help_pages(row_budget, query, search_active, sections)
    index = min(max(page_index, 0), len(pages) - 1)
    counter = f" — page {index + 1}/{len(pages)}" if len(pages) > 1 else ""
    header = [f"{title}{counter}"]
    if search_active or query:
        header.append(_search_line(query, search_active, sections))
    rendered_footer = _SEARCH_FOOTER if search_active else footer
    return "\n".join([*header, *pages[index], rendered_footer])


_TERMINAL_TITLE = "⌨  TERMINAL HOTKEYS"
_TERMINAL_FOOTER = "←/→ page   ·   F1/Esc close"


def terminal_help_page_count(row_budget: int) -> int:
    """Return the number of pages in the direct terminal hotkey sheet."""
    return help_page_count(row_budget, sections=TERMINAL_HELP_SECTIONS)


def render_terminal_help_page(page_index: int, row_budget: int) -> str:
    """Render the terminal-only sheet used by the desktop §+F1 entry point."""
    return render_help_page(
        page_index,
        row_budget,
        sections=TERMINAL_HELP_SECTIONS,
        title=_TERMINAL_TITLE,
        footer=_TERMINAL_FOOTER,
    )


def _search_line(
    query: str,
    search_active: bool,
    sections: Sequence[HelpSection] = HELP_SECTIONS,
) -> str:
    """Return the Ctrl+F status row drawn under the help title.

    Args:
        query: The current query text.
        search_active: True while the box owns the keyboard (draws a caret).

    Returns:
        A line naming the query and how many hotkeys it matches.
    """
    caret = _SEARCH_CARET if search_active else ""
    hits = help_match_count(query, sections)
    tail = "" if not query else f"   ({hits} match{'' if hits == 1 else 'es'})"
    return f"   Search: {query}{caret}{tail}"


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
