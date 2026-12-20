"""Headless checks of the exact meter rectangles and their Pango text offsets."""
from types import SimpleNamespace
import pytest
from src.overlay.token_meter import extract_token_meter_regions, paint_token_meter_regions
from src.overlay.notes_display import notes_overlay_markup, _commit_graph_lines
from datetime import date


def test_graph_meter_markup_reaches_pixel_renderer_including_future_rows():
    lines = _commit_graph_lines({}, token_counts={"2026-09-06": 1_000_000,
                                                "2026-08-30": 100_000},
                                weeks=3, end_date=date(2026, 9, 9))
    plain, markup = notes_overlay_markup("\n".join(lines))
    clean, regions = extract_token_meter_regions(markup)
    assert "#164e63" not in clean
    assert sum(region.fraction for region in regions) == pytest.approx(7.7, abs=.0001)
    assert len([r for r in regions if r.fraction == 1]) == 7
    assert len([r for r in regions if 0 < r.fraction < 1]) == 1
    texts = [plain.encode()[r.start:r.end].decode() for r in regions]
    assert all(len(text) == 5 for text in texts)
    assert texts.count(" 1.0M") == 1
    assert "100K" in plain  # Daily labels remain visible above a low weekly fill.
    assert 'foreground="#f5f5f5"' in clean


def test_meter_offsets_use_utf8_bytes_and_reset_without_a_graph():
    clean, regions = extract_token_meter_regions(
        '★ <span background="#164e63" background_alpha="32768">abc</span>')
    assert (regions[0].start, regions[0].end) == (4, 7)
    assert extract_token_meter_regions('<span foreground="#fff">normal</span>')[1] == []


def test_pixel_paint_preserves_ten_percent_and_tiny_nonzero_fill():
    class Layout:
        def index_to_pos(self, index):
            return SimpleNamespace(x=index*10*1024, y=20*1024, height=30*1024)
    class Context:
        def set_source_rgba(self, *args): pass
        def rectangle(self, *args): self.rectangles.append(args)
        def fill(self): pass
        def save(self): pass
        def restore(self): pass
    context = Context(); context.rectangles = []
    _, regions = extract_token_meter_regions(
        '<span background="#164e63" background_alpha="45875">abc</span>'
        '<span background="#164e63" background_alpha="00001">abc</span>')
    paint_token_meter_regions(context, Layout(), regions, 8, 4)
    assert context.rectangles[0] == pytest.approx((8, 33, 30, 21), abs=.001)
    assert context.rectangles[1] == (38, 53, 30, 1)


def test_project_graph_public_expansion_scales_only_the_weeks_that_fit():
    from src.overlay.notes_display import expand_commit_graph_row_lines
    from src.overlay.commit_graph import COMMIT_GRID_CELL_STRIDE, COMMIT_GRID_LABEL_STRIDE
    tokens = {"2026-09-06": 100_000, "2026-08-30": 100_000,
              "2026-08-23": 100_000, "2026-08-16": 100_000,
              "2026-08-09": 1_000_000}
    width = COMMIT_GRID_LABEL_STRIDE + 4 * COMMIT_GRID_CELL_STRIDE
    lines = expand_commit_graph_row_lines({}, token_counts=tokens, indent=0,
                                          wrap_char_count=width, end_date=date(2026, 9, 9))
    plain, markup = notes_overlay_markup("\n".join(lines))
    clean, regions = extract_token_meter_regions(markup)
    assert len(regions) == 28
    assert all(region.fraction == 1 for region in regions)
    assert all(len(line) <= width for line in plain.splitlines())
    # The counter introduced in the earlier Feature remains visible.
    assert plain.splitlines()[0].split() == ["37", "100K", "36", "100K", "35", "100K", "34", "100K"]


def test_meter_color_keeps_light_text_readable_even_over_a_white_background():
    def luminance(rgb):
        channels = [v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4 for v in rgb]
        return sum(a*b for a, b in zip(channels, (.2126, .7152, .0722)))
    background = [(value/255)*.93 + .07 for value in (22, 78, 99)]
    foreground = [245/255] * 3
    assert (luminance(foreground)+.05)/(luminance(background)+.05) >= 4.5


