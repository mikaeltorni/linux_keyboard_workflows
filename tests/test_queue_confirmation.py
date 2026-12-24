"""Queued changes without files share one final push confirmation."""

from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

from evdev import ecodes
import pytest

from src.code_review.progress import review_plan
from tests.test_skip_queued_reviews import _press, batch  # noqa: F401


def _open(batch, *extra_empty):
    """Reopen the batch with Lower already skipped.

    Parameters: batch - open taskbar batch; extra_empty - further skipped candidates.
    Returns: None.
    """
    print(f"batch={batch} extra_empty={len(extra_empty)}")
    batch.reviewer.close()
    upper = replace(batch.items["/upper"], review_base="base")
    lower = replace(batch.items["/lower"], walkthrough=("base", "base", 0))
    # Git boundary: one changed file for the normal review.
    runner = Mock(return_value=SimpleNamespace(stdout="1\t0\ta.txt\0", returncode=0))
    plans = review_plan((lower, *extra_empty, upper), runner)
    batch.notes._batch_submissions = {}
    batch.notes._open_queued_patch(plans, len(plans))
    print(None)


def _extra(batch):
    """Build a second skipped change in the Lower project.

    Parameters: batch - open taskbar batch.
    Returns: the candidate.
    """
    print(f"batch={batch}")
    result = replace(batch.items["/lower"], review_head="second", delivery_head="second",
                     walkthrough=("base", "base", 0))
    print(result)
    return result


@pytest.mark.parametrize("key", [ecodes.KEY_ENTER, ecodes.KEY_KPENTER, ecodes.KEY_P])
def test_empty_changes_share_one_final_confirmation(batch, key):
    """Walk only real files, then approve every empty change with one key.

    Parameters: batch - open taskbar batch; key - confirmation key.
    Returns: None.
    """
    print(f"batch={batch} key={key}")
    _open(batch, _extra(batch))
    text = batch.reviewer.overlay.last_text()
    assert "Queued review 1/2" in text and "Upper" in text
    _press(batch.router, ecodes.KEY_LEFTCTRL, ecodes.KEY_ENTER)
    text = batch.reviewer.overlay.last_text()
    assert "Queued review 2/2" in text and "2 changes with no files left to review" in text
    assert "No files left to walk through" not in text
    assert "Lower" in text and "second" in text
    assert [call.args[0].review_head for call in batch.save.call_args_list] == ["upper"]
    _press(batch.router, key)
    assert [call.args[0].review_head for call in batch.save.call_args_list] == ["upper", "lower", "second"]
    assert not batch.reviewer.active
    print(None)


def test_escape_leaves_empty_changes_unapproved(batch):
    """End the review from the confirmation without requesting a push.

    Parameters: batch - open taskbar batch.
    Returns: None.
    """
    print(f"batch={batch}")
    _open(batch)
    _press(batch.router, ecodes.KEY_LEFTCTRL, ecodes.KEY_ENTER)
    batch.save.reset_mock()
    _press(batch.router, ecodes.KEY_ESC)
    batch.save.assert_not_called()
    assert not batch.reviewer.active
    print(None)


def test_failed_request_stays_on_the_confirmation(batch):
    """Name a failed save and retry only that change.

    Parameters: batch - open taskbar batch.
    Returns: None.
    """
    print(f"batch={batch}")
    _open(batch, _extra(batch))
    _press(batch.router, ecodes.KEY_LEFTCTRL, ecodes.KEY_ENTER)
    batch.save.side_effect = [None, RuntimeError("offline")]
    _press(batch.router, ecodes.KEY_ENTER)
    text = batch.reviewer.overlay.last_text()
    assert "1 change with no files" in text and "Lower: offline" in text
    batch.save.reset_mock(side_effect=True)
    _press(batch.router, ecodes.KEY_ENTER)
    assert [call.args[0].review_head for call in batch.save.call_args_list] == ["second"]
    print(None)


def test_unreadable_change_keeps_its_own_page(batch):
    """Never treat a failed Git measurement as an empty change.

    Parameters: batch - open taskbar batch.
    Returns: None.
    """
    print(f"batch={batch}")
    unreadable = replace(batch.items["/upper"], review_base="base")
    plans = review_plan((unreadable,), Mock(side_effect=OSError("git")))
    assert [plan.confirm_only for plan in plans] == [False]
    print(None)
