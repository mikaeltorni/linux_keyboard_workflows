"""Tests for notes overlay display formatting and layout (gi-free)."""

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
    DEADLINE_BG_ALPHA,
    DEADLINE_BG_ROW_MARKER,
    DEADLINE_GRADIENT_WINDOW_SECONDS,
    SELECTED_DEADLINE_LIGHTEN,
    deadline_background_hex,
    lighten_hex_color,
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
    SELECTED_ROW_BACKGROUND_ALPHA,
    SELECTED_ROW_BACKGROUND_COLOR,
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


def test_project_metric_indicators_have_distinct_readable_colors():
    """Star and fork runs keep their own foreground colors on a dark row."""
    from src.overlay.notes_display import (
        FORK_FG_END,
        FORK_FG_MARKER,
        FORK_TEXT_COLOR,
        STAR_FG_END,
        STAR_FG_MARKER,
        STAR_TEXT_COLOR,
    )

    plain, markup = notes_overlay_markup(
        f"CAT {STAR_FG_MARKER}★12{STAR_FG_END} "
        f"{FORK_FG_MARKER}⑂3{FORK_FG_END}"
    )
    assert plain == "CAT ★12 ⑂3"
    assert f'foreground="{STAR_TEXT_COLOR}"' in markup
    assert f'foreground="{FORK_TEXT_COLOR}"' in markup


def test_focused_window_note_marker_is_a_teal_line_without_row_fill():
    raw = (
        f"  {WINDOW_FOCUS_FG_MARKER}┃{WINDOW_FOCUS_FG_END} linked agent"
    )

    plain, markup = notes_overlay_markup(raw)

    assert plain == "  ┃ linked agent"
    assert f'<span foreground="{WINDOW_FOCUS_TEXT_COLOR}">┃</span>' in markup
    assert "background=" not in markup

BASE_WIDTH = 640
MONITOR_WIDTH = 1920
PIXELS_PER_CHAR = 8.0
WRAP = 12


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



def _long_note(prefix: str = "x") -> str:
    return prefix + "a" * 72


def test_multiline_helpers_split_first_line_and_suffix():
    text = "alpha\nbeta\ngamma"
    assert note_first_line(text) == "alpha"
    assert note_extra_line_count(text) == 2
    assert format_extra_lines_hint(2) == "+2 lines"
    assert note_extra_lines(text) == ["beta", "gamma"]


def test_format_passes_through_plain_command_overlay():
    raw = "abc def"
    assert format_notes_overlay_text(raw, WRAP) == "abc def"


def test_image_manager_payload_round_trips_thumbnail_paths_without_showing_json():
    payload = image_manager_payload(["/tmp/images/a.png"], "🖼 card images")

    paths, body = extract_image_manager_payload(payload)

    assert paths == ["/tmp/images/a.png"]
    assert body == "🖼 card images"


def test_format_wraps_plain_overflow_without_notes_markers():
    raw = "abcdefghijklmnop"
    assert format_notes_overlay_text(raw, 8) == "abcdefgh\nijklmnop"


def test_format_empty_and_invalid_wrap_returns_raw():
    assert format_notes_overlay_text("", WRAP) == ""
    assert format_notes_overlay_text("▶ hi", 0) == "▶ hi"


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


def test_wide_first_line_multiline_ships_full_line_not_truncated_ellipsis():
    first = "x" * 38
    raw = (
        f"📝 notes 1/1\n▶ {first}{COLLAPSED_MULTILINE_PENDING}\n"
        "↑↓-move x-expand esc-close"
    )
    shipped = format_notes_overlay_text(raw, 40)
    selected = next(line for line in shipped.splitlines() if line.startswith("▶ "))
    assert selected == f"▶ {first}"
    assert not selected.endswith("…")
    assert not selected.endswith(" ...")
    assert "x-expand" in shipped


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


def test_project_prefix_directly_followed_by_priority_marker_colors_both():
    # Regression: the mode layer must emit the priority/overdue marker
    # directly after the six hex digits — a space in between would stop
    # the display layer from recognizing it and leak the raw glyph.
    high_marker = PRIORITY_ROW_MARKERS["high"]
    marked = f"{PROJECT_ROW_MARKER}ff8800{high_marker}▶ ship it"

    plain, markup = notes_overlay_markup(format_notes_overlay_text(marked, 80))

    # The caret stays leftmost and the square sits before the note text.
    assert plain == "▶ ■ ship it"
    assert PROJECT_ROW_MARKER not in markup
    assert high_marker not in markup
    assert '<span foreground="#ff8800">■</span>' in markup
    assert f'<span foreground="{PRIORITY_TEXT_COLORS["high"]}">' in markup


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


