"""Tests for test_notes_display: format scenarios (moved from tests/test_notes_display.py)."""

from tests.test_notes_display_support import *  # noqa: F401,F403
from tests.test_notes_display_support import _age_column, _age_start_px, _assert_project_rows_are_left_aligned_in_order, _commit_graph_counts, _footer_line_has_intact_project, _long_note, _measure_stub, _repack_footer_for_test, _split_age_pad  # noqa: F401



def test_format_passes_through_plain_command_overlay():
    raw = "abc def"
    assert format_notes_overlay_text(raw, WRAP) == "abc def"




def test_format_wraps_plain_overflow_without_notes_markers():
    raw = "abcdefghijklmnop"
    assert format_notes_overlay_text(raw, 8) == "abcdefgh\nijklmnop"




def test_format_empty_and_invalid_wrap_returns_raw():
    assert format_notes_overlay_text("", WRAP) == ""
    assert format_notes_overlay_text("▶ hi", 0) == "▶ hi"




def test_format_progress_bar_fills_to_percent():
    assert format_progress_bar(0, width=12) == "░" * 12
    assert format_progress_bar(100, width=12) == "█" * 12
    # 50% of a 12-wide bar is 6 filled cells.
    assert format_progress_bar(50, width=12) == "█" * 6 + "░" * 6




def test_format_progress_bar_clamps_out_of_range():
    assert format_progress_bar(-20, width=12) == "░" * 12
    assert format_progress_bar(200, width=12) == "█" * 12




def test_format_completion_footer_wraps_when_out_of_room():
    projects = [
        (1, "alpha", "0a141e", 33, 1, 3),
        (2, "beta", "282a78", 67, 2, 3),
    ]
    # A tight cap forces each project onto its own row while keeping gauges intact.
    lines = format_completion_footer(projects, max_line_chars=45)
    assert len(lines) >= 2
    assert "1 - " in lines[0] and "33% 1/3" in lines[0]
    assert "2 - " in lines[1] and "67% 2/3" in lines[1]
    for line in lines:
        assert len(line) <= 45




def test_format_completion_footer_single_row_when_wide():
    projects = [
        (1, "alpha", "0a141e", 33, 1, 3),
        (2, "beta", "282a78", 67, 2, 3),
    ]
    lines = format_completion_footer(projects, max_line_chars=400)
    assert len(lines) == 1
    assert "33% 1/3" in lines[0] and "67% 2/3" in lines[0]




def test_format_completion_footer_empty_without_projects():
    assert format_completion_footer([]) == []




def test_format_completion_footer_omits_hollow_gauge_for_empty_projects():
    """Projects with no tagged notes keep their name but not a 0% 0/0 bar.

    Hollow gauges used to pad the packed footer between real completion strips
    (reusing format_completion_text even when total was zero).
    """
    lines = format_completion_footer(
        [
            (1, "alpha", "aabbcc", 50, 1, 2),
            (2, "plain", "112233", 0, 0, 0),
            (3, "beta", "ddeeff", 100, 3, 3),
        ]
    )
    assert len(lines) == 1
    row = lines[0]
    assert "1 - alpha" in row and "50% 1/2" in row
    assert "3 - beta" in row and "100% 3/3" in row
    assert "2 - plain" in row
    assert "0% 0/0" not in row
    # Real gauges still use the block characters; plain must not carry them
    # immediately after its name.
    plain_at = row.index("2 - plain")
    alpha_at = row.index("1 - alpha")
    beta_at = row.index("3 - beta")
    plain_segment = row[plain_at:beta_at] if plain_at < beta_at else row[plain_at:]
    assert "█" not in plain_segment and "░" not in plain_segment
    assert alpha_at < plain_at < beta_at or alpha_at < beta_at  # packing order




def test_format_completion_footer_includes_slot_digit_before_name():
    lines = format_completion_footer([(3, "gamma", "aabbcc", 50, 1, 2)])
    assert len(lines) == 1
    assert "3 - gamma" in lines[0]




def test_format_unpushed_suffix_positive_only():
    # A positive count is wrapped in the red-foreground run markers; the
    # leading space stays outside so plain text keeps the gap before ``(``.
    assert format_unpushed_suffix(3) == f" {RED_FG_MARKER}(3){RED_FG_END}"
    assert format_unpushed_suffix(1) == f" {RED_FG_MARKER}(1){RED_FG_END}"
    assert format_unpushed_suffix(0) == ""
    assert format_unpushed_suffix(None) == ""
    assert format_unpushed_suffix(-1) == ""




