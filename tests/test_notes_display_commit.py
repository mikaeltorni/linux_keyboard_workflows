"""Tests for test_notes_display: commit scenarios (moved from tests/test_notes_display.py)."""

from tests.test_notes_display_support import *  # noqa: F401,F403
from tests.test_notes_display_support import _age_column, _age_start_px, _assert_project_rows_are_left_aligned_in_order, _commit_graph_counts, _footer_line_has_intact_project, _long_note, _measure_stub, _repack_footer_for_test, _split_age_pad  # noqa: F401



def test_commit_graph_payload_round_trips():
    """The payload survives the wire; malformed input decodes to None."""
    from src.overlay.notes_display import (
        _day_counts_from_commit_graph_payload,
        commit_graph_payload,
    )

    counts = {"2026-09-07": 3, "2026-09-08": 1}
    line = commit_graph_payload(counts)
    assert line.startswith(COMMIT_GRAPH_PAYLOAD_MARKER)
    assert _day_counts_from_commit_graph_payload(line) == counts
    # Zero-count days are dropped, and an all-empty histogram is not emitted.
    assert commit_graph_payload({"2026-09-07": 0}) == ""
    assert commit_graph_payload({}) == ""
    # Not a payload, and a payload with malformed JSON.
    assert _day_counts_from_commit_graph_payload("plain row") is None
    assert (
        _day_counts_from_commit_graph_payload(COMMIT_GRAPH_PAYLOAD_MARKER + "{oops")
        is None
    )
    assert (
        _day_counts_from_commit_graph_payload(COMMIT_GRAPH_PAYLOAD_MARKER + "[1,2]")
        is None
    )




def test_commit_graph_payload_round_trips_positive_stars():
    """The graph wire carries star gains separately from regular commits."""
    from src.overlay.notes_display import (
        _activity_counts_from_commit_graph_payload,
        commit_graph_payload,
    )

    commits = {"2026-09-07": 4}
    stars = {"2026-09-07": 1}
    line = commit_graph_payload(commits, star_counts=stars)

    assert _activity_counts_from_commit_graph_payload(line) == (commits, stars, {})




def test_commit_graph_reserves_full_width_ahead_of_project_statuses():
    """Many project statuses wrap left while all 18 graph weeks remain."""
    from datetime import date

    from src.overlay.notes_display import (
        COMMIT_GRAPH_WEEKS,
        commit_graph_payload,
        format_notes_overlay_text,
    )

    projects = [
        (index, f"project-{index}", "0a141e", 50, 1, 2, 0)
        for index in range(1, 9)
    ]
    footer = format_completion_footer(projects, max_line_chars=220)
    payload = commit_graph_payload(_commit_graph_counts(date.today()))
    wrapped = format_notes_overlay_text("\n".join([payload, *footer]), 220)
    markup_lines = [notes_overlay_markup(line)[1] for line in wrapped.splitlines()]

    assert 4 <= max(line.count("background_alpha=") for line in markup_lines) <= COMMIT_GRAPH_WEEKS




def test_commit_graph_uses_available_space_through_the_right_edge():
    """A short status row does not pull the activity graph toward the left."""
    from datetime import date

    from src.overlay.notes_display import (
        commit_graph_payload,
        format_notes_overlay_text,
    )

    wrap_width = 220
    footer = format_completion_footer(
        [(1, "alpha", "0a141e", 50, 1, 2, 0)], max_line_chars=wrap_width
    )
    payload = commit_graph_payload(_commit_graph_counts(date.today()))

    wrapped = format_notes_overlay_text(
        "\n".join([payload, *footer]), wrap_width
    )
    plains = [notes_overlay_markup(line)[0] for line in wrapped.splitlines()]

    assert {len(plain) for plain in plains} == {wrap_width}




