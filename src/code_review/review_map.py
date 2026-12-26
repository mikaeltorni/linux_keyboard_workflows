"""File details shared by the active diff and the other worktree checklists."""

from functools import partial

from .. import native
from .paging import count_pages
from .progress import FileDelta
from ..overlay.notes_display import format_review_map_text, text_display_width


# Cells in one diff row. Wrapped rows start after three tabs.
DIFF_COLUMN_CHARS = 140
WRAP_INDENT_CHARS = 12


def visual_rows(file):
    """Wrap one diff into padded rows, using the same binary notice as the viewer.
    Parameters: file - changed file.
    Returns: visual rows and the source indices they represent.
    """
    print(f"file={file.path}")
    if file.binary and file.status != "deleted":
        result = ("▶ binary file changed",), (0,)
    else:
        kinds, texts, old, new = zip(*file.lines) if file.lines else ((), (), (), ())
        rows = native.call(
            "review_rows", kinds=kinds, texts=texts, old=old, new=new,
            width=DIFF_COLUMN_CHARS, indent=WRAP_INDENT_CHARS,
        )
        result = tuple(rows["rows"]), tuple(rows["owners"])
    print(f"rows={len(result[0])} owners={len(result[1])}")
    return result


def file_deltas(workspace, wrap):
    """Keep row counts and changes without retaining sibling diff content.
    Parameters: workspace - loaded checkout; wrap - visual rows and owners for a file.
    Returns: display and progress metadata in file order.
    """
    print(f"workspace={workspace.root if workspace else None} wrap={object.__repr__(wrap)}")
    files = (workspace.files or workspace.published_files or workspace.approved_files) if workspace else ()
    result = tuple(FileDelta((workspace.root, f.path), f.additions, f.deletions, f.binary, len(wrap(f)[0]))
                   for f in files)
    print(result)
    return result


def file_row(review, file, name, number, pages, visited, checked, selected, width):
    """Render a file in the same columns across checkouts.
    Parameters: review - review formatter; file - change counts and binary flag; name - display path;
        number - file ordinal; pages - page count; visited - seen pages; checked - review mark;
        selected - show the current file pointer; width - available cells.
    Returns: a marked file cell.
    """
    print(f"review={object.__repr__(review)} file={file} name={name} number={number} pages={pages} "
          f"visited={visited} checked={checked} selected={selected} width={width}")
    pointer = "▶" if selected else " "
    mark = "✓" if checked else " "
    coverage = review._visited_page_summary(visited, pages)
    delta = "binary" if file.binary else f"+{file.additions} -{file.deletions}"
    row = (
        f"    {pointer}{mark} {number:02} {review._short_review_path(name, width=24):<24} "
        f"{delta:>11}  {len(visited)}/{pages} {coverage}"
    )
    if text_display_width(row) > width:
        while text_display_width(row) >= width:
            row = row[:-1]
        row += "…"
    result = format_review_map_text(row, reviewed=checked)
    print(result)
    return result


def sibling_row(review, item, number, seen, checked, width, page_size):
    """Measure coverage only for a visible sibling file.
    Parameters: review - formatter; item - indexed change; number - file ordinal; seen - saved pages;
        checked - reviewed paths; width - available cells; page_size - rows per page.
    Returns: the formatted file cell.
    """
    print(f"review={object.__repr__(review)} item={item} number={number} seen={seen} "
          f"checked={checked} width={width} page_size={page_size}")
    name = item.path[1]
    pages = count_pages(item.rows, page_size)
    visited = set(range(pages)) if name in checked else {p for p in seen.get(name, ()) if 0 <= p < pages}
    result = file_row(review, item, name, number, pages, visited, name in checked, False, width)
    print(result)
    return result


def sibling_rows(review, details, positions, first, page_size, path, checked, width):
    """Restore a sibling checklist without moving the active cursor.
    Parameters: review - formatter; details - indexed changes; positions - saved progress;
        first - first file numbers; page_size - rows per page; path - checkout key;
        checked - reviewed paths; width - available cells.
    Returns: deferred file cells for the visible window.
    """
    print(f"review={object.__repr__(review)} details={details.get(path)} positions={positions.get(path)} "
          f"first={first.get(path)} page_size={page_size} path={path} checked={checked} width={width}")
    position = positions.get(path)
    seen = dict(position.visited_pages) if position and position.page_size == page_size else {}
    result = [
        partial(sibling_row, review, item, number, seen, checked, width, page_size)
        for number, item in enumerate(details.get(path) or (), first.get(path, 1))
    ]
    print(f"cells={len(result)}")
    return result