def test_partial_meter_pixels_are_anchored_to_the_bottom_edge():
    from src.overlay.token_meter import TokenMeterRegion
    class Layout:
        def index_to_pos(self, index):
            return SimpleNamespace(x=index*10*1024, y=20*1024, height=30*1024)
    class Context:
        def set_source_rgba(self, *args): pass
        def rectangle(self, *args): self.rectangles.append(args)
        def fill(self): pass
        def save(self): pass
        def restore(self): pass
    context = Context(); context.rectangles = []
    paint_token_meter_regions(context, Layout(), [TokenMeterRegion(0, 3, .7),
                                                 TokenMeterRegion(3, 6, 1e-12)], 8, 4)
    assert context.rectangles == [(8, 33, 30, 21), (38, 53, 30, 1)]
    assert all(y+height == 54 for x, y, width, height in context.rectangles)


def test_weekly_headers_are_plain_and_meter_regions_only_cover_token_fields():
    from src.overlay.commit_graph import COMMIT_GRID_TOKEN_WIDTH
    from src.overlay.notes_display import COMMIT_CELL_MARKER
    lines = _commit_graph_lines({"2026-09-06": 4},
        star_counts={"2026-09-06": 2},
        token_counts={"2026-09-06": 1_000_000, "2026-08-30": 100_000},
        weeks=3, end_date=date(2026, 9, 9))
    header, header_markup = notes_overlay_markup(lines[0])
    assert header.split() == ["37", "1.0M", "36", "100K", "35", "0K"]
    assert "background" not in header_markup
    assert COMMIT_CELL_MARKER not in lines[0]
    plain, markup = notes_overlay_markup("\n".join(lines))
    clean, regions = extract_token_meter_regions(markup)
    assert all(len(plain.encode()[r.start:r.end].decode()) == COMMIT_GRID_TOKEN_WIDTH
               for r in regions)
    assert all("★" not in plain.encode()[r.start:r.end].decode() for r in regions)
    assert len(regions) == 8
    assert sum(r.fraction for r in regions) == pytest.approx(7.7, abs=.0001)
    assert "★2" in plain


def test_time_meter_paints_a_translucent_violet_background():
    """Use distinct and subdued paint for the left meter behind labels.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from unittest.mock import MagicMock

    markup = '<span background="#6e599e" background_alpha="65535">37h06</span>'
    clean, regions = extract_token_meter_regions(markup)
    assert "#6e599e" not in clean and "37h06" in clean
    context = MagicMock()
    layout = SimpleNamespace(index_to_pos=lambda index: SimpleNamespace(
        x=index * 1024, y=0, height=12 * 1024,
    ))
    paint_token_meter_regions(context, layout, regions, 0, 0)
    context.set_source_rgba.assert_called_once_with(110 / 255, 89 / 255, 158 / 255, .62)
    context.rectangle.assert_called_once_with(0, 0, 5, 12)
    print(None)


def test_browse_meters_walk_the_layout_once_and_handle_end_of_text():
    """Place multiple meters after a long note without rescanning its glyphs.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from unittest.mock import MagicMock
    from src.overlay.token_meter import TokenMeterRegion

    # A long preceding run, two adjacent meters, then end of layout.
    iterator = MagicMock()
    prefix = SimpleNamespace(item=SimpleNamespace(offset=0, length=1000))
    meters = SimpleNamespace(item=SimpleNamespace(offset=1000, length=6))
    iterator.next_run.side_effect = [True, False]
    iterator.next_char.side_effect = [True] * 5
    iterator.get_run_readonly.side_effect = lambda: meters if iterator.next_run.called else prefix
    iterator.get_index.side_effect = lambda: (
        1000 + iterator.next_char.call_count if iterator.next_run.called else 0
    )
    rect = lambda index: SimpleNamespace(x=(index - 1000) * 10240, y=0, height=20480)
    iterator.get_char_extents.side_effect = lambda: rect(iterator.get_index())
    layout = MagicMock()
    layout.get_iter.return_value = iterator
    layout.index_to_pos.side_effect = rect
    context = MagicMock()
    regions = [TokenMeterRegion(1000, 1003, .5), TokenMeterRegion(1003, 1006, 1)]
    paint_token_meter_regions(context, layout, regions, 8, 4)
    assert [call.args for call in context.rectangle.call_args_list] == [
        (8, 14, 30, 10), (38, 4, 30, 20)
    ]
    assert layout.index_to_pos.call_count <= 1
    print(None)