def test_commit_graph_cells_render_as_individually_colored_spans():
    """Each cell becomes its own foreground+alpha span, not one flat run."""
    import re
    from datetime import date

    from src.overlay.commit_graph import (
        COMMIT_GRID_CELL_WIDTH,
        COMMIT_GRID_LABEL_HEX,
    )
    from src.overlay.notes_display import (
        commit_graph_payload,
        format_notes_overlay_text,
    )

    footer = format_completion_footer(
        [(1, "alpha", "0a141e", 33, 1, 3, 0)], max_line_chars=400
    )
    payload = commit_graph_payload(_commit_graph_counts(date.today()))
    wrapped = format_notes_overlay_text("\n".join([payload, *footer]), 120)
    _plain, markup = notes_overlay_markup(wrapped)

    spans = re.findall(
        r'<span background="#([0-9a-f]{6})" background_alpha="(\d+)" '
        r'foreground="#([0-9a-f]{6})">([^<]*)</span>',
        markup,
    )
    assert len(spans) >= 7
    # One hue, several opacities: the gradient rides alpha (see commit_graph).
    assert len({hex_color for hex_color, _, _, _ in spans}) == 1
    assert len({alpha for _, alpha, _, _ in spans}) > 1
    # Every count uses the original ink regardless of its cell's opacity.
    assert {ink for _, _, ink, _ in spans} == {COMMIT_GRID_LABEL_HEX}
    # Busy days spell their count out *inside* the painted square; idle days
    # carry no text at all, so no block glyph rides beside a number.
    cell_texts = {text for _, _, _, text in spans}
    assert all(len(text) == COMMIT_GRID_CELL_WIDTH for text in cell_texts)
    assert not {char for text in cell_texts for char in text} - set(
        "0123456789+ "
    )
    # Still valid markup after escaping.
    ElementTree.fromstring(f"<span>{markup.splitlines()[0]}</span>")




def test_commit_graph_cells_carry_their_day_count_to_the_markup():
    """A day's commit count survives the wire token and reaches the screen."""
    from datetime import date

    from src.overlay.notes_display import _commit_graph_lines

    end = date(2026, 9, 9)
    lines = _commit_graph_lines({"2026-09-07": 4}, end_date=end)
    plain, markup = notes_overlay_markup("\n".join(lines))
    # 2026-09-07 is a Monday: row 1 of a Sunday-first grid, newest column --
    # line 2 of the rendering, which opens with the row's weekday caption.
    monday = plain.split("\n")[2]
    assert monday.startswith("Mon")
    assert monday[len("Mon"):].strip() == "4"
    # The leading blanks reserve the star field; the commit stays centred.
    assert ">     4       </span>" in markup




def test_commit_graph_stars_are_yellow_with_the_count_beside_them():
    """The star and its daily count are yellow inside the original cell."""
    from datetime import date

    from src.overlay.notes_display import STAR_TEXT_COLOR, _commit_graph_lines

    end = date(2026, 9, 9)
    lines = _commit_graph_lines(
        {"2026-09-07": 4},
        star_counts={"2026-09-07": 1, "2026-09-08": 12},
        end_date=end,
    )
    plain, markup = notes_overlay_markup("\n".join(lines))

    assert " ★1  4" in plain.splitlines()[2]
    assert " ★12" in plain.splitlines()[3]
    assert f'<span foreground="{STAR_TEXT_COLOR}">★1</span>' in markup
    assert f'<span foreground="{STAR_TEXT_COLOR}">★12</span>' in markup
    tree = ElementTree.fromstring(f"<root>{markup}</root>")
    yellow_runs = tree.findall(f'.//span[@foreground="{STAR_TEXT_COLOR}"]')
    assert {run.text for run in yellow_runs} == {"★1", "★12"}
    yellow_cells = [
        cell
        for cell in tree.iter("span")
        if cell.get("background_alpha")
        and any(child.get("foreground") == STAR_TEXT_COLOR for child in cell)
    ]
    assert len(yellow_cells) == 2
    assert all(cell.text == " " for cell in yellow_cells)




