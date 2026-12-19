"""Tests for test_notes_display: misc1 scenarios (moved from tests/test_notes_display.py)."""

from tests.test_notes_display_support import *  # noqa: F401,F403
from tests.test_notes_display_support import _age_column, _age_start_px, _assert_project_rows_are_left_aligned_in_order, _commit_graph_counts, _footer_line_has_intact_project, _long_note, _measure_stub, _repack_footer_for_test, _split_age_pad  # noqa: F401



def test_focused_window_note_marker_is_a_teal_line_without_row_fill():
    raw = (
        f"  {WINDOW_FOCUS_FG_MARKER}┃{WINDOW_FOCUS_FG_END} linked agent"
    )

    plain, markup = notes_overlay_markup(raw)

    assert plain == "  ┃ linked agent"
    assert f'<span foreground="{WINDOW_FOCUS_TEXT_COLOR}">┃</span>' in markup
    assert "background=" not in markup




def test_night_mode_badge_uses_moon_mark_and_svg_asset():
    """A night-mode note has a moon glyph and a matching scalable source."""
    badge = build_night_mode_badge()
    plain_text, _markup = notes_overlay_markup(badge)

    # The moon emoji is the badge, rendered as ordinary text (no private marker).
    assert NIGHT_MODE_MARKER in plain_text

    icon_path = Path(__file__).parents[1] / "src/overlay/assets/moon.svg"
    root = ElementTree.parse(icon_path).getroot()
    namespace = {"svg": "http://www.w3.org/2000/svg"}
    assert root.attrib["viewBox"] == "0 0 64 64"
    assert root.find("svg:title", namespace).text == "Moon — night mode mark"




def test_ca_badge_uses_openai_knot_mark_and_svg_asset():
    """The Codex launcher has a recognizable inline mark and scalable source."""
    badge = build_agent_config_badge("ca", "gpt-6-astra", "high")
    plain_text, _markup = notes_overlay_markup(badge)

    assert "✾" in plain_text
    assert "⬡" not in plain_text

    icon_path = Path(__file__).parents[1] / "src/overlay/assets/openai-knot.svg"
    root = ElementTree.parse(icon_path).getroot()
    namespace = {"svg": "http://www.w3.org/2000/svg"}
    assert root.attrib["viewBox"] == "0 0 64 64"
    assert root.find("svg:title", namespace).text == "OpenAI-style knot mark"
    assert len(root.findall(".//svg:path", namespace)) == 6




def test_ga_badge_uses_grok_mark_and_svg_asset():
    """The Grok launcher has a recognizable inline mark and scalable source."""
    glyph, _brand_hex = AGENT_BRANDS["ga"]
    badge = build_agent_config_badge("ga", "grok-composer-2.5-fast", None)
    plain_text, _markup = notes_overlay_markup(badge)

    assert glyph in plain_text
    assert "⬡" not in plain_text
    assert "GROK-COMPOSER-2.5-FAST" in plain_text

    icon_path = Path(__file__).parents[1] / "src/overlay/assets/grok-x.svg"
    root = ElementTree.parse(icon_path).getroot()
    namespace = {"svg": "http://www.w3.org/2000/svg"}
    assert root.attrib["viewBox"] == "0 0 64 64"
    assert root.find("svg:title", namespace).text == "xAI Grok mark"
    assert len(root.findall(".//svg:path", namespace)) >= 2




def test_build_effort_badge_renders_heat_ramp_label():
    """An effort-only badge carries the effort label on the heat-ramp color."""
    badge = build_effort_badge("high")
    plain_text, _markup = notes_overlay_markup(badge)
    # Effort-only badge is prefixed with the lightning glyph and the level in
    # ALL-CAPS, and uses the green→red ramp color (high == ffbf54-ish).
    assert "⚡" in plain_text
    assert "HIGH" in plain_text