def test_format_commit_age_suffix_marks_last_commit_age():
    """A usable age becomes a muted clock run; unusable input renders nothing."""
    from src.overlay.notes_display import (
        COMMIT_AGE_FG_END,
        COMMIT_AGE_FG_MARKER,
        COMMIT_AGE_GLYPH,
    )

    assert format_commit_age_suffix(7200) == (
        f" {COMMIT_AGE_FG_MARKER}{COMMIT_AGE_GLYPH}2h{COMMIT_AGE_FG_END}"
    )
    # Clock skew between machines sharing a repo clamps to "just now".
    assert "0s" in format_commit_age_suffix(-5)
    assert format_commit_age_suffix(None) == ""
    assert format_commit_age_suffix("nope") == ""




def test_format_completion_footer_appends_commit_age():
    """The 9th row element renders the age marker after the unpushed count."""
    from src.overlay.notes_display import COMMIT_AGE_GLYPH

    row = (1, "alpha", "aabbcc", 50, 1, 2, 2, "", 3600.0)
    line = format_completion_footer([row], max_line_chars=400)[0]
    assert f"{COMMIT_AGE_GLYPH}1h" in line
    assert line.index("(2)") < line.index(COMMIT_AGE_GLYPH)
    # Rows without the element keep their historical shape.
    legacy = format_completion_footer([row[:8]], max_line_chars=400)[0]
    assert COMMIT_AGE_GLYPH not in legacy




def test_format_completion_footer_puts_diff_stat_before_the_gauge():
    """The 10th/11th elements render between the project name and the bar."""
    from src.overlay.notes_display import COMMIT_AGE_GLYPH

    row = (1, "alpha", "aabbcc", 50, 1, 2, 2, "", 3600.0, 60, 24)
    line = format_completion_footer([row], max_line_chars=400)[0]
    assert "+60" in line and "-24" in line
    # Ordering: name, diff size, gauge, unpushed count, then age.
    assert line.index("alpha") < line.index("+60") < line.index("-24")
    assert line.index("-24") < line.index("(2)") < line.index(COMMIT_AGE_GLYPH)
    # A clean checkout and a row without the elements both stay unchanged.
    clean = format_completion_footer([row[:9] + (0, 0)], max_line_chars=400)[0]
    assert "+0" not in clean
    assert clean == format_completion_footer([row[:9]], max_line_chars=400)[0]




def test_format_visibility_indicator_labels_and_distinct_colors():
    """Private/public/unknown use distinct FG markers; plain text keeps labels."""
    private = format_visibility_indicator("private")
    public = format_visibility_indicator("public")
    unknown = format_visibility_indicator("unknown")
    assert "[private]" in private
    assert "[public]" in public
    assert "[unknown]" in unknown
    assert private.startswith(" ")
    assert public.startswith(" ")
    assert PRIVATE_VIS_FG_MARKER in private and PRIVATE_VIS_FG_END in private
    assert PUBLIC_VIS_FG_MARKER in public and PUBLIC_VIS_FG_END in public
    assert UNKNOWN_VIS_FG_MARKER in unknown and UNKNOWN_VIS_FG_END in unknown
    # Distinct markers so private vs public cannot share a color encoding.
    assert PRIVATE_VIS_FG_MARKER != PUBLIC_VIS_FG_MARKER
    assert PRIVATE_VIS_TEXT_COLOR != PUBLIC_VIS_TEXT_COLOR
    assert PRIVATE_VIS_TEXT_COLOR != UNKNOWN_VIS_TEXT_COLOR
    assert PUBLIC_VIS_TEXT_COLOR != UNKNOWN_VIS_TEXT_COLOR
    assert format_visibility_indicator(None) == ""
    assert format_visibility_indicator("") == ""
    assert format_visibility_indicator("INTERNAL") == ""




def test_format_completion_footer_appends_unpushed_when_positive():
    lines = format_completion_footer(
        [(1, "alpha", "0a141e", 33, 1, 3, 3)],
        max_line_chars=400,
    )
    assert len(lines) == 1
    # The visible gauge + counter reads ``33% 1/3 (3)`` once the red markers
    # are stripped, and the counters arrive red-wrapped at the GTK boundary.
    assert f"33% 1/3 {RED_FG_MARKER}(3){RED_FG_END}" in lines[0]
    assert lines[0].endswith(f"{RED_FG_MARKER}(3){RED_FG_END}")
    assert "1 - alpha" in lines[0]