def test_commit_graph_dropped_when_no_room_beside_the_bars():
    """A narrow window keeps the footer intact instead of clipping the grid."""
    from datetime import date

    from src.overlay.notes_display import (
        commit_graph_payload,
        format_notes_overlay_text,
    )

    footer = format_completion_footer(
        [(1, "alpha", "0a141e", 33, 1, 3, 0)], max_line_chars=400
    )
    payload = commit_graph_payload(_commit_graph_counts(date.today()))
    narrow = format_notes_overlay_text("\n".join([payload, *footer]), 40)
    plain, _markup = notes_overlay_markup(narrow)
    lines = plain.split("\n")

    assert len(lines) == 1
    assert "alpha" in lines[0]
    assert len(lines[0]) <= 40




def test_commit_graph_rides_along_with_the_centered_footer_header():
    """The header branch draws the graph too, and keeps the header alone."""
    from datetime import date

    from src.overlay.commit_graph import COMMIT_GRID_LINES
    from src.overlay.notes_display import (
        COMMIT_GRAPH_GAP,
        COMMIT_GRAPH_GRID_CHARS,
        commit_graph_payload,
        format_notes_overlay_text,
    )

    footer = format_completion_footer(
        [(1, "alpha", "0a141e", 33, 1, 3, 2), (2, "beta", "282a78", 67, 2, 3, 0)],
        max_line_chars=400,
    )
    header = format_completion_footer_header(
        2, total_done=3, total_total=6, block_width=60
    )
    payload = commit_graph_payload(_commit_graph_counts(date.today()))
    # Wide enough for the bars plus the gap plus a whole grid row: the graph is
    # dropped rather than clipped when the screen cannot hold both, and this
    # test is about the header branch drawing it, not about that budget.
    bars = max(len(notes_overlay_markup(line)[0]) for line in footer)
    width = bars + COMMIT_GRAPH_GAP + COMMIT_GRAPH_GRID_CHARS
    wrapped = format_notes_overlay_text("\n".join([payload, header, *footer]), width)
    lines = wrapped.split("\n")
    plains = [notes_overlay_markup(line)[0] for line in lines]

    # Header alone on the first line, then the bars + the labelled graph.
    assert "TOTAL" in plains[0]
    assert "alpha" not in plains[0]
    assert len(lines) == 1 + COMMIT_GRID_LINES
    markups = [notes_overlay_markup(line)[1] for line in lines]
    # The grid rows carry painted day squares beside the bars.
    assert all("background_alpha=" in markup for markup in markups[2:4])




def test_commit_graph_row_payload_round_trips():
    """The per-project payload survives the wire; malformed input decodes to None."""
    from src.overlay.notes_display import (
        COMMIT_GRAPH_ROW_PAYLOAD_MARKER,
        _commit_graph_row_payload_fields,
        commit_graph_row_payload,
    )

    counts = {"2026-09-07": 3, "2026-09-08": 1}
    line = commit_graph_row_payload(counts, indent=7)
    assert line.startswith(COMMIT_GRAPH_ROW_PAYLOAD_MARKER)
    assert _commit_graph_row_payload_fields(line) == (7, counts)
    # A negative indent is clamped rather than shifting the grid off-screen.
    assert _commit_graph_row_payload_fields(
        commit_graph_row_payload(counts, indent=-4)
    ) == (0, counts)
    # Nothing to draw is not emitted at all, so the project row keeps its shape.
    assert commit_graph_row_payload({"2026-09-07": 0}, indent=7) == ""
    assert commit_graph_row_payload({}, indent=7) == ""
    # Not a payload, malformed JSON, and a payload without a counts object.
    assert _commit_graph_row_payload_fields("plain row") is None
    assert (
        _commit_graph_row_payload_fields(
            COMMIT_GRAPH_ROW_PAYLOAD_MARKER + "{oops"
        )
        is None
    )
    assert (
        _commit_graph_row_payload_fields(
            COMMIT_GRAPH_ROW_PAYLOAD_MARKER + '{"i":2}'
        )
        is None
    )