def test_project_label_renders_left_of_square_in_project_color():
    row = f"{project_row_prefix('ff8800', 'ACC')}▶ 1 - alpha"

    plain, markup = notes_overlay_markup(format_notes_overlay_text(row, 80))

    # The label sits between the caret and the square, both in the project color.
    assert plain == "▶ ACC ■ 1 - alpha"
    assert PROJECT_ROW_MARKER not in markup
    assert '<span foreground="#ff8800">ACC </span>' in markup
    assert '<span foreground="#ff8800">■</span>' in markup


def test_project_prefix_without_label_is_square_only():
    row = f"{project_row_prefix('00ff00')}▶ do the thing"

    plain, _ = notes_overlay_markup(format_notes_overlay_text(row, 80))

    assert plain == "▶ ■ do the thing"


def test_project_label_is_escaped_for_markup():
    row = f"{project_row_prefix('112233', 'a&b')}  note"

    _plain, markup = notes_overlay_markup(format_notes_overlay_text(row, 80))

    assert "a&amp;b" in markup
    assert "a&b" not in markup


def test_project_square_sits_after_caret_and_indent():
    marker = PROJECT_ROW_MARKER
    selected = f"{marker}00ff00▶ do the thing"
    unselected = f"{marker}0000ff  other thing"

    sel_plain, _ = notes_overlay_markup(format_notes_overlay_text(selected, 80))
    uns_plain, _ = notes_overlay_markup(format_notes_overlay_text(unselected, 80))

    # Caret / indent occupies the leftmost column; the square precedes the text.
    assert sel_plain == "▶ ■ do the thing"
    assert uns_plain == "  ■ other thing"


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


def test_overdue_expanded_continuation_stays_red():
    marked = f"{OVERDUE_ROW_MARKER}▶⤷ {'late ' * 20}"

    formatted = format_notes_overlay_text(marked, 16)
    plain, markup = notes_overlay_markup(formatted)

    assert OVERDUE_ROW_MARKER not in plain
    assert markup.count('<span foreground="#ff4d4d">') == len(plain.splitlines())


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


def test_lighten_hex_color_blends_toward_white():
    assert lighten_hex_color("000000", 0.0) == "000000"
    assert lighten_hex_color("000000", 1.0) == "ffffff"
    assert lighten_hex_color("cc3d3d", 0.0) == "cc3d3d"
    mid = lighten_hex_color("cc3d3d", 0.5)
    assert mid == "e69e9e"
    # Invalid tokens pass through lowercased so markup never raises.
    assert lighten_hex_color("zz", 0.5) == "zz"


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


def test_selected_priority_row_measures_without_marker():
    long = _long_note("sel-")
    shipped = format_notes_overlay_text(
        f"{PRIORITY_ROW_MARKERS['high']}▶ {long}", 200
    )
    assert longest_selected_line(shipped) == f"▶ {long}"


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


def test_horizontal_scroll_offset_zero_when_selected_line_fits():
    long = _long_note("sel-")
    shipped = format_notes_overlay_text(f"▶ {long}", WRAP)
    assert horizontal_scroll_offset_for_selected_line(
        shipped,
        pixels_per_char=PIXELS_PER_CHAR,
        base_max_width_px=BASE_WIDTH,
        monitor_width_px=MONITOR_WIDTH,
    ) == 0


