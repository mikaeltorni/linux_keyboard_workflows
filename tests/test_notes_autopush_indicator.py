"""Public footer regressions for the disabled auto-push indicator."""

import pytest

from src.overlay.notes_display import (
    COMPLETION_FOOTER_HEADER_MARKER,
    format_completion_footer_header,
    format_completion_footer,
    format_notes_overlay_text,
    notes_overlay_markup,
)


@pytest.mark.parametrize("block_width", [100, 180, 300])
def test_disabled_indicator_preserves_existing_columns(block_width):
    """Place the disabled badge in leading space without moving status runs.

    Parameters: block_width - available footer width in character cells.
    Returns: None.
    """
    print(f"block_width={block_width}")
    args = dict(total_done=4, total_total=10, block_width=block_width,
                public_unpushed_total=2, off_main_total=3)
    original = format_completion_footer_header(5, **args)
    disabled = format_completion_footer_header(5, auto_push_disabled=True, **args)
    before = notes_overlay_markup(original[len(COMPLETION_FOOTER_HEADER_MARKER):])[0]
    after = notes_overlay_markup(disabled[len(COMPLETION_FOOTER_HEADER_MARKER):])[0]
    assert "AUTO-PUSH OFF" in after
    assert after.index("AUTO-PUSH OFF") < after.index("unpushed")
    for text in ("unpushed", "| 2", "off main: 3", "TOTAL"):
        assert before.index(text) == after.index(text)
    assert len(before) == len(after)
    assert format_completion_footer_header(5, auto_push_disabled=False, **args) == original
    print(None)


def test_overlay_recentering_keeps_existing_header_and_rows_anchored():
    """Keep the indicator out of overlay recentering and project packing math.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    footer = format_completion_footer([(1, "alpha", "aabbcc", 40, 4, 10, 5)], max_line_chars=180)
    args = dict(total_done=4, total_total=10, block_width=180)
    original = format_completion_footer_header(5, **args)
    disabled = format_completion_footer_header(5, auto_push_disabled=True, **args)
    before = format_notes_overlay_text("\n".join([original, *footer]), wrap_char_count=240)
    after = format_notes_overlay_text("\n".join([disabled, *footer]), wrap_char_count=240)
    plain_before = notes_overlay_markup(before)[0].splitlines()
    plain_after = notes_overlay_markup(after)[0].splitlines()
    assert "AUTO-PUSH OFF" in plain_after[0]
    assert plain_before[0].index("unpushed") == plain_after[0].index("unpushed")
    assert plain_before[0].index("TOTAL") == plain_after[0].index("TOTAL")
    assert plain_before[1:] == plain_after[1:]
    print(None)
