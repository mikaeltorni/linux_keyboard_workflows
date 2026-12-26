"""Shared helpers for tests/test_notes_display_*.py (split from tests/test_notes_display.py)."""



from inspect import signature


from pathlib import Path


from xml.etree import ElementTree



import pytest



from src.overlay.notes_display import (
    AGE_COLUMN_GAP,
    AGE_PAD_END,
    AGE_PAD_MARKER,
    AGE_SUFFIX_END,
    AGE_SUFFIX_MARKER,
    AGE_TEXT_COLOR,
    _split_age_pad,
    format_age_pad,
    format_age_suffix,
    pack_display_columns,
    row_display_width,
    display_width_cut,
    text_display_width,
    split_age_suffix,
    AGENT_BRANDS,
    COMMIT_GRAPH_PAYLOAD_MARKER,
    COMPLETION_FOOTER_HEADER_MARKER,
    DEADLINE_BG_ROW_MARKER,
    DEADLINE_GRADIENT_WINDOW_SECONDS,
    deadline_background_hex,
    HIDDEN_PROJECT_ROW_MARKER,
    HIDDEN_PROJECT_TEXT_COLOR,
    OVERDUE_ROW_MARKER,
    HISTORY_USER_ROW_MARKER,
    HISTORY_USER_TEXT_COLOR,
    PRIVATE_VIS_FG_END,
    PRIVATE_VIS_FG_MARKER,
    PRIVATE_VIS_TEXT_COLOR,
    PROJECT_ROW_MARKER,
    PUBLIC_VIS_FG_END,
    PUBLIC_VIS_FG_MARKER,
    PUBLIC_VIS_TEXT_COLOR,
    RED_FG_END,
    RED_FG_MARKER,
    TAG_ROW_MARKER,
    TAG_NAME_TERMINATOR,
    UNKNOWN_VIS_FG_END,
    UNKNOWN_VIS_FG_MARKER,
    UNKNOWN_VIS_TEXT_COLOR,
    WINDOW_FOCUS_FG_END,
    WINDOW_FOCUS_FG_MARKER,
    WINDOW_FOCUS_TEXT_COLOR,
    UNPUSHED_TEXT_COLOR,
    build_agent_config_badge,
    build_effort_badge,
    build_night_mode_badge,
    build_pin_badge,
    build_tag_block,
    NIGHT_MODE_MARKER,
    PIN_MARKER,
    PRIORITY_ROW_MARKERS,
    PRIORITY_TEXT_COLORS,
    clamp_overlay_x,
    COLLAPSED_MULTILINE_PENDING,
    CODEX_INSTANCE_BADGE_COLOR,
    collapsed_multiline_row_needs_expand,
    content_needs_horizontal_scroll,
    resolve_collapsed_multiline_suffix,
    format_extra_lines_hint,
    format_notes_overlay_text,
    format_visibility_indicator,
    horizontal_scroll_offset_for_selected_line,
    longest_selected_line,
    note_extra_line_count,
    note_extra_lines,
    note_first_line,
    notes_overlay_window_width_px,
    notes_overlay_markup,
    project_row_prefix,
    slot_display_number,
    sticky_popup_size,
    format_progress_bar,
    completion_footer_max_line_chars,
    completion_footer_block_width,
    format_completion_footer,
    format_completion_footer_header,
    format_unpushed_suffix,
    format_commit_age_suffix,
    overlay_wrap_char_count,
    extract_image_manager_payload,
    image_manager_payload,
    overlay_window_width_px,
    required_content_width_px,
    REVIEW_ADDED_ROW_MARKER,
    REVIEW_REMOVED_ROW_MARKER,
    REVIEW_CONTEXT_ROW_MARKER,
    REVIEW_HUNK_ROW_MARKER,
    REVIEW_ROW_TEXT_COLORS,
    selected_line_start_visible_in_viewport,
    selected_line_visible_in_viewport,
)
from tests.overlay_colors import (
    DEADLINE_BG_ALPHA,
    SELECTED_DEADLINE_LIGHTEN,
    SELECTED_ROW_BACKGROUND_ALPHA,
    SELECTED_ROW_BACKGROUND_COLOR,
    lighten_hex_color,
)



BASE_WIDTH = 640


MONITOR_WIDTH = 1920


PIXELS_PER_CHAR = 8.0


WRAP = 12





def _long_note(prefix: str = "x") -> str:
    return prefix + "a" * 72




def _repack_footer_for_test(footer_lines, budget):
    from src.overlay.notes_display import _repack_completion_footer_lines

    return _repack_completion_footer_lines(footer_lines, budget)




def _footer_line_has_intact_project(
    line: str, *, slot: int, name: str, percent: int, done: int, total: int
) -> bool:
    """Return True when one line carries the full slot-name and gauge run."""
    digit = slot % 10
    return f"{digit} - {name}" in line and f"{percent}% {done}/{total}" in line




def _age_column(line: str) -> int:
    """Return the display column where a rendered row's age token starts."""
    body, age = split_age_suffix(line)
    assert age, f"row carries no age token: {line!r}"
    return row_display_width(body)




def _measure_stub(markup: str) -> float:
    """Measure markup like a font where emoji are not two plain cells wide.

    Args:
        markup: Pango markup string produced by :func:`notes_overlay_markup`.

    Returns:
        A pixel width: 10px per ordinary character, 25px per emoji (a plain-cell
        layout would assume 20px), so whole-cell padding cannot align the column.
    """
    text = ElementTree.fromstring(f"<r>{markup}</r>")
    plain = "".join(text.itertext())
    return sum(25.0 if ord(char) > 0x2FFF else 10.0 for char in plain)




def _age_start_px(line: str) -> float:
    """Return the measured pixel column where a row's age token starts.

    Args:
        line: One formatted overlay row carrying an age token.

    Returns:
        Pixels from the row's left edge to the first pixel of the age token.
    """
    head, _tail, spaces, extra_px = _split_age_pad(line)
    if spaces == -1:
        head, _, _ = line.partition(AGE_SUFFIX_MARKER)
        return _measure_stub(notes_overlay_markup(head)[1])
    return _measure_stub(notes_overlay_markup(head)[1]) + spaces * 10.0 + extra_px




def _commit_graph_counts(end_date, *, days: int = 60) -> dict[str, int]:
    """Return busy-every-day commit counts ending on ``end_date``.

    Args:
        end_date: Last day with activity.
        days: How far back the activity runs.

    Returns:
        A ``{"YYYY-MM-DD": count}`` mapping with a varying, non-zero count.
    """
    from datetime import timedelta

    return {
        (end_date - timedelta(days=offset)).isoformat(): (offset % 4) + 1
        for offset in range(days)
    }




def _assert_project_rows_are_left_aligned_in_order(
    statuses: list[str], names: list[str]
) -> list[str]:
    """Check each populated status row starts at the same left edge in order."""
    populated = [status for status in statuses if "■" in status]
    assert populated
    assert all(status.startswith("■ ") for status in populated)
    rendered = "\n".join(populated)
    assert all(rendered.count(name) == 1 for name in names)
    positions = [rendered.index(name) for name in names]
    assert positions == sorted(positions)
    return populated
