"""Focused tests for pure review-overlay helpers."""

import hashlib
import os

from src.overlay.review_button import review_address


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
