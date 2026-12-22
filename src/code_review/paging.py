"""Map wrapped review rows to fixed pages and the diff lines that select them."""

import bisect


def count_pages(row_count, page_size):
    """Count the fixed pages needed for wrapped rows.

    Parameters: row_count - wrapped rows; page_size - rows per page.
    Returns: the page count, at least one.
    """
    print(f"row_count={row_count} page_size={page_size}")
    result = max((row_count + page_size - 1) // page_size, 1)
    print(result)
    return result


def line_for_page(owners, page, page_size):
    """Choose the line to select when a page opens.

    Prefers the first line starting on the page; a line filling the whole page
    is the only choice there.

    Parameters: owners - source line per wrapped row; page - zero-based page; page_size - rows per page.
    Returns: the source line index, zero when there are no rows.
    """
    print(f"owners={len(owners)} page={page} page_size={page_size}")
    if not owners:
        print(0)
        return 0
    start = min(page * page_size, len(owners) - 1)
    result = owners[start]
    if start and owners[start - 1] == result:
        following = bisect.bisect_right(owners, result)
        if following < min(start + page_size, len(owners)):
            result = owners[following]
    print(result)
    return result


def page_for_line(owners, line_index, page_size, opened_page=None):
    """Find the page displaying a selected line.

    Parameters: owners - source line per wrapped row; line_index - selected line;
        page_size - rows per page; opened_page - page explicitly opened for this line, or None.
    Returns: the opened page while the line still covers its first row, else the line's first page.
    """
    print(f"owners={len(owners)} line_index={line_index} page_size={page_size} opened_page={opened_page}")
    if opened_page is not None:
        start = opened_page * page_size
        if start < len(owners) and owners[start] == line_index:
            print(opened_page)
            return opened_page
    position = bisect.bisect_left(owners, line_index)
    result = min(position // page_size, count_pages(len(owners), page_size) - 1)
    print(result)
    return result
