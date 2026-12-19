"""Measure review controls in a real, invisible GTK popup."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

pytest.importorskip("gi")
import cairo
from src.overlay.overlay_window import SequenceOverlayWindow
from src.overlay.review_button import CODE_REVIEW_OVERLAY_COLOR, EDITOR_BUTTON
from tests.test_code_review_controller import _controller


@pytest.mark.parametrize("size", [(1040, 620), (540, 960)])
def test_review_controls_stay_at_bottom(tmp_path, size):
    """Keep actions visible across short and overflowing review updates.
    Parameters: tmp_path - isolated review project; size - fixed GTK viewport.
    Returns: None.
    """
    print(f"{tmp_path=} {size=}")
    controller, overlay, *_ = _controller(tmp_path)
    controller.open()
    frame = overlay.last_text()
    popup = SequenceOverlayWindow()
    popup._window.set_opacity(0)
    try:
        popup.set_color(CODE_REVIEW_OVERLAY_COLOR)
        popup.set_review_limits(size)
        positions = []
        for extra in ("", "diff row\n" * 100, ""):
            popup.set_text(extra + frame)
            popup.show()
            popup._drain_gtk_events()
            popup._window.check_resize()
            assert tuple(popup._window.get_size()) == size
            rect = next(r for r, action in popup._history_code_rectangles() if action == b"review-editor")
            assert size[1] // 2 < rect.y < size[1]
            positions.append(rect.y)
            _, x, y = popup._window.get_window().get_origin()
            event = SimpleNamespace(button=1, x_root=x + rect.x + 1, y_root=y + rect.y + 1)
            with patch("src.overlay.overlay_window.request_review_action", return_value=True) as send:
                assert popup._on_history_code_click(popup._window, event)
                send.assert_called_once_with(b"review-editor")
            footer = popup._review_footer
            assert EDITOR_BUTTON in footer.get_text()
            assert "PgUp" in footer.get_text()
            assert "PgUp" not in popup._label.get_text()
            assert footer.translate_coordinates(popup._window, 0, 0)[1] + footer.get_allocated_height() == size[1]
            assert footer.get_layout().get_pixel_size()[0] <= size[0]

            # Sample the left gutter through body, empty space and hotkeys.
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, *size)
            popup._window.get_child().draw(cairo.Context(surface))
            pixels = surface.get_data().cast("I")
            gutter = {pixels[y * size[0] + 4] for y in range(12, size[1] - 12)}
            assert len(gutter) == 1
            assert next(iter(gutter)) >> 24 > 230
            # Confirm the bottom row contains painted text inside the shared frame.
            bottom = pixels[size[0] * (size[1] - 22):size[0] * (size[1] - 6)]
            assert any(pixel & 0xff > 180 for pixel in bottom)
            assert pixels[0] != pixels[size[0] * 12 + 4]
        assert len(set(positions)) == 1
        popup.set_review_limits(None)
        popup.set_text("ordinary overlay")
        assert not footer.get_visible()
    finally:
        popup.destroy()
    print(None)