def test_format_completion_footer_omits_unpushed_when_zero_or_missing():
    zero = format_completion_footer(
        [(1, "alpha", "0a141e", 33, 1, 3, 0)],
        max_line_chars=400,
    )
    missing = format_completion_footer(
        [(1, "alpha", "0a141e", 33, 1, 3, None)],
        max_line_chars=400,
    )
    legacy = format_completion_footer(
        [(1, "alpha", "0a141e", 33, 1, 3)],
        max_line_chars=400,
    )
    for lines in (zero, missing, legacy):
        assert len(lines) == 1
        assert "33% 1/3" in lines[0]
        assert "(" not in lines[0].split("33% 1/3", 1)[1]
        # No red markers when there is no positive count to render.
        assert RED_FG_MARKER not in lines[0]




def test_format_completion_footer_unpushed_preserves_multi_project_packing():
    projects = [
        (1, "alpha", "0a141e", 33, 1, 3, 2),
        (2, "beta", "282a78", 67, 2, 3, 0),
        (3, "gamma", "a1b2c3", 50, 1, 2, None),
    ]
    lines = format_completion_footer(projects, max_line_chars=400)
    assert len(lines) == 1
    assert f"33% 1/3 {RED_FG_MARKER}(2){RED_FG_END}" in lines[0]
    assert "67% 2/3" in lines[0]
    assert "50% 1/2" in lines[0]
    # beta (0) and gamma (None) must not grow a trailing bracket marker.
    assert "67% 2/3 (" not in lines[0]
    assert "50% 1/2 (" not in lines[0]




def test_format_completion_footer_header_centers_red_counter_within_block_width():
    """Verify the completion footer status.

    Parameters: none.
    Returns: None.
    """
    print(f"parameters=none")
    # Block wider than the header: header is padded so its midpoint lands on
    # the block's midpoint (leading pad only, no trailing spaces).
    line = format_completion_footer_header(
        5, total_done=4, total_total=10, block_width=120
    )
    assert line is not None
    # Carries the completion-footer-header marker so the overlay formatter
    # passes it through unwrapped.
    assert line.startswith(COMPLETION_FOOTER_HEADER_MARKER)
    body = line[len(COMPLETION_FOOTER_HEADER_MARKER) :]
    # The red counter (no brackets) and the TOTAL progress ride on one line.
    assert f"{RED_FG_MARKER}unpushed 5 | 0{RED_FG_END}" in body
    assert "unpushed 5 | 0" in body
    assert "(" not in body
    assert "TOTAL " in body
    assert "40% 4/10" in body
    assert body.startswith(" ")
    assert not body.endswith(" ")
    # The visible content's midpoint equals the block's midpoint: leading pad
    # plus half the rendered run (excluding the 2 non-printing red markers)
    # lands at block_width/2.
    visible = body.lstrip()
    pad = len(body) - len(visible)
    rendered = len(visible) - 2  # subtract RED_FG_MARKER + RED_FG_END
    assert pad + rendered // 2 == 120 // 2
    print(None)




def test_format_completion_footer_header_shows_total_progress_with_zero_unpushed():
    """Verify the completion footer status.

    Parameters: none.
    Returns: None.
    """
    print(f"parameters=none")
    # With no unpushed commits the red counter is omitted but the TOTAL
    # progress bar still shows, centered within the bars-block width.
    line = format_completion_footer_header(
        0, total_done=4, total_total=10, block_width=80
    )
    assert line is not None
    assert line.startswith(COMPLETION_FOOTER_HEADER_MARKER)
    body = line[len(COMPLETION_FOOTER_HEADER_MARKER) :]
    # No red counter / no brackets.
    assert RED_FG_MARKER not in body
    assert "unpushed" not in body
    assert "(" not in body
    # TOTAL progress still present and centered.
    assert "TOTAL " in body
    assert "40% 4/10" in body
    assert body.startswith(" ")
    assert not body.endswith(" ")
    print(None)