def test_agent_config_badge_hides_effort_without_model():
    """Clearing the model also hides the reasoning rung (no orphan indicator)."""
    badge = build_agent_config_badge("ca", None, "high")
    plain_text, _markup = notes_overlay_markup(badge)

    assert "HIGH" not in plain_text
    assert "✾" in plain_text




def test_codex_instance_badge_is_purple_before_model():
    """CXn sits before the Codex model and effort in a purple bold run."""
    badge = build_agent_config_badge("ca", "gpt-6-astra", "high", 2)
    plain_text, markup = notes_overlay_markup(badge)

    assert plain_text.index("CX2") < plain_text.index("GPT-6-ASTRA")
    assert plain_text.index("CX2") < plain_text.index("HIGH")
    assert f'foreground="#{CODEX_INSTANCE_BADGE_COLOR}"' in markup
    assert ">CX2</b>" in markup




def test_codex_instance_badge_is_hidden_for_non_codex_harnesses():
    """Dormant Codex metadata never appears beside another provider's model."""
    badge = build_agent_config_badge("oa", "stealth/ox-alpha", "high", 2)
    plain_text, _markup = notes_overlay_markup(badge)

    assert "CX2" not in plain_text




def test_build_effort_badge_empty_is_blank():
    """An unset effort yields no badge segment."""
    assert build_effort_badge(None) == ""
    assert build_effort_badge("") == ""




def test_multiline_helpers_split_first_line_and_suffix():
    text = "alpha\nbeta\ngamma"
    assert note_first_line(text) == "alpha"
    assert note_extra_line_count(text) == 2
    assert format_extra_lines_hint(2) == "+2 lines"
    assert note_extra_lines(text) == ["beta", "gamma"]




def test_image_manager_payload_round_trips_thumbnail_paths_without_showing_json():
    payload = image_manager_payload(["/tmp/images/a.png"], "🖼 card images")

    paths, body = extract_image_manager_payload(payload)

    assert paths == ["/tmp/images/a.png"]
    assert body == "🖼 card images"




def test_rows_truncate_at_width_until_expanded():
    long = _long_note("sel-")
    other = _long_note("oth-")
    raw = f"📝 notes 1/2\n▶ {long}\n  {other}\nhint"
    shipped = format_notes_overlay_text(raw, WRAP)
    selected = longest_selected_line(shipped)
    assert selected == ("▶ " + long)[: WRAP - 1] + "…"
    unselected = next(line for line in shipped.splitlines() if line.startswith("  "))
    assert unselected == ("  " + other)[: WRAP - 1] + "…"
    assert all(len(line) <= WRAP for line in shipped.splitlines())




def test_expanded_row_continues_below_without_duplication():
    long = _long_note("sel-")
    raw = f"📝 notes 1/1\n▶⤷ {long}\nhint"
    shipped = format_notes_overlay_text(raw, WRAP)
    rows = [line for line in shipped.splitlines() if line[:2] in ("▶ ", "  ")]
    assert rows[0].startswith("▶ sel-")
    # Concatenating the marker line and its continuations reproduces the note
    # exactly once — the expansion continues the text, never duplicates it.
    assert "".join(line[2:] for line in rows) == long




def test_expand_hint_removed_when_selected_row_fits():
    raw = "📝 notes 1/1\n▶ short\n↑↓-move x-expand esc-close"
    shipped = format_notes_overlay_text(raw, 40)
    assert "x-expand" not in shipped
    assert "↑↓-move esc-close" in shipped
    long_raw = f"📝 notes 1/1\n▶ {'x' * 80}\n↑↓-move x-expand esc-close"
    long_shipped = format_notes_overlay_text(long_raw, 40)
    assert "x-expand" in long_shipped




