"""Scroll position of the worktree list beside a review diff."""

# List rows moved per Ctrl+wheel notch.
WORKTREE_SCROLL_ROWS = 5
# Cells kept free at the right edge of the list: a gap and the bar.
SCROLL_BAR_CELLS = 2


def list_offset(requested: int | None, total: int, height: int, group: range, focus: int) -> int:
    """Choose the first visible list row.
    Parameters: requested - scrolled offset, or None to follow the selection; total - all list rows;
        height - visible rows; group - rows of the selected checkout; focus - selected file or title row.
    Returns: an offset that keeps the window inside the list.
    """
    print(f"requested={requested} total={total} height={height} group={group} focus={focus}")
    if requested is not None:
        offset = requested
    elif len(group) <= height:
        offset = group.start - (height - len(group)) // 2
    elif focus - group.start < height:
        offset = group.start
    else:
        offset = focus - height // 2
    result = max(0, min(offset, total - height))
    print(result)
    return result


def scroll_bar(offset: int, total: int, height: int) -> list[str]:
    """Draw the bar that shows which part of the list is visible.
    Parameters: offset - first visible row; total - all list rows; height - visible rows, below total.
    Returns: one thumb or track character per visible row.
    """
    print(f"offset={offset} total={total} height={height}")
    thumb = max(1, height * height // total)
    # The thumb touches an end only when the list does.
    travel = height - thumb
    start = round(offset * travel / (total - height))
    if offset and travel > 1:
        start = max(1, start)
    if offset < total - height and travel > 1:
        start = min(travel - 1, start)
    result = ["█" if start <= row < start + thumb else "│" for row in range(height)]
    print(result)
    return result


def selection_key(review) -> tuple:
    """Identify the checkout and file that a scrolled position belongs to.
    Parameters: review - controller showing several checkouts.
    Returns: a key that changes when the user selects another checkout or file.
    """
    print(f"review={object.__repr__(review)}")
    if review._push_review:
        checkout = review._session_plan.index
    else:
        checkout = review.sessions[review.session_index].project_path
    result = (review.session_index, checkout, review.file_index)
    print(result)
    return result


def requested_offset(review) -> int | None:
    """Read the user's scrolled position while its selection is still current.
    Parameters: review - controller showing several checkouts.
    Returns: the scrolled offset, or None to follow the selection.
    """
    print(f"review={object.__repr__(review)}")
    result = review._sidebar_offset if review._sidebar_scrolled_for == selection_key(review) else None
    print(result)
    return result


def scroll_worktrees(review, direction: str) -> bool:
    """Scroll the worktree list without changing the selected checkout or file.
    Parameters: review - review controller; direction - wheel direction, "up" or "down".
    Returns: whether the open review shows a worktree list to scroll.
    """
    print(f"review={object.__repr__(review)} direction={direction}")
    with review._lock:
        result = bool(review.active and not review._vibe_confirm_ui and review._multiple_cli_worktrees())
        if result:
            step = WORKTREE_SCROLL_ROWS if direction == "down" else -WORKTREE_SCROLL_ROWS
            review._sidebar_offset = max(0, review._sidebar_offset + step)
            review._sidebar_scrolled_for = selection_key(review)
            review._present()
    print(result)
    return result