def test_commit_graph_row_payload_round_trips_positive_stars():
    from src.overlay.notes_display import (
        _commit_graph_row_activity_fields,
        commit_graph_row_payload,
    )

    line = commit_graph_row_payload(
        {"2026-09-07": 4},
        indent=7,
        star_counts={"2026-09-07": 1},
    )

    assert _commit_graph_row_activity_fields(line) == (
        7,
        {"2026-09-07": 4},
        {"2026-09-07": 1},
        {},
    )




def test_commit_graph_row_expands_indented_under_its_row():
    """A standalone payload becomes an indented labelled grid, not a footer block."""
    from datetime import date

    from src.overlay.commit_graph import COMMIT_GRID_LABEL_STRIDE, COMMIT_GRID_LINES
    from src.overlay.notes_display import (
        COMMIT_GRAPH_ROW_PAYLOAD_MARKER,
        COMMIT_GRAPH_GRID_CHARS,
        commit_graph_row_payload,
        format_notes_overlay_text,
    )

    indent = 8
    payload = commit_graph_row_payload(
        _commit_graph_counts(date.today()), indent=indent
    )
    full_width = indent + COMMIT_GRAPH_GRID_CHARS
    wrapped = format_notes_overlay_text(
        "\n".join(["  1 - Web", payload]), full_width
    )
    lines = wrapped.split("\n")

    # The owning row plus exactly one grid's worth of rows.
    assert len(lines) == 1 + COMMIT_GRID_LINES
    assert "Web" in lines[0]
    # The payload line itself never renders as text.
    assert all(COMMIT_GRAPH_ROW_PAYLOAD_MARKER not in line for line in lines)
    plains = [notes_overlay_markup(line)[0] for line in lines[1:]]
    for plain in plains:
        assert plain.startswith(" " * indent)
        assert len(plain) == indent + COMMIT_GRAPH_GRID_CHARS
        assert len(plain) <= full_width
    # Cells are painted squares, so the plain text carries only the counts --
    # but the busy days in the fixture must still spell theirs out.
    assert any(char.isdigit() for plain in plains for char in plain)
    # Past days are painted even when idle, so every row draws squares, and a
    # row whose newest day already happened starts right at the indent -- only
    # the not-yet-happened days at the top of this week stay unpainted.
    # The week-number header is plain text; every weekday row paints squares,
    # and they start after the indent and the weekday caption column.
    markups = [notes_overlay_markup(line)[1] for line in lines[2:]]
    assert "<span" not in notes_overlay_markup(lines[1])[1]
    assert all("<span" in markup for markup in markups)
    assert any(
        markup.index("<span") == indent + COMMIT_GRID_LABEL_STRIDE
        for markup in markups
    )




def test_commit_graph_row_cells_are_individually_colored_spans():
    """The per-project grid reuses the footer graph's one-span-per-cell transport."""
    import re
    from datetime import date

    from src.overlay.commit_graph import COMMIT_GRAPH_BASE_HEX
    from src.overlay.notes_display import (
        commit_graph_row_payload,
        format_notes_overlay_text,
    )

    payload = commit_graph_row_payload(
        _commit_graph_counts(date.today()), indent=4
    )
    wrapped = format_notes_overlay_text(payload, 120)
    _plain, markup = notes_overlay_markup(wrapped)

    spans = re.findall(
        r'<span background="#([0-9a-f]{6})" background_alpha="(\d+)" ', markup
    )
    assert spans, markup
    # One hue, several opacities: the same alpha gradient the footer graph uses.
    assert {hex_color for hex_color, _alpha in spans} == {COMMIT_GRAPH_BASE_HEX}
    assert len({alpha for _hex_color, alpha in spans}) > 1




