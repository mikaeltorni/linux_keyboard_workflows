"""Public contract tests for overlay CSS rgba formatting."""

import pytest

from src.overlay.css_color import css_rgba


def test_css_rgba_uses_default_alpha():
    """Format an overlay color with the default opacity.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert css_rgba((150, 82, 12)) == "rgba(150, 82, 12, 0.94)"
    print(None)


@pytest.mark.parametrize(
    ("rgb", "alpha", "expected"),
    [
        ((20, 45, 65), 0.94, "rgba(20, 45, 65, 0.94)"),
        ((0, 0, 0), 0.0, "rgba(0, 0, 0, 0.0)"),
        ((255, 128, 1), 1.0, "rgba(255, 128, 1, 1.0)"),
        (
            (-1, 2**80, 7),
            1e-07,
            "rgba(-1, 1208925819614629174706176, 7, 1e-07)",
        ),
        ((9, 8, 7), 1e20, "rgba(9, 8, 7, 1e+20)"),
        ((1, 2, 3, 4), 0.5, "rgba(1, 2, 3, 0.5)"),
    ],
)
def test_css_rgba_preserves_value_text(rgb, alpha, expected):
    """Preserve Python channel and alpha text at public boundaries.
    Parameters: rgb - channel tuple; alpha - explicit opacity; expected - independent CSS text.
    Returns: None.
    """
    print(f"rgb={rgb!r} alpha={alpha!r} expected={expected!r}")
    assert css_rgba(rgb, alpha) == expected
    print(None)


@pytest.mark.parametrize(
    ("rgb", "error_type"),
    [(None, TypeError), ((1, 2), IndexError)],
)
def test_css_rgba_preserves_missing_channel_errors(rgb, error_type):
    """Reject missing channels with the original Python exception type.
    Parameters: rgb - malformed channel value; error_type - required exception class.
    Returns: None.
    """
    print(f"rgb={rgb!r} error_type={error_type.__name__}")
    with pytest.raises(error_type):
        css_rgba(rgb)
    print(None)
