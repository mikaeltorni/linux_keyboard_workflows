"""Focused tests for pure review-overlay helpers."""

import hashlib
import os

from src.overlay.review_button import review_address, review_inset


def test_review_address_uses_sha256_of_runtime_path():
    """Derive distinct abstract socket names from the runtime path bytes.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    addresses = []
    for runtime in ["/run/user/1000", "/tmp/review-📝"]:
        expected = "\0acc-terminal-review-" + hashlib.sha256(os.fsencode(runtime)).hexdigest()
        address = review_address(runtime)
        assert address == expected
        addresses.append(address)
    assert len(set(addresses)) == 2
    print(None)


def test_review_inset_preserves_offset_floor_rounding():
    """Keep exact rounding for ordinary, negative and arbitrary-precision input.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    cases = [
        (0, 0),
        (24, 0),
        (25, 1),
        (74, 1),
        (75, 2),
        (1920, 38),
        (1080, 22),
        (-26, -1),
        (-76, -2),
    ]
    for pixels, expected in cases:
        assert review_inset(pixels) == expected, f"pixels={pixels}"
    large_cases = (10**40 + 7, -(10**40 + 7), 2**160 + 3, -(2**160 + 3))
    assert all(abs(pixels) > 2**128 for pixels in large_cases)
    for pixels in large_cases:
        expected = (pixels + 25) // 50  # Independent Python arbitrary-precision oracle.
        assert review_inset(pixels) == expected, f"pixels={pixels}"
    print(None)