def test_commit_graph_row_shrinks_before_it_is_dropped():
    """A narrow screen loses the oldest weeks, and only then the whole graph."""
    from datetime import date

    from src.overlay.commit_graph import COMMIT_GRID_LINES
    from src.overlay.notes_display import (
        COMMIT_GRAPH_GRID_CHARS,
        COMMIT_GRAPH_MIN_WEEKS,
        COMMIT_GRID_CELL_STRIDE,
        commit_graph_row_payload,
        format_notes_overlay_text,
    )

    indent = 8
    payload = commit_graph_row_payload(
        _commit_graph_counts(date.today()), indent=indent
    )
    # One column short of the full window: the graph stays, one week narrower.
    wrapped = format_notes_overlay_text(
        "\n".join(["  1 - Web", payload]), indent + COMMIT_GRAPH_GRID_CHARS - 1
    )
    lines = wrapped.split("\n")
    assert len(lines) == 1 + COMMIT_GRID_LINES
    narrowed = max(
        len(notes_overlay_markup(line)[0]) for line in lines[1:]
    )
    # Still a whole grid, just shorter than the widest one by one cell stride.
    assert narrowed < len(notes_overlay_markup(payload)[0])
    # Exactly wide enough: the full window comes back.
    fitted = format_notes_overlay_text(
        "\n".join(["  1 - Web", payload]), indent + COMMIT_GRAPH_GRID_CHARS
    )
    assert len(fitted.split("\n")) == 1 + COMMIT_GRID_LINES
    # Below the minimum week count there is nothing worth drawing.
    floor_width = indent + COMMIT_GRAPH_MIN_WEEKS * COMMIT_GRID_CELL_STRIDE
    starved = format_notes_overlay_text(
        "\n".join(["  1 - Web", payload]), floor_width - COMMIT_GRID_CELL_STRIDE
    )
    assert starved.split("\n") == [notes_overlay_markup("  1 - Web")[0]]




def test_commit_graph_lines_label_both_axes():
    """The rendering opens with week numbers and every row with its weekday."""
    from datetime import date

    from src.overlay.commit_graph import (
        COMMIT_GRID_LABEL_STRIDE,
        COMMIT_GRID_LINES,
        COMMIT_GRID_WEEKDAY_LABELS,
    )
    from src.overlay.notes_display import (
        COMMIT_GRAPH_GRID_CHARS,
        COMMIT_GRAPH_WEEKS,
        _commit_graph_lines,
    )

    end = date(2026, 9, 9)
    lines = _commit_graph_lines({"2026-09-07": 4}, end_date=end)
    plains = [notes_overlay_markup(line)[0] for line in lines]

    assert len(plains) == COMMIT_GRID_LINES
    # Every line is exactly one grid wide, captions included.
    assert {len(plain) for plain in plains} == {COMMIT_GRAPH_GRID_CHARS}
    # Header: no caption of its own, one week number per column, newest first.
    header = plains[0]
    assert header[:COMMIT_GRID_LABEL_STRIDE].strip() == ""
    weeks = header.split()
    assert len(weeks) == COMMIT_GRAPH_WEEKS
    assert weeks[0] == "37"
    assert [int(week) for week in weeks] == sorted(
        (int(week) for week in weeks), reverse=True
    )
    # Rows: Sunday at the top through Saturday at the bottom.
    assert [plain[:COMMIT_GRID_LABEL_STRIDE].strip() for plain in plains[1:]] == list(
        COMMIT_GRID_WEEKDAY_LABELS
    )
    # The captions are plain text, not painted cells: no cell token rides in
    # the caption column, so nothing is drawn as an eighth day.
    from src.overlay.notes_display import COMMIT_CELL_MARKER

    assert COMMIT_CELL_MARKER not in lines[0]
    assert all(
        line.index(COMMIT_CELL_MARKER) >= COMMIT_GRID_LABEL_STRIDE
        for line in lines[1:]
    )