def test_collapsed_multiline_row_keeps_inline_ellipsis_and_expand_hint():
    raw = "📝 notes 1/1\n▶ alpha ...\n↑↓-move x-expand esc-close"
    assert collapsed_multiline_row_needs_expand("▶ alpha ...")
    shipped = format_notes_overlay_text(raw, 40)
    selected = next(line for line in shipped.splitlines() if line.startswith("▶ "))
    assert selected.endswith(" ...")
    assert "+2 lines" not in shipped
    assert "x-expand" in shipped




def test_resolve_multiline_suffix_only_when_row_has_spare_width():
    short, had = resolve_collapsed_multiline_suffix(
        f"▶ alpha{COLLAPSED_MULTILINE_PENDING}", 40
    )
    assert had
    assert short == "▶ alpha ..."
    wide_first = "x" * 38
    wide, had_wide = resolve_collapsed_multiline_suffix(
        f"▶ {wide_first}{COLLAPSED_MULTILINE_PENDING}", 40
    )
    assert had_wide
    assert wide == f"▶ {wide_first}"
    assert not wide.endswith(" ...")




def test_overdue_marker_becomes_escaped_red_markup():
    marked = f"{OVERDUE_ROW_MARKER}▶ 🔔 10:00 01.01.2000 — review <draft>"

    plain, markup = notes_overlay_markup(format_notes_overlay_text(marked, 80))

    assert plain == "▶ 🔔 10:00 01.01.2000 — review <draft>"
    assert OVERDUE_ROW_MARKER not in markup
    assert '<span foreground="#ff4d4d">' in markup
    assert "review &lt;draft&gt;" in markup




def test_history_user_marker_colors_wrapped_lines_without_leaking_into_text():
    raw = f"{HISTORY_USER_ROW_MARKER}\tA <question> with enough words to wrap across rows"
    plain, markup = notes_overlay_markup(format_notes_overlay_text(raw, 24))
    assert HISTORY_USER_ROW_MARKER not in plain
    assert HISTORY_USER_ROW_MARKER not in markup
    assert "A <question>" in plain
    assert markup.count(f'<span foreground="{HISTORY_USER_TEXT_COLOR}">') >= 2
    assert "&lt;question&gt;" in markup




def test_review_markers_render_green_red_context_and_hunk_rows():
    raw = "\n".join(
        [
            f"{REVIEW_ADDED_ROW_MARKER}▶      2 │ +added <safe>",
            f"{REVIEW_REMOVED_ROW_MARKER}     2  │ -removed",
            f"{REVIEW_CONTEXT_ROW_MARKER}     3 3 │  context",
            f"{REVIEW_HUNK_ROW_MARKER}         @@ -1 +1 @@",
        ]
    )

    plain, markup = notes_overlay_markup(format_notes_overlay_text(raw, 100))

    assert "added <safe>" in plain
    assert "added &lt;safe&gt;" in markup
    for marker, color in REVIEW_ROW_TEXT_COLORS.items():
        assert marker not in plain
        assert marker not in markup
        assert f'<span foreground="{color}">' in markup




@pytest.mark.parametrize("reviewed,color", [(False, "#b8bdc9"), (True, "#e0b8ff")])
@pytest.mark.parametrize("marker", [REVIEW_ADDED_ROW_MARKER, REVIEW_REMOVED_ROW_MARKER, ""])
def test_review_map_foreground_overrides_diff_color_and_escapes_text(reviewed, color, marker):
    """Status runs survive formatting beside any diff color without raw markup."""
    from src.overlay.notes_display import format_review_map_text

    raw = f"{marker}  edit │ {format_review_map_text('✓ src/<file>.py · ●○', reviewed=reviewed)}"
    plain, markup = notes_overlay_markup(format_notes_overlay_text(raw, 100))

    assert plain == "  edit │ ✓ src/<file>.py · ●○"
    assert f'<span foreground="{color}">✓ src/&lt;file&gt;.py · ●○</span>' in markup
    assert not any("\ue000" <= char <= "\uf8ff" for char in plain + markup)
    assert format_review_map_text("", reviewed=reviewed) == ""