def test_format_completion_footer_header_left_aligned_when_wider_than_block():
    """Verify the completion footer status.

    Parameters: none.
    Returns: None.
    """
    print(f"parameters=none")
    # Header wider than the bars block: no padding, starts at the left edge.
    line = format_completion_footer_header(
        5, total_done=4, total_total=10, block_width=10
    )
    assert line is not None
    body = line[len(COMPLETION_FOOTER_HEADER_MARKER) :]
    assert not body.startswith(" ")
    assert "unpushed 5 | 0" in body
    print(None)




def test_format_completion_footer_header_omitted_when_block_too_narrow():
    assert (
        format_completion_footer_header(
            3, total_done=1, total_total=4, block_width=0
        )
        is None
    )




def test_format_completion_footer_header_has_no_retired_um_surface():
    parameters = signature(format_completion_footer_header).parameters
    assert "worktree_total" not in parameters
    assert "unmerged_total" not in parameters
    assert "merged_total" not in parameters
    line = format_completion_footer_header(
        3, total_done=4, total_total=10, block_width=160
    )
    assert line is not None
    plain, markup = notes_overlay_markup(line)
    assert "WORKTREES" not in plain
    assert "UM" not in plain
    assert "MERGED" not in plain
    assert "WORKTREES" not in markup
    assert "UM" not in markup
    assert "MERGED" not in markup




def test_format_completion_footer_header_midpoint_exact_without_retired_status():
    # Centering still lands the visible midpoint on block_width // 2 when the
    # unpushed counter is present (markers are non-printing).
    for bw in [80, 120, 160, 200, 400]:
        for unpushed in (0, 3):
            line = format_completion_footer_header(
                unpushed,
                total_done=4,
                total_total=10,
                block_width=bw,
            )
            assert line is not None
            plain, _ = notes_overlay_markup(line)
            pad = len(plain) - len(plain.lstrip())
            visible = len(plain.lstrip())
            assert pad + visible // 2 == bw // 2, (
                f"bw={bw} up={unpushed}"
            )




def test_format_completion_footer_header_red_counter_renders_red_in_markup():
    """Verify the completion footer status.

    Parameters: none.
    Returns: None.
    """
    print(f"parameters=none")
    line = format_completion_footer_header(
        3, total_done=1, total_total=4, block_width=120
    )
    assert line is not None

    plain, markup = notes_overlay_markup(line)

    # The header marker is stripped in plain text and markup.
    assert COMPLETION_FOOTER_HEADER_MARKER not in plain
    assert COMPLETION_FOOTER_HEADER_MARKER not in markup
    # Plain text exposes the counter without brackets or private markers.
    assert "unpushed 3 | 0" in plain
    assert RED_FG_MARKER not in plain
    assert RED_FG_END not in plain
    assert "(" not in plain
    # Markup wraps the counter (but not the progress) in a red Pango span.
    assert RED_FG_MARKER not in markup
    assert RED_FG_END not in markup
    assert (
        f'<span foreground="{UNPUSHED_TEXT_COLOR}">unpushed 3 | 0</span>'
        in markup
    )
    # The TOTAL progress stays outside the red span.
    assert "TOTAL " in markup
    assert "25% 1/4" in markup
    print(None)




def test_format_completion_footer_header_total_only_renders_without_red_span():
    """Verify the completion footer status.

    Parameters: none.
    Returns: None.
    """
    print(f"parameters=none")
    # Zero unpushed: no red span at all, just the TOTAL progress.
    line = format_completion_footer_header(
        0, total_done=2, total_total=8, block_width=80
    )
    assert line is not None

    plain, markup = notes_overlay_markup(line)

    assert COMPLETION_FOOTER_HEADER_MARKER not in plain
    assert COMPLETION_FOOTER_HEADER_MARKER not in markup
    assert "unpushed" not in plain
    assert UNPUSHED_TEXT_COLOR not in markup
    assert "TOTAL " in plain
    assert "25% 2/8" in plain
    assert "TOTAL " in markup
    assert "25% 2/8" in markup
    print(None)




