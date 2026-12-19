"""Tests for test_notes_display: notes scenarios (moved from tests/test_notes_display.py)."""

from tests.test_notes_display_support import *  # noqa: F401,F403
from tests.test_notes_display_support import _age_column, _age_start_px, _assert_project_rows_are_left_aligned_in_order, _commit_graph_counts, _footer_line_has_intact_project, _long_note, _measure_stub, _repack_footer_for_test, _split_age_pad  # noqa: F401



def test_notes_overlay_markup_colors_diff_stat_halves_distinctly():
    """The added half renders green and the removed half red through Pango."""
    from src.overlay.notes_display import (
        DIFF_ADD_FG_MARKER,
        DIFF_ADD_TEXT_COLOR,
        DIFF_DEL_FG_MARKER,
        DIFF_DEL_TEXT_COLOR,
        format_diff_stat_suffix,
    )

    plain, markup = notes_overlay_markup(
        f"1 - alpha{format_diff_stat_suffix(60, 24)}"
    )
    assert plain.endswith(" +60/-24")
    assert DIFF_ADD_FG_MARKER not in plain and DIFF_DEL_FG_MARKER not in plain
    assert DIFF_ADD_FG_MARKER not in markup and DIFF_DEL_FG_MARKER not in markup
    assert f'<span foreground="{DIFF_ADD_TEXT_COLOR}">+60</span>' in markup
    assert f'<span foreground="{DIFF_DEL_TEXT_COLOR}">-24</span>' in markup
    assert DIFF_ADD_TEXT_COLOR != DIFF_DEL_TEXT_COLOR




def test_notes_overlay_markup_renders_visibility_indicators_distinct_colors():
    """Push/menu visibility runs map to different Pango foreground colors."""
    line = (
        f"• Demo — acme/demo{format_visibility_indicator('private')} "
        f"and{format_visibility_indicator('public')} "
        f"or{format_visibility_indicator('unknown')}"
    )
    plain, markup = notes_overlay_markup(line)

    assert "[private]" in plain
    assert "[public]" in plain
    assert "[unknown]" in plain
    assert PRIVATE_VIS_FG_MARKER not in plain
    assert PUBLIC_VIS_FG_MARKER not in plain
    assert UNKNOWN_VIS_FG_MARKER not in plain
    assert PRIVATE_VIS_FG_MARKER not in markup
    assert PUBLIC_VIS_FG_MARKER not in markup

    assert (
        f'<span foreground="{PRIVATE_VIS_TEXT_COLOR}">[private]</span>' in markup
    )
    assert (
        f'<span foreground="{PUBLIC_VIS_TEXT_COLOR}">[public]</span>' in markup
    )
    assert (
        f'<span foreground="{UNKNOWN_VIS_TEXT_COLOR}">[unknown]</span>' in markup
    )
    # Private and public must not share the same foreground encoding.
    private_color = PRIVATE_VIS_TEXT_COLOR
    public_color = PUBLIC_VIS_TEXT_COLOR
    assert private_color != public_color
    assert f'foreground="{private_color}">[public]' not in markup
    assert f'foreground="{public_color}">[private]' not in markup




def test_notes_overlay_markup_renders_unpushed_suffix_red():
    """The per-project ``(N)`` suffix renders red regardless of project color."""
    footer = format_completion_footer(
        [(1, "alpha", "ff4d4d", 33, 1, 3, 3)],
        max_line_chars=400,
    )

    plain, markup = notes_overlay_markup("\n".join(footer))

    # Plain text exposes ``(3)`` and drops the private red markers entirely.
    assert "(3)" in plain
    assert RED_FG_MARKER not in plain
    assert RED_FG_END not in plain
    # Markup wraps the counter in a red Pango span using the unpushed color.
    assert RED_FG_MARKER not in markup
    assert RED_FG_END not in markup
    assert f'<span foreground="{UNPUSHED_TEXT_COLOR}">(3)</span>' in markup




def test_notes_overlay_markup_renders_unpushed_suffix_red_for_non_red_project():
    """Even a green project's ``(N)`` suffix renders red, not in project color."""
    footer = format_completion_footer(
        [(1, "alpha", "5cd65c", 50, 1, 2, 7)],
        max_line_chars=400,
    )

    _plain, markup = notes_overlay_markup("\n".join(footer))

    # A red span wraps the counter even though the project square is green.
    assert f'<span foreground="{UNPUSHED_TEXT_COLOR}">(7)</span>' in markup
    assert f'<span foreground="#5cd65c">(7)</span>' not in markup