def test_slot_display_number_counts_one_to_twenty():
    """Rows read 1-10 then 11-20 even though both banks reuse the number row."""
    assert [slot_display_number(index) for index in range(10)] == [
        str(number) for number in range(1, 11)
    ]
    # A single-bank menu has no chord past the tenth row, so it advertises none.
    assert slot_display_number(10) == ""
    # The Right Ctrl bank keeps counting instead of restarting at 1.
    assert slot_display_number(10, banks=2) == "11"
    assert slot_display_number(19, banks=2) == "20"
    assert slot_display_number(20, banks=2) == ""
    assert slot_display_number(-1) == ""




def test_pin_sits_left_of_project_square_after_caret():
    """Pin is leftmost content glyph: after caret, before the project square."""
    selected = f"{PROJECT_ROW_MARKER}00ff00▶ {PIN_MARKER} {NIGHT_MODE_MARKER} do the thing"
    unselected = f"{PROJECT_ROW_MARKER}0000ff  {PIN_MARKER} {NIGHT_MODE_MARKER} other"

    sel_plain, _ = notes_overlay_markup(format_notes_overlay_text(selected, 80))
    uns_plain, _ = notes_overlay_markup(format_notes_overlay_text(unselected, 80))

    assert sel_plain == f"▶ {PIN_MARKER} ■ {NIGHT_MODE_MARKER} do the thing"
    assert uns_plain == f"  {PIN_MARKER} ■ {NIGHT_MODE_MARKER} other"
    # Single spaces between glyphs only (no empty reserved pin/night slots).
    assert f"{PIN_MARKER}  " not in sel_plain
    assert "■  " not in sel_plain
    assert f"{NIGHT_MODE_MARKER}  " not in sel_plain




def test_pin_without_project_stays_after_caret():
    """Without a project square, pin still follows the caret tightly."""
    selected = f"▶ {PIN_MARKER} pinned note"
    unselected = f"  {PIN_MARKER} pinned note"

    sel_plain, _ = notes_overlay_markup(format_notes_overlay_text(selected, 80))
    uns_plain, _ = notes_overlay_markup(format_notes_overlay_text(unselected, 80))

    assert sel_plain == f"▶ {PIN_MARKER} pinned note"
    assert uns_plain == f"  {PIN_MARKER} pinned note"




def test_overdue_expanded_continuation_stays_red():
    marked = f"{OVERDUE_ROW_MARKER}▶⤷ {'late ' * 20}"

    formatted = format_notes_overlay_text(marked, 16)
    plain, markup = notes_overlay_markup(formatted)

    assert OVERDUE_ROW_MARKER not in plain
    assert markup.count('<span foreground="#ff4d4d">') == len(plain.splitlines())




def test_lighten_hex_color_blends_toward_white():
    assert lighten_hex_color("000000", 0.0) == "000000"
    assert lighten_hex_color("000000", 1.0) == "ffffff"
    assert lighten_hex_color("cc3d3d", 0.0) == "cc3d3d"
    mid = lighten_hex_color("cc3d3d", 0.5)
    assert mid == "e69e9e"
    # Invalid tokens pass through lowercased so markup never raises.
    assert lighten_hex_color("zz", 0.5) == "zz"




def test_priority_markers_become_escaped_colored_markup():
    for priority, color in PRIORITY_TEXT_COLORS.items():
        marked = f"{PRIORITY_ROW_MARKERS[priority]}▶ prioritized <note>"

        plain, markup = notes_overlay_markup(format_notes_overlay_text(marked, 80))

        assert plain == "▶ prioritized <note>"
        assert PRIORITY_ROW_MARKERS[priority] not in markup
        assert f'<span foreground="{color}">' in markup
        assert "prioritized &lt;note&gt;" in markup