def test_wide_expanded_row_wraps_below_and_never_expands_past_monitor():
    huge_note = "z" * 400
    shipped = format_notes_overlay_text(f"▶⤷ {huge_note}", WRAP)
    # Full note preserved across the marker line and its continuation rows.
    assert huge_note in "".join(
        line[2:] for line in shipped.splitlines() if line[:2] in ("▶ ", "  ")
    )
    assert all(len(line) <= WRAP + 2 for line in shipped.splitlines())
    content = required_content_width_px(
        shipped,
        pixels_per_char=PIXELS_PER_CHAR,
        base_max_width_px=BASE_WIDTH,
    )
    assert content == BASE_WIDTH
    window = notes_overlay_window_width_px(
        shipped,
        content,
        MONITOR_WIDTH,
        pixels_per_char=PIXELS_PER_CHAR,
    )
    assert window <= MONITOR_WIDTH
    offset = horizontal_scroll_offset_for_selected_line(
        shipped,
        pixels_per_char=PIXELS_PER_CHAR,
        base_max_width_px=BASE_WIDTH,
        monitor_width_px=MONITOR_WIDTH,
    )
    assert offset == 0
    assert selected_line_start_visible_in_viewport(offset)
    assert selected_line_visible_in_viewport(
        shipped,
        pixels_per_char=PIXELS_PER_CHAR,
        base_max_width_px=BASE_WIDTH,
        monitor_width_px=MONITOR_WIDTH,
        horizontal_scroll_offset=offset,
    )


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


def _repack_footer_for_test(footer_lines, budget):
    from src.overlay.notes_display import _repack_completion_footer_lines

    return _repack_completion_footer_lines(footer_lines, budget)


def test_hidden_project_row_renders_dimmed_body_with_colored_square():
    row = (
        f"{PROJECT_ROW_MARKER}0a141e{HIDDEN_PROJECT_ROW_MARKER}▶ 1 - alpha"
    )
    plain, markup = notes_overlay_markup(row)
    assert "■ 1 - alpha" in plain
    assert HIDDEN_PROJECT_TEXT_COLOR in markup
    assert 'foreground="#0a141e">■</span>' in markup


def _footer_line_has_intact_project(
    line: str, *, slot: int, name: str, percent: int, done: int, total: int
) -> bool:
    """Return True when one line carries the full slot-name and gauge run."""
    digit = slot % 10
    return f"{digit} - {name}" in line and f"{percent}% {done}/{total}" in line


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


def test_completion_footer_max_line_chars_matches_overlay_wrap_budget():
    monitor_width = 3840
    wrap_px = monitor_width - 2 * 24
    overlay_budget = overlay_wrap_char_count(wrap_px)
    footer_budget = completion_footer_max_line_chars(monitor_width)
    assert footer_budget == overlay_budget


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


def _age_column(line: str) -> int:
    """Return the display column where a rendered row's age token starts."""
    body, age = split_age_suffix(line)
    assert age, f"row carries no age token: {line!r}"
    return row_display_width(body)


def test_age_tokens_share_one_right_aligned_column():
    """Ages line up a fixed gap past the widest age-bearing row, not per row."""
    raw = "\n".join(
        [
            "▶ short" + format_age_suffix("5m"),
            "  a considerably longer note row" + format_age_suffix("3d"),
        ]
    )
    lines = format_notes_overlay_text(raw, 80).split("\n")
    columns = {_age_column(line) for line in lines}
    assert len(columns) == 1
    # The column sits a fixed gap past the longest row, not at the screen edge.
    widest = len("  a considerably longer note row")
    assert columns.pop() == widest + AGE_COLUMN_GAP
    # Tokens are right-aligned inside the field, so they also *end* together.
    assert len({len(line) for line in lines}) == 1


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


def test_age_column_accounts_for_double_wide_emoji_in_the_row():
    """An emoji row pads by cells, not characters, so the ages still line up."""
    emoji_row = "  🔔 note"  # 9 cells, 8 characters
    plain_row = "  xx note"  # 9 cells, 9 characters
    raw = "\n".join(
        [
            emoji_row + format_age_suffix("5m"),
            plain_row + format_age_suffix("3d"),
        ]
    )
    lines = format_notes_overlay_text(raw, 80).split("\n")
    assert len({_age_column(line) for line in lines}) == 1
    # Both rows are the same visible width, so they get the same padding: the
    # emoji line is exactly one *character* shorter. Counting the emoji as one
    # cell (the old behaviour) would have padded it one space further right.
    assert len(lines[0]) == len(lines[1]) - 1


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


