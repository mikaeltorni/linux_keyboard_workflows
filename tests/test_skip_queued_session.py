"""Ctrl+Enter skips one CLI session of the taskbar's review batch."""

from dataclasses import replace

from evdev import ecodes
import pytest

from src.code_review.progress import Totals
from src.code_review.session_review import SessionPatch
from tests.test_skip_queued_reviews import _press, _press_skip_all, batch  # noqa: F401


def _skip(batch, enter=ecodes.KEY_ENTER):
    """Press the session skip chord.

    Parameters: batch - open taskbar batch; enter - Enter variant.
    Returns: None.
    """
    print(f"batch={batch} enter={enter}")
    _press(batch.router, ecodes.KEY_LEFTCTRL, enter)
    print(None)


def _add_patch(batch):
    """Give the visible session a second patch.

    Parameters: batch - open taskbar batch.
    Returns: the first and second candidates.
    """
    print(f"batch={batch}")
    first = batch.reviewer._push_candidate
    second = replace(first, identity="extra", project_name="Extra", review_head="extra", delivery_head="extra")
    batch.reviewer._session_plan.patches.append(SessionPatch(second, Totals(), ()))
    print((first, second))
    return first, second


@pytest.mark.parametrize("enter", [ecodes.KEY_ENTER, ecodes.KEY_KPENTER])
def test_each_press_skips_one_session_and_opens_the_next(batch, enter):
    """Advance without a confirmation and close after the last session.

    Parameters: batch - open taskbar batch; enter - Enter variant.
    Returns: None.
    """
    print(f"batch={batch} enter={enter}")
    first = batch.reviewer._push_candidate
    assert "Ctrl+Enter skip this session" in batch.reviewer.overlay.last_text()
    _skip(batch, enter)
    assert [call.args[0] for call in batch.save.call_args_list] == [first]
    assert batch.save.call_args.kwargs["publish"] is False
    assert batch.reviewer.active
    assert batch.reviewer._push_candidate != first
    assert "Queued review 2/2" in batch.reviewer.overlay.last_text()
    _skip(batch, enter)
    assert batch.save.call_count == 2
    assert not batch.reviewer.active
    assert len(batch.workers) == 1
    batch.workers.pop()()
    assert batch.publish.call_count == 2
    print(None)


def test_every_patch_of_the_session_is_skipped_together(batch):
    """Request both patches of one session with a single press.

    Parameters: batch - open taskbar batch.
    Returns: None.
    """
    print(f"batch={batch}")
    first, second = _add_patch(batch)
    _skip(batch)
    assert [call.args[0] for call in batch.save.call_args_list] == [first, second]
    assert "Queued review 2/2" in batch.reviewer.overlay.last_text()
    _press_skip_all(batch.router)
    assert "request pushes for 1 repository" in batch.reviewer.overlay.last_text()
    print(None)


def test_failed_save_keeps_only_the_failed_patch_for_retry(batch):
    """Stay on the session, name the failure and retry without duplicates.

    Parameters: batch - open taskbar batch.
    Returns: None.
    """
    print(f"batch={batch}")
    first, second = _add_patch(batch)
    batch.save.side_effect = [None, RuntimeError("offline")]
    _skip(batch)
    text = batch.reviewer.overlay.last_text()
    assert "Queued review 1/2" in text and "Extra: offline" in text
    assert batch.reviewer._push_candidate == second
    batch.save.reset_mock(side_effect=True)
    _skip(batch)
    assert [call.args[0] for call in batch.save.call_args_list] == [second]
    assert "Queued review 2/2" in batch.reviewer.overlay.last_text()
    print(None)


def test_skip_works_while_loading_and_ignores_repeats(batch):
    """Queue one save for a loading review, however often the chord is pressed.

    Parameters: batch - open taskbar batch.
    Returns: None.
    """
    print(f"batch={batch}")
    reviewer, queued = batch.reviewer, []
    reviewer.loading = True
    reviewer._submit = lambda work, name="": queued.append((name, work))
    _skip(batch)
    _skip(batch)
    skips = [work for name, work in queued if name == "review-skip-session"]
    assert len(skips) == 1
    batch.save.assert_not_called()
    skips[0]()
    assert batch.save.call_count == 1
    assert reviewer._batch_position == (2, 2)
    print(None)
