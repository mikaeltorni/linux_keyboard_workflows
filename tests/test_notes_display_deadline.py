"""Tests for test_notes_display: deadline scenarios (moved from tests/test_notes_display.py)."""

from tests.test_notes_display_support import *  # noqa: F401,F403
from tests.test_notes_display_support import _age_column, _age_start_px, _assert_project_rows_are_left_aligned_in_order, _commit_graph_counts, _footer_line_has_intact_project, _long_note, _measure_stub, _repack_footer_for_test, _split_age_pad  # noqa: F401



def test_deadline_background_hex_ramps_green_to_red_within_the_window():
    window = DEADLINE_GRADIENT_WINDOW_SECONDS

    # Far edge of the window is green (high green channel, low red channel),
    # the deadline itself is red (high red channel, low green channel), and the
    # midpoint is yellow (both channels high) — a green→yellow→red ramp.
    green = deadline_background_hex(window - 1)
    yellow = deadline_background_hex(window // 2)
    red = deadline_background_hex(0)

    assert green is not None and yellow is not None and red is not None
    green_r, green_g = int(green[0:2], 16), int(green[2:4], 16)
    red_r, red_g = int(red[0:2], 16), int(red[2:4], 16)
    yellow_r, yellow_g = int(yellow[0:2], 16), int(yellow[2:4], 16)
    assert green_g > green_r  # green dominates a full day out
    assert red_r > red_g  # red dominates at the deadline
    assert yellow_r > 0x80 and yellow_g > 0x80  # both high at the midpoint




def test_deadline_background_hex_none_outside_window_and_red_when_overdue():
    # No wash for undated notes or deadlines beyond the look-ahead window.
    assert deadline_background_hex(None) is None
    assert deadline_background_hex(DEADLINE_GRADIENT_WINDOW_SECONDS) is None
    assert deadline_background_hex(DEADLINE_GRADIENT_WINDOW_SECONDS + 3600) is None

    # An overdue note (negative remaining) stays pinned at the same red as the
    # deadline instant, never wrapping back toward green.
    assert deadline_background_hex(-3600) == deadline_background_hex(0)




def test_deadline_bg_marker_wraps_row_in_low_opacity_wash():
    bg_hex = deadline_background_hex(DEADLINE_GRADIENT_WINDOW_SECONDS // 2)
    marked = f"{DEADLINE_BG_ROW_MARKER}{bg_hex}  🔔 10:00 — ship <it>"

    plain, markup = notes_overlay_markup(format_notes_overlay_text(marked, 80))

    assert plain == "  🔔 10:00 — ship <it>"
    assert DEADLINE_BG_ROW_MARKER not in markup
    assert bg_hex not in plain
    assert (
        f'<span background="#{bg_hex}" background_alpha="{DEADLINE_BG_ALPHA}">'
    ) in markup
    # Text stays light (no red foreground span) so it reads over the wash.
    assert "#ff4d4d" not in markup
    assert "ship &lt;it&gt;" in markup




def test_deadline_wash_covers_every_wrapped_line_of_expanded_note():
    """Expanded long deadline rows must paint the green→red wash on every line.

    The deadline-background marker + hex rides only on the first input row;
    after wrap, each display continuation must re-carry the same marker so
    ``notes_overlay_markup`` applies ``background="#<hex>"`` on every line —
    not just the first.
    """
    bg_hex = deadline_background_hex(DEADLINE_GRADIENT_WINDOW_SECONDS // 4)
    assert bg_hex is not None
    long = "deadline-wrap-token " * 12
    marked = f"{DEADLINE_BG_ROW_MARKER}{bg_hex}▶⤷ {long}"

    formatted = format_notes_overlay_text(marked, 18)
    plain, markup = notes_overlay_markup(formatted)
    lines = plain.splitlines()

    assert len(lines) > 1
    assert lines[0].startswith("▶ ")
    assert any(line.startswith("  ") for line in lines[1:])
    # Every display line carries a deadline wash span (selection lightens only
    # the caret line, matching how the blue selection span only wraps ▶ rows).
    assert markup.count(f'background_alpha="{DEADLINE_BG_ALPHA}"') == len(lines)
    light_hex = lighten_hex_color(bg_hex, SELECTED_DEADLINE_LIGHTEN)
    light_open = (
        f'<span background="#{light_hex}" background_alpha="{DEADLINE_BG_ALPHA}">'
    )
    base_open = (
        f'<span background="#{bg_hex}" background_alpha="{DEADLINE_BG_ALPHA}">'
    )
    assert markup.count(light_open) == 1  # caret line only
    assert markup.count(base_open) == len(lines) - 1
    assert DEADLINE_BG_ROW_MARKER not in plain
    assert bg_hex not in plain
    assert DEADLINE_BG_ROW_MARKER not in markup




def test_deadline_wash_row_still_measured_for_selected_width():
    bg_hex = deadline_background_hex(0)
    marked = f"{DEADLINE_BG_ROW_MARKER}{bg_hex}▶ a very long overdue selected row"

    # The marker must not hide the selected row from the width probe.
    assert longest_selected_line(marked) == "▶ a very long overdue selected row"
