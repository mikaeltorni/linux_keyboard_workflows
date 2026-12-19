"""Tests for test_notes_display: completion scenarios (moved from tests/test_notes_display.py)."""

from tests.test_notes_display_support import *  # noqa: F401,F403
from tests.test_notes_display_support import _age_column, _age_start_px, _assert_project_rows_are_left_aligned_in_order, _commit_graph_counts, _footer_line_has_intact_project, _long_note, _measure_stub, _repack_footer_for_test, _split_age_pad  # noqa: F401



def test_completion_footer_block_width_measures_widest_bar_row_visible_width():
    """The block width equals the widest repacked bar row's visible cell width."""
    footer = format_completion_footer(
        [(1, "alpha", "0a141e", 33, 1, 3, 2), (2, "beta", "282a78", 67, 2, 3, 0)],
        max_line_chars=400,
    )
    # A generous budget keeps both bars on one row; the block width is that
    # single row's rendered (marker-stripped) width.
    width = completion_footer_block_width(footer, budget=400)
    plain, _ = notes_overlay_markup("\n".join(footer))
    assert width == max(len(l) for l in plain.split("\n"))
    assert width > 0




def test_completion_footer_block_width_uses_widest_of_wrapped_rows():
    """When bars wrap to several rows, the widest row wins (not the sum)."""
    projects = [
        (1, "alpha", "0a141e", 33, 1, 3, 0),
        (2, "beta", "282a78", 67, 2, 3, 0),
        (3, "gamma", "a1b2c3", 50, 1, 2, 0),
    ]
    footer = format_completion_footer(projects, max_line_chars=400)
    # A tight budget forces the overlay to repack the bars onto multiple rows.
    width = completion_footer_block_width(footer, budget=30)
    plain, _ = notes_overlay_markup(
        "\n".join(_repack_footer_for_test(footer, 30))
    )
    assert width == max(len(l) for l in plain.split("\n"))




def test_completion_footer_block_width_empty_is_zero():
    assert completion_footer_block_width([], budget=200) == 0




def test_completion_footer_max_line_chars_matches_overlay_wrap_budget():
    monitor_width = 3840
    wrap_px = monitor_width - 2 * 24
    overlay_budget = overlay_wrap_char_count(wrap_px)
    footer_budget = completion_footer_max_line_chars(monitor_width)
    assert footer_budget == overlay_budget




def test_completion_footer_renders_labels_left_of_each_square():
    # Two packed projects on one line: the first square is split off by the
    # leading marker path, the second by the inline path — both must show their
    # label left of the square in the project color.
    projects = [
        (1, "alpha", "0a141e", 33, 1, 3, None, "ACC"),
        (2, "beta", "282a78", 67, 2, 3, None, "WEB"),
    ]
    footer = format_completion_footer(projects, max_line_chars=200)
    plain, markup = notes_overlay_markup("\n".join(footer))
    assert "ACC ■ 1 - alpha" in plain
    assert "WEB ■ 2 - beta" in plain
    assert '<span foreground="#0a141e">ACC </span>' in markup
    assert '<span foreground="#282a78">WEB </span>' in markup




def test_completion_footer_without_label_is_unchanged():
    projects = [(1, "alpha", "0a141e", 33, 1, 3, None, "")]
    plain, _ = notes_overlay_markup("\n".join(format_completion_footer(projects)))
    assert "■ 1 - alpha" in plain
    assert plain.count("■") == 1




def test_completion_footer_survives_overlay_format_without_rewrap_or_truncation():
    projects = [
        (1, "alpha", "0a141e", 33, 1, 3),
        (8, "NEWLINE icon project name here", "1122ff", 50, 1, 2),
    ]
    footer = format_completion_footer(projects, max_line_chars=80)
    raw = "\n".join(footer)
    wrap = 40
    shipped = format_notes_overlay_text(raw, wrap)
    for slot, name, percent, done, total in (
        (1, "alpha", 33, 1, 3),
        (8, "NEWLINE icon project name here", 50, 1, 2),
    ):
        assert any(
            _footer_line_has_intact_project(
                line, slot=slot, name=name, percent=percent, done=done, total=total
            )
            for line in shipped.splitlines()
        ), shipped
    assert "…" not in shipped




def test_completion_footer_slot_nine_stays_on_second_row_when_overlay_repacks():
    names = [
        "phrase_automation",
        "linux_taskbar_window_count",
        "claude_code_status_bar",
        "agentic_coding_cli_status_bar",
        "ubuntu_2404_taskbar_system_status_monitor",
        "installation_scripts",
        "programming_prompts",
        "agent_command_center",
        "NEWLINE icon project name here",
    ]
    projects = [(i + 1, name, f"{i:06x}", 50, 1, 2) for i, name in enumerate(names)]
    # Footer rows are often pre-packed with the default 8px/char estimate…
    wide_pack = completion_footer_max_line_chars(3840)
    packed = format_completion_footer(projects, max_line_chars=wide_pack)
    assert len(packed) == 2
    # …while the GTK probe may measure wider cells and wrap sooner.
    display_wrap = completion_footer_max_line_chars(3840, pixels_per_char=10.5)
    shipped = format_notes_overlay_text("\n".join(packed), display_wrap)
    shipped_lines = shipped.splitlines()
    assert len(shipped_lines) == 2
    slot_nine_line = next(
        index
        for index, line in enumerate(shipped_lines, start=1)
        if _footer_line_has_intact_project(
            line,
            slot=9,
            name="NEWLINE icon project name here",
            percent=50,
            done=1,
            total=2,
        )
    )
    assert slot_nine_line == 2
    assert "…" not in shipped