def test_age_column_is_pixel_exact_when_a_measure_callable_is_available():
    """Rows whose glyphs are not whole cells still start the age on one column."""
    raw = "\n".join(
        [
            "  🔔 bell note" + format_age_suffix("5m"),
            "  plain ascii note" + format_age_suffix("3d"),
            "  中文 note" + format_age_suffix("2h"),
        ]
    )
    lines = format_notes_overlay_text(raw, 80, measure=_measure_stub).split("\n")
    assert len(lines) == 3
    starts = [_age_start_px(line) for line in lines]
    # Within one pixel: the residual correction absorbs the rounding.
    assert max(starts) - min(starts) <= 1.0
    # Whole-cell padding alone would have missed by whole glyph widths.
    plain = format_notes_overlay_text(raw, 80).split("\n")
    plain_starts = [_age_start_px(line) for line in plain]
    assert max(plain_starts) - min(plain_starts) > 1.0


def test_age_column_falls_back_to_cells_when_measurement_fails():
    """A raising measure callable degrades to the whole-cell layout."""

    def broken(_markup: str) -> float:
        raise RuntimeError("no pango context")

    raw = "\n".join(
        [
            "▶ short" + format_age_suffix("5m"),
            "  a considerably longer note row" + format_age_suffix("3d"),
        ]
    )
    lines = format_notes_overlay_text(raw, 80, measure=broken).split("\n")
    assert lines == format_notes_overlay_text(raw, 80).split("\n")
    assert AGE_PAD_MARKER not in "".join(lines)


def test_age_stays_on_the_note_row_when_the_row_overruns_the_width():
    """An over-wide row is ellipsised so its age still rides the same line."""
    wide = "  " + "x" * 40
    raw = "\n".join([wide + format_age_suffix("9d"), "  tiny" + format_age_suffix("1m")])
    lines = format_notes_overlay_text(raw, 30).split("\n")
    # No extra rows are introduced: the age never spills onto its own line.
    assert len(lines) == 2
    assert split_age_suffix(lines[0])[1] == "9d"
    assert "…" in lines[0]
    # The trimmed row and the short row still share the one age column.
    assert _age_column(lines[0]) == _age_column(lines[1])


def test_age_token_is_not_wrapped_or_truncated_into_the_row_text():
    """The age never eats row text: the row is trimmed to leave room for it."""
    raw = "  " + "y" * 60 + format_age_suffix("7h")
    line = format_notes_overlay_text(raw, 30).split("\n")[0]
    body, _age = split_age_suffix(line)
    assert row_display_width(body) <= 30
    assert AGE_SUFFIX_MARKER not in body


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


def test_age_run_renders_in_grey_markup():
    """The age token is painted with the muted grey age color."""
    rendered = format_notes_overlay_text("  note" + format_age_suffix("2h"), 40)
    plain, markup = notes_overlay_markup(rendered)
    assert AGE_SUFFIX_MARKER not in plain and AGE_SUFFIX_END not in plain
    assert plain.rstrip().endswith("2h")
    assert AGE_TEXT_COLOR.lstrip("#") in markup.replace("#", "")


def test_rows_without_an_age_are_untouched():
    """Rows carrying no age run keep their exact text and column count."""
    raw = "  plain row\n  another"
    assert format_notes_overlay_text(raw, 40) == raw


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


def test_pack_display_columns_fills_row_by_row():
    """Cells read left to right across a row before wrapping to the next row."""
    cells = [f"{index}" for index in range(1, 8)]
    lines = pack_display_columns(cells, columns=3)

    # 7 cells over 3 columns = 3 rows: 1-3, 4-6, 7.
    assert len(lines) == 3
    assert lines[0].split() == ["1", "2", "3"]
    assert lines[1].split() == ["4", "5", "6"]
    assert lines[2].split() == ["7"]


def test_pack_display_columns_aligns_on_marker_free_width():
    """Padding ignores inline color markers, so squares line up."""
    marked = f"{PROJECT_ROW_MARKER}ff0000 short"
    lines = pack_display_columns([marked, "x", "a much longer cell", "y"], columns=2)

    assert lines[0].startswith(marked)
    # Both rows put the second column at the same visible offset, even though
    # the first row's leading cell carries an invisible color marker.
    assert row_display_width(lines[0].split("x")[0]) == row_display_width(
        lines[1].split("y")[0]
    )


def test_pack_display_columns_handles_empty_input():
    """No cells means no lines — callers append nothing."""
    assert pack_display_columns([], columns=3) == []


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


def test_row_display_width_counts_the_rendered_project_square():
    """A project prefix renders a square and a space — measure them."""
    from src.overlay.notes_display import (
        notes_overlay_markup,
        project_row_prefix,
        text_display_width,
    )

    row = project_row_prefix("ff0000") + " 1 alpha"
    plain, _markup = notes_overlay_markup(row)

    assert row_display_width(row) == text_display_width(plain)


