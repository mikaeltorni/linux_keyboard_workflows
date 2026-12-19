"""Tests for test_notes_display: selected scenarios (moved from tests/test_notes_display.py)."""

from tests.test_notes_display_support import *  # noqa: F401,F403
from tests.test_notes_display_support import _age_column, _age_start_px, _assert_project_rows_are_left_aligned_in_order, _commit_graph_counts, _footer_line_has_intact_project, _long_note, _measure_stub, _repack_footer_for_test, _split_age_pad  # noqa: F401



def test_selected_row_gets_subtle_background_without_highlighting_other_rows():
    selected = "▶ selected note"
    unselected = "  other note"

    _plain, markup = notes_overlay_markup(f"{selected}\n{unselected}")

    assert (
        f'<span background="{SELECTED_ROW_BACKGROUND_COLOR}" '
        f'background_alpha="{SELECTED_ROW_BACKGROUND_ALPHA}">{selected}</span>'
    ) in markup
    assert unselected in markup
    assert markup.count(f'background="{SELECTED_ROW_BACKGROUND_COLOR}"') == 1




def test_selected_deadline_row_keeps_wash_with_light_selection():
    """Selected deadline rows keep the proximity color, lightened slightly.

    Nesting the flat blue selection span under the wash makes Pango replace
    the red/green urgency with blue under the caret. The shipped path lightens
    the deadline wash instead and omits the blue selection span.
    """
    bg_hex = deadline_background_hex(0)
    assert bg_hex is not None
    selected = f"{DEADLINE_BG_ROW_MARKER}{bg_hex}▶ overdue task"
    unselected = f"{DEADLINE_BG_ROW_MARKER}{bg_hex}  other late task"

    _plain, markup = notes_overlay_markup(f"{selected}\n{unselected}")
    light_hex = lighten_hex_color(bg_hex, SELECTED_DEADLINE_LIGHTEN)

    # Selection blue must not replace the proximity wash on deadline rows.
    assert SELECTED_ROW_BACKGROUND_COLOR not in markup
    # Selected line uses the lightened wash; unselected keeps the base color.
    assert (
        f'<span background="#{light_hex}" background_alpha="{DEADLINE_BG_ALPHA}">'
    ) in markup
    assert (
        f'<span background="#{bg_hex}" background_alpha="{DEADLINE_BG_ALPHA}">'
    ) in markup
    assert light_hex != bg_hex
    # Lightened red still reads red (high red channel), not flat blue.
    assert int(light_hex[0:2], 16) > int(light_hex[2:4], 16)




def test_selected_priority_row_measures_without_marker():
    long = _long_note("sel-")
    shipped = format_notes_overlay_text(
        f"{PRIORITY_ROW_MARKERS['high']}▶ {long}", 200
    )
    assert longest_selected_line(shipped) == f"▶ {long}"




def test_selected_line_visible_in_viewport_for_realistic_note_width():
    long = _long_note("sel-")
    shipped = format_notes_overlay_text(f"▶ {long}", WRAP)
    assert selected_line_visible_in_viewport(
        shipped,
        pixels_per_char=PIXELS_PER_CHAR,
        base_max_width_px=BASE_WIDTH,
        monitor_width_px=MONITOR_WIDTH,
        horizontal_scroll_offset=0,
    )