def test_completion_footer_wraps_to_multiple_rows_with_full_names_when_too_wide():
    names = [
        "phrase_automation",
        "linux_taskbar_window_count",
        "claude_code_status_bar",
        "agentic_coding_cli_status_bar",
        "ubuntu_2404_taskbar_system_status_monitor",
        "installation_scripts",
        "programming_prompts",
        "agent_command_center",
        "NEWLINE icon project name here",
    ]
    projects = [(i + 1, name, f"{i:06x}", 50, 1, 2) for i, name in enumerate(names)]
    wrap = completion_footer_max_line_chars(3840, pixels_per_char=10.5)
    lines = format_completion_footer(projects, max_line_chars=wrap)
    assert len(lines) == 2
    shipped = format_notes_overlay_text("\n".join(lines), wrap)
    shipped_lines = shipped.splitlines()
    assert len(shipped_lines) == 2
    for slot, name in enumerate(names, start=1):
        assert any(
            _footer_line_has_intact_project(
                line, slot=slot, name=name, percent=50, done=1, total=2
            )
            for line in shipped_lines
        ), shipped
    assert "…" not in shipped
    slot_nine_line = next(
        index
        for index, line in enumerate(shipped_lines, start=1)
        if _footer_line_has_intact_project(
            line,
            slot=9,
            name="NEWLINE icon project name here",
            percent=50,
            done=1,
            total=2,
        )
    )
    assert slot_nine_line == 2
    for line in shipped_lines:
        assert len(line) <= wrap or line.count(PROJECT_ROW_MARKER) == 1




def test_completion_footer_renders_colored_square_for_every_packed_project():
    # When several projects share a single footer row, the markup pass must
    # re-insert a colored ■ for EACH project, not just the first one. Without
    # the inline-project pass the 2nd/3rd/4th markers leak through as the raw
    # RRGGBB hex glued onto the project name (a "numberletter" blob).
    projects = [
        (1, "alpha", "0a141e", 33, 1, 3),
        (2, "beta", "1122ff", 67, 2, 3),
        (3, "gamma", "a1b2c3", 50, 1, 2),
        (4, "delta", "987654", 100, 3, 3),
    ]
    lines = format_completion_footer(projects, max_line_chars=400)
    assert len(lines) == 1
    plain, markup = notes_overlay_markup(lines[0])
    # Every project name shows once, prefixed by a colored square character.
    assert plain.count("■") == 4
    for slot, name in enumerate(("alpha", "beta", "gamma", "delta"), start=1):
        assert f"■ {slot} - {name}" in plain
    # Every inline project square uses its own RRGGBB color in the markup.
    for hex_color in ("0a141e", "1122ff", "a1b2c3", "987654"):
        assert f'foreground="#{hex_color}">■</span>' in markup
    # No raw RRGGBB hex blobs survive into the visible text.
    for raw in ("0a141e", "1122ff", "a1b2c3", "987654"):
        assert raw not in plain




def test_completion_footer_places_dirty_worktree_count_left_of_diff():
    """The 12th tuple element renders ``[N]`` immediately before ``+A/-R``."""
    from src.overlay.notes_display import (
        format_completion_footer,
        format_diff_stat_suffix,
        format_dirty_worktree_tag,
    )

    rows = format_completion_footer(
        [(1, "phrase", "aabbcc", 50, 1, 2, 0, "", None, 60, 24, 3)],
        max_line_chars=400,
    )
    line = "\n".join(rows)
    expected = format_dirty_worktree_tag(3) + format_diff_stat_suffix(60, 24)
    assert expected in line
    # A footer row without the 12th element keeps its historical shape.
    legacy = format_completion_footer(
        [(1, "phrase", "aabbcc", 50, 1, 2, 0, "", None, 60, 24)],
        max_line_chars=400,
    )
    assert format_dirty_worktree_tag(3) not in "\n".join(legacy)




def test_completion_footer_unchanged_without_a_commit_graph_payload():
    """No payload means the footer renders exactly as it did before."""
    from src.overlay.notes_display import format_notes_overlay_text

    footer = format_completion_footer(
        [(1, "alpha", "0a141e", 33, 1, 3, 0)], max_line_chars=400
    )
    wrapped = format_notes_overlay_text("\n".join(footer), 120)
    plain, _markup = notes_overlay_markup(wrapped)
    # One bar row in, one bar row out: no grid rows were invented, and the row
    # was not padded out to a block width it never had.
    assert plain.count("\n") == 0
    assert plain == plain.rstrip(" ")
    assert "alpha" in plain




def test_completion_footer_compact_private_and_public_counts():
    """Display distinct private and public counts in a compact red status.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    for private, public in ((31, 92), (0, 92), (31, 0)):
        line = format_completion_footer_header(
            private, total_done=0, total_total=0, block_width=100,
            public_unpushed_total=public,
        )
        assert line is not None
        assert f"{RED_FG_MARKER}unpushed {private} | {public}{RED_FG_END}" in line
    print(None)