def test_row_display_width_counts_a_labelled_project_prefix():
    """The optional external label renders too, so it costs cells."""
    from src.overlay.notes_display import (
        notes_overlay_markup,
        project_row_prefix,
        text_display_width,
    )

    row = project_row_prefix("ff0000", "ACC") + " 1 alpha"
    bare = project_row_prefix("ff0000") + " 1 alpha"
    plain, _markup = notes_overlay_markup(row)

    assert row_display_width(row) == text_display_width(plain)
    # The label and its separating space are the whole difference.
    assert row_display_width(row) == row_display_width(bare) + 4


def test_row_display_width_counts_every_inline_project_square():
    """The completion footer packs several squares onto one row."""
    from src.overlay.notes_display import (
        notes_overlay_markup,
        project_row_prefix,
        text_display_width,
    )

    row = (
        "head "
        + project_row_prefix("00ff00", "AB")
        + "beta "
        + project_row_prefix("0000ff")
        + "gamma"
    )
    plain, _markup = notes_overlay_markup(row)

    assert row_display_width(row) == text_display_width(plain)


def test_pack_display_columns_aligns_labelled_and_bare_project_cells():
    """Mixed label/no-label cells still start their next column together."""
    from src.overlay.notes_display import notes_overlay_markup, project_row_prefix

    cells = [
        project_row_prefix("ff0000", "ACC") + " 1 alpha",
        project_row_prefix("00ff00") + " 2 beta",
        project_row_prefix("0000ff") + " 3 gamma",
        project_row_prefix("00ffff", "PP") + " 4 delta",
    ]
    lines = pack_display_columns(cells, columns=2)

    # The second column must begin on one column in the rendered text, whether
    # its row's first cell carried a label (wider prefix) or not.
    starts = []
    for line, second in zip(lines, (cells[1], cells[3])):
        plain, _markup = notes_overlay_markup(line)
        second_plain, _second_markup = notes_overlay_markup(second)
        starts.append(plain.index(second_plain))
    assert starts[0] == starts[1]


def test_fit_column_count_packs_ragged_cells_instead_of_padding_to_the_widest():
    """One long name must not reserve its width in every column."""
    from src.overlay.notes_display import fit_column_count

    cells = ["a" * 30] + [f"{index} b" for index in range(1, 8)]

    # Widest-cell math allows only 3 columns of 30; packing for real fits more
    # because the short cells only ever pay for their own column.
    assert fit_column_count(cells, 100) > 3
    packed = pack_display_columns(cells, width=100)
    assert max(row_display_width(line) for line in packed) <= 100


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


def test_wide_project_footer_keeps_wrapped_rows_left_aligned_before_the_graph():
    """Wrapped project rows share a left edge and preserve project order."""
    from datetime import date

    from src.overlay.notes_display import (
        COMMIT_GRAPH_GRID_CHARS,
        commit_graph_payload,
        format_notes_overlay_text,
    )

    wrap_width = 474
    names = [f"project_with_a_long_name_{index}" for index in range(9)]
    projects = [
        (index + 1, name, "0a141e", 50, 1, 2, 0)
        for index, name in enumerate(names)
    ]
    footer = format_completion_footer(projects, max_line_chars=wrap_width)
    payload = commit_graph_payload(_commit_graph_counts(date.today()))

    wrapped = format_notes_overlay_text(
        "\n".join([payload, *footer]), wrap_width
    )
    graph_start = wrap_width - COMMIT_GRAPH_GRID_CHARS
    statuses = [
        notes_overlay_markup(line)[0][:graph_start]
        for line in wrapped.splitlines()
    ]
    populated = _assert_project_rows_are_left_aligned_in_order(
        statuses, names
    )

    assert len(populated) > 1


