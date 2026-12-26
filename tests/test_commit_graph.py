"""Checks how the activity graph fits the notes overlay."""

from __future__ import annotations

from datetime import date

from src.overlay.commit_graph import (
    COMMIT_GRID_CELL_STRIDE,
    COMMIT_GRID_CELL_WIDTH,
    COMMIT_GRID_LABEL_STRIDE,
    COMMIT_GRID_LINES,
)


def test_commit_graph_weeks_for_shrinks_with_the_available_width():
    """The week count follows the budget instead of collapsing to nothing."""
    from src.overlay.notes_display import (
        COMMIT_GRAPH_GRID_CHARS,
        COMMIT_GRAPH_MIN_WEEKS,
        COMMIT_GRAPH_WEEKS,
        COMMIT_GRID_CELL_STRIDE,
        commit_graph_weeks_for,
    )

    assert COMMIT_GRAPH_WEEKS == 12

    # The advertised width buys the whole window, and no more.
    assert commit_graph_weeks_for(COMMIT_GRAPH_GRID_CHARS) == COMMIT_GRAPH_WEEKS
    assert commit_graph_weeks_for(COMMIT_GRAPH_GRID_CHARS + 50) == COMMIT_GRAPH_WEEKS
    # One cell less of room costs exactly one week column.
    assert (
        commit_graph_weeks_for(COMMIT_GRAPH_GRID_CHARS - COMMIT_GRID_CELL_STRIDE)
        == COMMIT_GRAPH_WEEKS - 1
    )
    # Monotonic on the way down, never wider than asked for.
    counts = [commit_graph_weeks_for(w) for w in range(COMMIT_GRAPH_GRID_CHARS + 1)]
    assert counts == sorted(counts)
    # A stub narrower than the floor is not worth the room it steals.
    assert commit_graph_weeks_for(0) == 0
    assert commit_graph_weeks_for(-20) == 0
    smallest = min(w for w, n in enumerate(counts) if n)
    assert counts[smallest] >= COMMIT_GRAPH_MIN_WEEKS


def test_drawn_graph_has_the_size_that_the_layout_reserves():
    """The native graph and the Python layout must agree on every width.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.overlay.notes_display import _commit_graph_lines, notes_overlay_markup

    end = date(2026, 9, 9)
    lines = _commit_graph_lines(
        {"2026-09-07": 5}, star_counts={"2026-09-08": 100}, token_counts={"2026-09-06": 6_700_000},
        end_date=end, weeks=3,
    )
    plain = notes_overlay_markup("\n".join(lines))[0].split("\n")
    assert len(plain) == COMMIT_GRID_LINES
    width = COMMIT_GRID_LABEL_STRIDE + 2 * COMMIT_GRID_CELL_STRIDE + COMMIT_GRID_CELL_WIDTH
    assert {len(line.ljust(width)) for line in plain} == {width}
    assert "6.7M" in plain[1] and " 5 " in plain[2] and "★+" in plain[3]
    assert _commit_graph_lines({"2026-09-07": 5}, end_date=end, weeks=0) == []
    print(None)
