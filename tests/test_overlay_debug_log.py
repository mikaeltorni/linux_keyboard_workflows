"""Tests for bounded opt-in overlay protocol diagnostics."""

from src.overlay.debug_log import append_debug_line


def test_debug_log_truncates_before_exceeding_its_bound(tmp_path):
    """Long-running overlay diagnostics must not grow without limit."""
    path = tmp_path / "overlay_debug.log"

    for index in range(20):
        append_debug_line(path, f"line-{index:02d}-xxxxxxxx\n", max_bytes=100)

    text = path.read_text(encoding="utf-8")
    assert path.stat().st_size <= 100
    assert "line-19" in text
    assert path.stat().st_mode & 0o777 == 0o600