def test_format_completion_footer_header_stays_on_own_line_through_formatter():
    """The header line is not re-packed with bar rows by the overlay formatter.

    The header must stay on its own line — the bar rows go on the line(s)
    below it, never dragged up onto the header's line.
    """
    from src.overlay.notes_display import format_notes_overlay_text

    footer = format_completion_footer(
        [(1, "alpha", "0a141e", 33, 1, 3, 2), (2, "beta", "282a78", 67, 2, 3, 0)],
        max_line_chars=400,
    )
    header = format_completion_footer_header(
        2, total_done=3, total_total=6, block_width=80
    )
    combined = "\n".join([header, *footer])

    wrapped = format_notes_overlay_text(combined, 80)

    lines = wrapped.split("\n")
    # The first line is the header alone; the bar rows follow on their own
    # line(s). No bar content (project name / gauge) on the header line.
    first_plain, _ = notes_overlay_markup(lines[0])
    assert "TOTAL" in first_plain
    assert "alpha" not in first_plain
    assert "beta" not in first_plain
    assert "█" not in first_plain or "TOTAL" in first_plain  # gauge in TOTAL ok
    # The bar rows are on subsequent lines.
    bar_lines = lines[1:]
    assert any("alpha" in notes_overlay_markup(l)[0] for l in bar_lines)
    assert any("beta" in notes_overlay_markup(l)[0] for l in bar_lines)




def test_format_completion_footer_header_midpoint_exact_for_even_and_odd_widths():
    """The header content midpoint lands exactly on block_width // 2."""
    for bw in [80, 100, 120, 200, 400]:
        for unpushed in (0, 3):
            line = format_completion_footer_header(
                unpushed, total_done=4, total_total=10, block_width=bw
            )
            assert line is not None
            plain, _ = notes_overlay_markup(line)
            pad = len(plain) - len(plain.lstrip())
            visible = len(plain.lstrip())
            assert pad + visible // 2 == bw // 2, (
                f"bw={bw} unpushed={unpushed}: mid={pad + visible // 2} target={bw // 2}"
            )




def test_format_completion_footer_keeps_long_single_project_on_one_row():
    name = "NEWLINE icon project name here"
    projects = [(8, name, "0a141e", 50, 1, 2)]
    lines = format_completion_footer(projects, max_line_chars=40)
    assert len(lines) == 1
    assert _footer_line_has_intact_project(
        lines[0], slot=8, name=name, percent=50, done=1, total=2
    )
    assert "…" not in lines[0]




def test_format_completion_footer_packs_whole_projects_not_partial_segments():
    projects = [
        (1, "alpha", "0a141e", 33, 1, 3),
        (2, "beta", "282a78", 67, 2, 3),
        (8, "NEWLINE icon project name here", "1122ff", 50, 1, 2),
    ]
    lines = format_completion_footer(projects, max_line_chars=70)
    assert len(lines) >= 2
    joined = "\n".join(lines)
    for slot, name, percent, done, total in (
        (1, "alpha", 33, 1, 3),
        (2, "beta", 67, 2, 3),
        (8, "NEWLINE icon project name here", 50, 1, 2),
    ):
        assert any(
            _footer_line_has_intact_project(
                line, slot=slot, name=name, percent=percent, done=done, total=total
            )
            for line in lines
        ), joined
    for line in lines:
        assert "…" not in line




def test_format_completion_footer_packed_rows_respect_budget_when_segments_fit():
    projects = [
        (1, "alpha", "0a141e", 33, 1, 3),
        (2, "beta", "282a78", 67, 2, 3),
    ]
    budget = 80
    lines = format_completion_footer(projects, max_line_chars=budget)
    assert len(lines) == 1
    assert len(lines[0]) <= budget
    assert "alpha" in lines[0] and "beta" in lines[0]




def test_format_age_pad_round_trips_through_the_pad_marker():
    """The padding run carries whole cells plus a residual pixel correction."""
    # No correction needed: stay on plain spaces so nothing has to be parsed.
    assert format_age_pad(3, 0) == "   "
    assert format_age_pad(0, 7) == ""
    padded = "row" + format_age_pad(4, -3) + "tail"
    assert padded.startswith("row" + AGE_PAD_MARKER)
    assert AGE_PAD_END in padded
    head, tail, spaces, extra_px = _split_age_pad(padded)
    assert (head, tail, spaces, extra_px) == ("row", "tail", 4, -3)
    # A row without a run is returned untouched, flagged by ``spaces == -1``.
    assert _split_age_pad("plain row") == ("plain row", "", -1, 0)




def test_format_dirty_worktree_tag_renders_green_bracketed_count():
    """Two or more dirty checkouts render a green ``[N]`` with a leading space."""
    from src.overlay.notes_display import (
        DIFF_ADD_FG_END,
        DIFF_ADD_FG_MARKER,
        format_dirty_worktree_tag,
    )

    assert format_dirty_worktree_tag(5) == f" {DIFF_ADD_FG_MARKER}[5]{DIFF_ADD_FG_END}"




