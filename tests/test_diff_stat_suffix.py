"""Tests for the coloured count of uncommitted lines."""

from src.overlay.notes_display import (
    DIFF_ADD_FG_END,
    DIFF_ADD_FG_MARKER,
    DIFF_DEL_FG_END,
    DIFF_DEL_FG_MARKER,
    format_diff_stat_suffix,
)


def test_format_diff_stat_suffix_colors_each_half():
    """The added half is green-marked, the removed half red-marked."""
    suffix = format_diff_stat_suffix(60, 24)
    assert suffix == (
        f" {DIFF_ADD_FG_MARKER}+60{DIFF_ADD_FG_END}"
        f"/{DIFF_DEL_FG_MARKER}-24{DIFF_DEL_FG_END}"
    )
    # The separator stays outside both colored runs.
    assert f"{DIFF_ADD_FG_END}/{DIFF_DEL_FG_MARKER}" in suffix


def test_format_diff_stat_suffix_keeps_one_sided_zero():
    """An addition-only diff keeps its ``-0`` so it cannot be misread."""
    assert "+12" in format_diff_stat_suffix(12, 0)
    assert "-0" in format_diff_stat_suffix(12, 0)
    assert "-7" in format_diff_stat_suffix(0, 7)


def test_format_diff_stat_suffix_hides_clean_and_unusable():
    """Clean, untagged, and nonsensical inputs render no marker at all."""
    assert format_diff_stat_suffix(0, 0) == ""
    assert format_diff_stat_suffix(None, None) == ""
    assert format_diff_stat_suffix(5, None) == ""
    assert format_diff_stat_suffix(-3, 1) == ""
    assert format_diff_stat_suffix("x", 1) == ""