def test_project_rows_keep_left_edge_with_different_name_lengths():
    """Different project names do not shift the left edge of wrapped rows."""
    from datetime import date

    from src.overlay.notes_display import (
        COMMIT_GRAPH_GRID_CHARS,
        commit_graph_payload,
        format_notes_overlay_text,
    )

    wrap_width = 474
    names = [
        "CAT", "ProgrammingPrompts", "LinuxConfProjects",
        "Web", "Scripts", "AgentCommandCenter",
    ]
    footer = format_completion_footer(
        [(index + 1, name, "0a141e", 50, 1, 2, 0) for index, name in enumerate(names)],
        max_line_chars=wrap_width,
    )
    payload = commit_graph_payload(_commit_graph_counts(date.today()))
    wrapped = format_notes_overlay_text("\n".join([payload, *footer]), wrap_width)
    graph_start = wrap_width - COMMIT_GRAPH_GRID_CHARS
    statuses = [
        notes_overlay_markup(line)[0][:graph_start]
        for line in wrapped.splitlines()
    ]
    _assert_project_rows_are_left_aligned_in_order(statuses, names)


def test_many_projects_remain_left_aligned_and_ordered_before_the_graph():
    """Every project stays in order when the status footer wraps many rows."""
    from datetime import date

    from src.overlay.notes_display import (
        COMMIT_GRAPH_GRID_CHARS,
        commit_graph_payload,
        format_notes_overlay_text,
    )

    wrap_width = 474
    names = [f"project_{index:02d}_with_a_long_name" for index in range(23)]
    footer = format_completion_footer(
        [(index + 1, name, "0a141e", 50, 1, 2, 0) for index, name in enumerate(names)],
        max_line_chars=wrap_width,
    )
    payload = commit_graph_payload(_commit_graph_counts(date.today()))
    wrapped = format_notes_overlay_text("\n".join([payload, *footer]), wrap_width)
    graph_start = wrap_width - COMMIT_GRAPH_GRID_CHARS
    statuses = [
        notes_overlay_markup(line)[0][:graph_start]
        for line in wrapped.splitlines()
    ]
    _assert_project_rows_are_left_aligned_in_order(statuses, names)


def test_project_status_gauge_uses_compact_width():
    footer = format_completion_footer(
        [(1, "alpha", "0a141e", 50, 1, 2, 0)], max_line_chars=100
    )
    plain, _markup = notes_overlay_markup(footer[0])

    assert "████░░░░ 50% 1/2" in plain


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


def test_week_token_counter_headers_remain_plain_text():
    from datetime import date
    from src.overlay.notes_display import _commit_graph_lines
    lines = _commit_graph_lines({}, token_counts={"2026-09-07": 1_000_000},
                                weeks=2, end_date=date(2026, 9, 9))
    plain, markup = notes_overlay_markup(lines[0])
    assert plain.split() == ["37", "1.0M", "36", "0K"]
    assert "background" not in markup
    assert markup == plain


def test_prompt_history_counter_uses_a_distinct_protocol_marker():
    """History styling must not reuse another overlay feature's wire token."""
    from src.overlay import notes_display

    marker = notes_display.PROMPT_HISTORY_COUNTER_ROW_MARKER
    other_markers = {
        name: value for name, value in vars(notes_display).items()
        if name != 'PROMPT_HISTORY_COUNTER_ROW_MARKER'
        and name.endswith(('MARKER', 'END')) and isinstance(value, str)
    }
    assert marker not in other_markers.values(), other_markers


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


def test_acc_session_label_stays_at_right_edge_of_its_alert_row():
    """Keep a completion session label on the same row at the right edge.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.overlay.notes_display import format_notes_overlay_text, notes_overlay_markup

    raw = "\ue010653316▶ dependent task\ue090! Research agent\ue091"
    rendered = format_notes_overlay_text(raw, 40)
    plain, markup = notes_overlay_markup(rendered)
    assert plain.count("\n") == 0
    assert plain.rstrip().endswith("! Research agent")
    assert "dependent" in plain
    assert "\ue090" not in rendered and "\ue091" not in rendered
    assert 'background="#3e203d"' in markup
    assert '! Research agent' in markup
    print(None)


def test_acc_session_popup_escapes_markup_and_keeps_long_note_on_one_line():
    """Keep a long note and untrusted session title safe in one alert row.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.overlay.notes_display import format_notes_overlay_text, notes_overlay_markup

    raw = "\ue010653316▶ A long task that needs to be truncated in this row\ue090! <agent & session>\ue091"
    formatted = format_notes_overlay_text(raw, 40)
    plain, markup = notes_overlay_markup(formatted)
    assert "\n" not in plain
    assert plain.rstrip().endswith("! <agent & session>")
    assert "&lt;agent &amp; session&gt;" in markup
    assert "<agent & session>" not in markup
    print(None)
