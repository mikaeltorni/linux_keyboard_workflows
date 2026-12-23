"""Contract of the ordered notes key router."""

from src.hotkey.notes_key_routing import UNHANDLED, route_key


def test_first_decision_wins_and_none_is_a_decision():
    """Only UNHANDLED may let the next handler see the key.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    skip = lambda controller, key: UNHANDLED
    none = lambda controller, key: None
    echo = lambda controller, key: (controller, key)
    assert route_key("notes", (skip, echo, none), "key") == ("notes", "key")
    assert route_key("notes", (skip, none, echo), "key") is None
    assert route_key("notes", (skip,), "key") == (False, None, None)
    assert route_key("notes", (skip,), "key", default=UNHANDLED) is UNHANDLED
    print(None)
