"""Unit tests for pure overlay placement geometry."""

from src.overlay.overlay_placement import centered_top_left, corner_top_left


def test_centered_top_left_without_bounds():
    assert centered_top_left(
        center_x=350,
        center_y=240,
        window_width=120,
        window_height=40,
    ) == (290, 220)


def test_centered_top_left_clamps_wide_window():
    assert centered_top_left(
        center_x=350,
        center_y=240,
        window_width=700,
        window_height=400,
        bounds=(100, 90, 500, 300),
    ) == (100, 90)


def test_corner_top_left_bottom_left():
    margin = 24
    assert corner_top_left(
        position="bottom-left",
        window_width=120,
        window_height=40,
        bounds=(100, 90, 500, 300),
        margin=margin,
    ) == (100 + margin, 90 + 300 - 40 - margin)


def test_corner_top_left_clamps_oversized_window_width():
    margin = 24
    max_width = 500 - 2 * margin
    x, y = corner_top_left(
        position="top-right",
        window_width=900,
        window_height=40,
        bounds=(100, 90, 500, 300),
        margin=margin,
    )
    assert x == 100 + 500 - max_width - margin
    assert y == 90 + margin

def test_pointer_within_rect_inside_and_edges():
    from src.overlay.overlay_placement import pointer_within_rect

    kwargs = dict(x=100, y=50, width=200, height=80)
    assert pointer_within_rect(150, 60, **kwargs)
    assert pointer_within_rect(100, 50, **kwargs)  # top-left inclusive
    assert not pointer_within_rect(300, 60, **kwargs)  # right edge exclusive
    assert not pointer_within_rect(150, 130, **kwargs)  # bottom edge exclusive
    assert not pointer_within_rect(99, 60, **kwargs)
    assert not pointer_within_rect(150, 49, **kwargs)


def test_pointer_within_rect_degenerate_rect_contains_nothing():
    from src.overlay.overlay_placement import pointer_within_rect

    assert not pointer_within_rect(100, 50, x=100, y=50, width=0, height=80)
    assert not pointer_within_rect(100, 50, x=100, y=50, width=200, height=-1)


def test_hover_opacity_dims_only_while_inside():
    from src.overlay.overlay_placement import HOVER_DIM_OPACITY, hover_opacity

    kwargs = dict(x=100, y=50, width=200, height=80)
    assert hover_opacity(150, 60, **kwargs) == HOVER_DIM_OPACITY
    assert hover_opacity(50, 60, **kwargs) == 1.0
    assert hover_opacity(150, 60, dim_opacity=0.3, **kwargs) == 0.3