def test_priority_markers_use_green_to_orange_gradient():
    assert PRIORITY_TEXT_COLORS["high"] == "#f5a742"
    assert PRIORITY_TEXT_COLORS["medium"] == "#c8d94a"
    assert PRIORITY_TEXT_COLORS["low"] == "#5cd65c"
    # Markers must be distinct so each row keeps its own color.
    assert len(set(PRIORITY_ROW_MARKERS.values()) | {OVERDUE_ROW_MARKER}) == 4




def test_priority_expanded_continuation_keeps_color():
    marked = f"{PRIORITY_ROW_MARKERS['medium']}▶⤷ {'todo ' * 20}"

    formatted = format_notes_overlay_text(marked, 16)
    plain, markup = notes_overlay_markup(formatted)

    assert PRIORITY_ROW_MARKERS["medium"] not in plain
    assert markup.count('<span foreground="#c8d94a">') == len(plain.splitlines())




def test_required_content_width_uses_pixels_per_char_not_wrap_ratio():
    long = _long_note("sel-")
    shipped = format_notes_overlay_text(f"▶ {long}", WRAP)
    required = required_content_width_px(
        shipped,
        pixels_per_char=PIXELS_PER_CHAR,
        base_max_width_px=BASE_WIDTH,
    )
    assert required < MONITOR_WIDTH
    # Selected rows truncate at the width budget, so the base width governs.
    assert required == BASE_WIDTH




def test_overlay_window_width_caps_to_monitor_when_content_overflows():
    assert overlay_window_width_px(3000, MONITOR_WIDTH) == MONITOR_WIDTH
    assert content_needs_horizontal_scroll(3000, MONITOR_WIDTH) is True
    assert overlay_window_width_px(600, MONITOR_WIDTH) == 600




def test_clamp_overlay_x_uses_monitor_width_not_max_with_window():
    # Bug regression: max(monitor, window) allowed x clamp to push wide windows off-screen.
    center = 1000
    window_width = MONITOR_WIDTH
    min_x = 100
    x = clamp_overlay_x(
        center_x=center,
        window_width=window_width,
        monitor_min_x=min_x,
        monitor_width=500,
    )
    assert x == min_x




def test_horizontal_scroll_offset_zero_when_selected_line_fits():
    long = _long_note("sel-")
    shipped = format_notes_overlay_text(f"▶ {long}", WRAP)
    assert horizontal_scroll_offset_for_selected_line(
        shipped,
        pixels_per_char=PIXELS_PER_CHAR,
        base_max_width_px=BASE_WIDTH,
        monitor_width_px=MONITOR_WIDTH,
    ) == 0




def test_non_notes_overlay_still_caps_to_monitor_when_content_overflows():
    plain = "M" * 400
    content = 4000
    assert (
        notes_overlay_window_width_px(
            plain,
            content,
            MONITOR_WIDTH,
            pixels_per_char=PIXELS_PER_CHAR,
        )
        == MONITOR_WIDTH
    )




def test_tag_block_renders_colored_cursive_name_span():
    # Regression: the mode layer emits TAG_ROW_MARKER + RRGGBB + name +
    # TAG_NAME_TERMINATOR; the markup pass must color the name with that hex,
    # render it in cursive (no brackets), and never swap color and name.
    raw = f"▶ {TAG_ROW_MARKER}5a8dd6hi{TAG_NAME_TERMINATOR}"
    plain, markup = notes_overlay_markup(format_notes_overlay_text(raw, 80))
    assert plain == "▶ hi"
    assert TAG_ROW_MARKER not in markup
    assert TAG_NAME_TERMINATOR not in markup
    assert '<span foreground="#5a8dd6"><i>hi</i></span>' in markup
    assert "5a8dd6]" not in markup  # color must not leak into the name slot