def test_format_dirty_worktree_tag_hides_trivial_and_missing_counts():
    """One checkout (the ordinary case), zero, and None all render nothing."""
    from src.overlay.notes_display import format_dirty_worktree_tag

    assert format_dirty_worktree_tag(1) == ""
    assert format_dirty_worktree_tag(0) == ""
    assert format_dirty_worktree_tag(None) == ""
    assert format_dirty_worktree_tag("x") == ""




def test_format_completion_footer_header_public_suffix_rides_red_run():
    """Verify the completion footer status.

    Parameters: none.
    Returns: None.
    """
    print(f"parameters=none")
    # Public and off-main counts sit beside the unpushed total.
    line = format_completion_footer_header(
        4, total_done=4, total_total=10, block_width=180,
        public_unpushed_total=2, off_main_total=3,
    )
    assert line is not None
    body = line[len(COMPLETION_FOOTER_HEADER_MARKER) :]
    assert f"{RED_FG_MARKER}unpushed 4 | 2 off main: 3{RED_FG_END}" in body
    print(None)




def test_format_completion_footer_header_shows_off_main_without_unpushed():
    """Verify the completion footer status.

    Parameters: none.
    Returns: None.
    """
    print(f"parameters=none")
    line = format_completion_footer_header(
        0, total_done=0, total_total=0, block_width=80, off_main_total=3
    )
    assert line is not None
    body = line[len(COMPLETION_FOOTER_HEADER_MARKER):]
    assert f"{RED_FG_MARKER}OFF MAIN/MASTER: 3{RED_FG_END}" in body
    assert "unpushed" not in body
    print(None)




def test_format_completion_footer_header_public_suffix_omitted_when_zero():
    """Verify the completion footer status.

    Parameters: none.
    Returns: None.
    """
    print(f"parameters=none")
    # No public commits ready to push: no pub: suffix at all.
    line = format_completion_footer_header(
        4, total_done=4, total_total=10, block_width=160, public_unpushed_total=0
    )
    assert line is not None
    body = line[len(COMPLETION_FOOTER_HEADER_MARKER) :]
    assert f"{RED_FG_MARKER}unpushed 4 | 0{RED_FG_END}" in body
    assert "pub:" not in body
    print(None)




def test_format_completion_footer_header_public_only():
    """Show public commits when the private count is zero.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    line = format_completion_footer_header(
        0, total_done=4, total_total=10, block_width=160, public_unpushed_total=3
    )
    assert line is not None
    assert "unpushed 0 | 3" in line
    print(None)




def test_format_completion_footer_draws_commit_graph_to_the_right():
    """The grid is expanded helper-side into the space beside the bars."""
    from datetime import date

    from src.overlay.commit_graph import COMMIT_GRID_LINES
    from src.overlay.notes_display import (
        COMMIT_GRAPH_GAP,
        COMMIT_GRAPH_GRID_CHARS,
        commit_graph_payload,
        format_notes_overlay_text,
    )

    footer = format_completion_footer(
        [(1, "alpha", "0a141e", 33, 1, 3, 0)], max_line_chars=400
    )
    payload = commit_graph_payload(_commit_graph_counts(date.today()))
    wrapped = format_notes_overlay_text("\n".join([payload, *footer]), 120)
    lines = wrapped.split("\n")

    # One bar row in, a whole labelled graph out: it is taller than the footer.
    assert len(lines) == COMMIT_GRID_LINES
    plains = [notes_overlay_markup(line)[0] for line in lines]
    # The payload line itself never renders as text.
    assert all(COMMIT_GRAPH_PAYLOAD_MARKER not in line for line in lines)
    # Every row ends with the grid, all rows the same width, none over budget.
    assert {len(plain) for plain in plains} == {len(plains[0])}
    assert len(plains[0]) <= 120
    # Cells are painted squares, so the grid shows up in the markup (one
    # background span per day) rather than as block glyphs in the plain text.
    markups = [notes_overlay_markup(line)[1] for line in lines]
    # Line 0 is the week-number header (plain text); the day rows are painted.
    assert all("background_alpha=" in markup for markup in markups[1:4])
    # The bars keep column 0 and the graph sits a gap to their right.
    assert "alpha" in plains[0]
    assert plains[1].startswith(" " * COMMIT_GRAPH_GAP)