def test_build_tag_block_emits_marker_hex_name_terminator_order():
    # The block the mode layer appends must be marker + hex + name +
    # TAG_NAME_TERMINATOR per token, so a tag can sit inline in a row.
    block = build_tag_block([("hi", "5a8dd6"), ("op", "ff8800")])
    assert (
        block
        == f"{TAG_ROW_MARKER}5a8dd6hi{TAG_NAME_TERMINATOR}"
        f"{TAG_ROW_MARKER}ff8800op{TAG_NAME_TERMINATOR}"
    )




def test_overlay_centers_status_header_across_full_width_with_graph():
    """The aggregate status stays centered when the graph narrows its bars."""
    from datetime import date

    from src.overlay.notes_display import (
        commit_graph_payload,
        format_notes_overlay_text,
    )

    projects = [
        (1, "alpha", "0a141e", 33, 1, 3, 2),
        (2, "beta", "282a78", 67, 2, 3, 0),
        (3, "gamma", "a1b2c3", 50, 1, 2, 0),
        (4, "delta", "445566", 25, 1, 4, 0),
        (5, "epsilon", "667788", 10, 1, 10, 0),
    ]
    footer = format_completion_footer(projects, max_line_chars=800)
    # App-side pre-centering used a wide (wrong) estimate: all bars on one very
    # wide row — this is the estimate that drifts the header right in production.
    wide_estimate = completion_footer_block_width(footer, budget=800)
    header = format_completion_footer_header(
        2, total_done=5, total_total=22, block_width=wide_estimate
    )
    graph = commit_graph_payload(_commit_graph_counts(date.today()))
    combined = "\n".join([graph, header, *footer])

    # The activity graph reserves the right side, but aggregate status belongs
    # at the midpoint of the whole notes overlay rather than the left column.
    real_wrap = 220
    wrapped = format_notes_overlay_text(combined, real_wrap)
    lines = wrapped.split("\n")

    header_plain, _ = notes_overlay_markup(lines[0])
    visible = len(header_plain.lstrip(" "))
    pad = len(header_plain) - len(header_plain.lstrip(" "))
    header_mid = pad + visible // 2
    assert header_mid == real_wrap // 2




def test_header_centers_over_bars_block_not_full_budget():
    """Regression: the header is centered over the bars, not the wide budget.

    Several projects pack into a wide bars block that is still far narrower
    than the monitor wrap budget. Centering the header against the block keeps
    it above the bars; centering against the full budget would drift it right.
    """
    budget = 400
    projects = [
        (1, "alpha", "0a141e", 33, 1, 3, 2),
        (2, "beta", "282a78", 67, 2, 3, 0),
        (3, "gamma", "a1b2c3", 50, 1, 2, 0),
        (4, "delta", "445566", 25, 1, 4, 0),
    ]
    footer = format_completion_footer(projects, max_line_chars=budget)
    block_width = completion_footer_block_width(footer, budget=budget)
    header = format_completion_footer_header(
        2, total_done=5, total_total=12, block_width=block_width
    )
    assert header is not None
    header_plain, _ = notes_overlay_markup(header)
    # The bars block is wide enough to hold the header, but well short of the
    # full wrap budget — the exact case where old full-budget centering drifted.
    assert 0 < block_width < budget
    pad = len(header_plain) - len(header_plain.lstrip())
    rendered = len(header_plain.lstrip())
    header_mid = pad + rendered // 2
    # The header's visible midpoint lands on the bars-block midpoint (exact for
    # even widths, within one cell for odd widths from the +1 rounding)...
    assert abs(header_mid - block_width // 2) <= 1
    # ...and nowhere near the full-budget midpoint where the old code put it.
    assert header_mid < budget // 2




def test_hidden_project_row_renders_dimmed_body_with_colored_square():
    row = (
        f"{PROJECT_ROW_MARKER}0a141e{HIDDEN_PROJECT_ROW_MARKER}▶ 1 - alpha"
    )
    plain, markup = notes_overlay_markup(row)
    assert "■ 1 - alpha" in plain
    assert HIDDEN_PROJECT_TEXT_COLOR in markup
    assert 'foreground="#0a141e">■</span>' in markup




def test_sticky_popup_size_snaps_to_natural_on_fresh_show():
    # No previous size (popup just shown): use the content's natural size.
    assert sticky_popup_size(None, (400, 120)) == (400, 120)




def test_sticky_popup_size_grows_but_never_shrinks_while_visible():
    # Arrowing to a longer/taller note grows the popup...
    grown = sticky_popup_size((400, 120), (520, 160))
    assert grown == (520, 160)
    # ...but arrowing back to a short note keeps the held size, so the
    # window does not jump on every key press.
    assert sticky_popup_size(grown, (300, 90)) == (520, 160)




def test_sticky_popup_size_grows_per_axis_independently():
    assert sticky_popup_size((400, 120), (500, 100)) == (500, 120)
    assert sticky_popup_size((400, 120), (350, 200)) == (400, 200)




def test_sticky_popup_size_clamps_nonpositive_natural_sizes():
    assert sticky_popup_size(None, (0, -5)) == (1, 1)




def test_text_display_width_counts_double_wide_glyphs_as_two_cells():
    """Emoji and East Asian glyphs occupy two monospace cells, marks none."""
    assert text_display_width("abc") == 3
    # Emoji the notes rows carry (bell, pin, picture, moon) render double-wide,
    # including U+1F5BC which Unicode still classifies as narrow.
    assert text_display_width("🔔") == 2
    assert text_display_width("📌🌙") == 4
    assert text_display_width("🖼") == 2
    assert text_display_width("中文") == 4
    # Box/arrow symbols used as row markers stay single-width.
    assert text_display_width("▶■⤷") == 3
    # Combining marks add nothing; VS16 promotes its base to emoji width.
    assert text_display_width("é") == 1
    assert text_display_width("⚑️") == 2




def test_display_width_cut_matches_text_display_width_limits():
    """Return the longest prefix that fits the cell budget, glyph-exact.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert display_width_cut("", 5) == 0
    assert display_width_cut("abc", 3) == 3
    assert display_width_cut("abc", 2) == 2
    assert display_width_cut("abc", 0) == 0
    assert display_width_cut("abc", 10) == 3
    # Double-wide glyphs consume two cells of the budget.
    assert display_width_cut("🔔x", 2) == 1
    assert display_width_cut("🔔x", 3) == 2
    assert display_width_cut("中文ab", 5) == 3
    # Combining marks and VS16 are free (VS16 only promotes its base), so
    # they count as characters without consuming cell budget.
    assert display_width_cut("e\u0301b", 2) == 3
    assert display_width_cut("\u2691\ufe0fx", 2) == 2
    assert display_width_cut("\u2691\ufe0fx", 3) == 3
    print(None)




def test_measured_age_column_trims_the_row_instead_of_spilling_a_line():
    """Pixel-wide rows are re-cut so the age never claims a line of its own.

    The whole-cell reserve is blind to glyphs that render wider than two cells,
    so with a real Pango measure an emoji-heavy row used to push its age onto a
    second line — the "one extra line" seen in the overlay.
    """
    wide = "  " + "🔔" * 12 + " a tail of ordinary words to cut"
    raw = "\n".join(
        [
            wide + format_age_suffix("9d"),
            "  tiny" + format_age_suffix("1m"),
        ]
    )
    lines = format_notes_overlay_text(raw, 40, measure=_measure_stub).split("\n")
    # Without the trim the emoji row spills and this list holds three entries.
    assert len(lines) == 2
    assert split_age_suffix(lines[0])[1] == "9d"
    assert "…" in notes_overlay_markup(lines[0])[0]
    # The re-cut row still shares the one pixel-exact age column.
    starts = [_age_start_px(line) for line in lines]
    assert max(starts) - min(starts) <= 1.0




def test_trimming_a_row_for_the_age_keeps_its_markup_well_formed():
    """A trimmed row still parses as markup and leaks no marker characters."""
    raw = "  ▶ " + "🔔" * 10 + " " + "z" * 40 + format_age_suffix("3w")
    line = format_notes_overlay_text(raw, 40, measure=_measure_stub).split("\n")[0]
    plain, markup = notes_overlay_markup(line)
    ElementTree.fromstring(f"<r>{markup}</r>")
    assert not [char for char in plain if 0xE000 <= ord(char) <= 0xF8FF]
    assert plain.rstrip().endswith("3w")




def test_rows_without_an_age_are_untouched():
    """Rows carrying no age run keep their exact text and column count."""
    raw = "  plain row\n  another"
    assert format_notes_overlay_text(raw, 40) == raw




def test_catalog_payload_round_trips_cells():
    """A payload line decodes back to the exact cells the controller shipped."""
    from src.overlay.notes_display import (
        _cells_from_catalog_payload,
        catalog_columns_payload,
    )

    cells = [" 1 alpha", " 2 beta"]
    assert _cells_from_catalog_payload(catalog_columns_payload(cells)) == cells
    assert catalog_columns_payload([]) == ""
    assert _cells_from_catalog_payload(" 1 alpha") is None




def test_catalog_payload_expands_to_the_measured_width():
    """The helper packs the payload to fill its width, not a fixed column count."""
    from src.overlay.notes_display import (
        catalog_columns_payload,
        format_notes_overlay_text,
        row_display_width,
    )

    cells = [f"{index + 1:2d} project{index}" for index in range(20)]
    body = "note\n" + catalog_columns_payload(cells)

    wide = [
        line for line in format_notes_overlay_text(body, 200).split("\n") if " 1 project0" in line
    ][0]
    narrow = [
        line for line in format_notes_overlay_text(body, 60).split("\n") if " 1 project0" in line
    ][0]

    # A wider overlay packs more slots per row, and neither row overflows it.
    assert row_display_width(wide) > row_display_width(narrow)
    assert row_display_width(wide) <= 200
    assert row_display_width(narrow) <= 60
    # The wide row uses most of the budget instead of a third of it.
    assert row_display_width(wide) > 200 * 2 // 3




def test_fit_column_count_packs_ragged_cells_instead_of_padding_to_the_widest():
    """One long name must not reserve its width in every column."""
    from src.overlay.notes_display import fit_column_count

    cells = ["a" * 30] + [f"{index} b" for index in range(1, 8)]

    # Widest-cell math allows only 3 columns of 30; packing for real fits more
    # because the short cells only ever pay for their own column.
    assert fit_column_count(cells, 100) > 3
    packed = pack_display_columns(cells, width=100)
    assert max(row_display_width(line) for line in packed) <= 100




def test_projects_keep_a_shared_left_edge_before_the_commit_graph():
    """Project rows keep the same left edge as they wrap beside the graph."""
    from datetime import date

    from src.overlay.notes_display import (
        COMMIT_GRAPH_GRID_CHARS,
        commit_graph_payload,
        format_notes_overlay_text,
    )

    wrap_width = 240
    footer = format_completion_footer(
        [
            (1, "alpha", "0a141e", 50, 1, 2, 0),
            (2, "beta", "282a78", 50, 1, 2, 0),
            (3, "gamma", "445566", 50, 1, 2, 0),
        ],
        max_line_chars=wrap_width,
    )
    payload = commit_graph_payload(_commit_graph_counts(date.today()))

    wrapped = format_notes_overlay_text(
        "\n".join([payload, *footer]), wrap_width
    )
    graph_start = wrap_width - COMMIT_GRAPH_GRID_CHARS
    statuses = [
        notes_overlay_markup(line)[0][:graph_start]
        for line in wrapped.splitlines()
    ]
    _assert_project_rows_are_left_aligned_in_order(
        statuses, ["alpha", "beta", "gamma"]
    )
