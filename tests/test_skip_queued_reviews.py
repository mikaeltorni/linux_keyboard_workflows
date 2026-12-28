"""Ctrl+Left Alt+Enter skips the taskbar's whole review batch after two confirmations."""

from types import SimpleNamespace
from unittest.mock import Mock

from evdev import ecodes
import pytest

from src.hotkey import notes_mode_push as module
from src.hotkey.notes_mode_push import NotesPushMixin
from src.notes.job_panel import JobPanel
from src.notes.job_queue import BackgroundJob, JobQueue, KIND_REPO_PUSH
from src.notes.project_unpushed import UnpushedPushCandidate
from tests.test_code_review_controller import _controller
from tests.test_event_router_notes_support import _event, _router


@pytest.fixture
def batch(tmp_path, monkeypatch):
    """Open a two-project taskbar batch behind the real key router.

    Parameters: tmp_path - isolated checkout; monkeypatch - Git boundary replacement.
    Returns: router, reviewer, candidates, save, publish, workers and notes in one namespace.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    for name in ("XDG_STATE_HOME", "ACC_TRACKER_STATE_DIR", "KBW_NOTES_FILE"):
        monkeypatch.setenv(name, str(tmp_path / name.lower()))
    items = {
        f"/{name}": UnpushedPushCandidate(
            identity=name, commits=(), visibility="unknown", repo_path=f"/{name}",
            delivery_repo=f"/{name}", project_name=name.title(), branch_name="main",
            count=1, delivery_head=name, review_head=name,
        )
        for name in ("upper", "lower")
    }
    monkeypatch.setattr(module, "queued_review_candidates", lambda path, **kwargs: (items[path],), raising=False)
    save, publish = Mock(), Mock(return_value="Pushed")
    monkeypatch.setattr(module, "request_review_push", save)
    monkeypatch.setattr(module, "advance_saved_submission", publish)
    panel = JobPanel(None, JobQueue())
    panel.sync_review_push = Mock()
    panel.review_push_jobs.update({path: BackgroundJob(path, KIND_REPO_PUSH, path) for path in items})
    reviewer = _controller(tmp_path)[0]
    reviewer.repository.load_unpushed_workspace = Mock(return_value=reviewer.repository.workspace)
    workers = []
    notes = NotesPushMixin()
    notes.active = False
    notes.review_controller = reviewer
    notes.job_coordinator = SimpleNamespace(panel=panel)
    notes._unpushed_push_runner = Mock()
    notes._unpushed_push_thread_runner = workers.append
    notes._notify_unpushed_push = Mock()
    router = _router(tmp_path, notes=["a"])[0]
    router._review = reviewer
    notes.open_queued_push_review()
    workers.pop()()
    result = SimpleNamespace(
        router=router, reviewer=reviewer, items=items, save=save, publish=publish, workers=workers, notes=notes,
    )
    print(result)
    return result


def _press(router, *codes):
    """Press a chord in order and release it in reverse.

    Parameters: router - real event router; codes - physical keys.
    Returns: None.
    """
    print(f"router={router} codes={codes}")
    for code in codes:
        router.route(_event(code, 1))
    for code in reversed(codes):
        router.route(_event(code, 0))
    print(None)


def _press_skip_all(router, enter=ecodes.KEY_ENTER):
    """Press the skip-all chord.

    Parameters: router - real event router; enter - Enter variant.
    Returns: None.
    """
    print(f"router={router} enter={enter}")
    _press(router, ecodes.KEY_LEFTCTRL, ecodes.KEY_LEFTALT, enter)
    print(None)


@pytest.mark.parametrize("enter", [ecodes.KEY_ENTER, ecodes.KEY_KPENTER])
def test_two_confirmations_skip_every_queued_review(batch, enter):
    """Request each queued push only after the second plain Enter.

    Parameters: batch - open taskbar batch; enter - Enter variant.
    Returns: None.
    """
    print(f"batch={batch} enter={enter}")
    assert "Ctrl+Left Alt+Enter" in batch.reviewer.overlay.last_text()
    _press_skip_all(batch.router, enter)
    first = batch.reviewer.overlay.last_text()
    assert "Skip all 2 queued reviews" in first and "(1/2)" in first
    assert "Upper" in first and "Lower" in first
    _press_skip_all(batch.router, enter)
    assert batch.reviewer.overlay.last_text() == first
    _press(batch.router, enter)
    assert "(2/2)" in batch.reviewer.overlay.last_text()
    batch.save.assert_not_called()
    _press(batch.router, enter)
    assert {call.args[0].project_name for call in batch.save.call_args_list} == {"Upper", "Lower"}
    assert all(call.kwargs["publish"] is False for call in batch.save.call_args_list)
    assert not batch.reviewer.active
    assert len(batch.workers) == 1
    batch.workers.pop()()
    assert batch.publish.call_count == 2
    print(None)


@pytest.mark.parametrize("confirmed", [0, 1])
@pytest.mark.parametrize("cancel", [ecodes.KEY_ESC, ecodes.KEY_LEFT, ecodes.KEY_BACKSPACE])
def test_cancel_returns_to_the_open_review(batch, confirmed, cancel):
    """Cancel at either confirmation without saving or closing anything.

    Parameters: batch - open taskbar batch; confirmed - confirmations given; cancel - cancel key.
    Returns: None.
    """
    print(f"batch={batch} confirmed={confirmed} cancel={cancel}")
    _press_skip_all(batch.router)
    for _ in range(confirmed):
        _press(batch.router, ecodes.KEY_ENTER)
    _press(batch.router, cancel)
    assert batch.reviewer.active
    assert "Queued review 1/2" in batch.reviewer.overlay.last_text()
    batch.save.assert_not_called()
    _press_skip_all(batch.router)
    assert "(1/2)" in batch.reviewer.overlay.last_text()
    print(None)


def test_already_submitted_review_is_not_skipped_again(batch):
    """Count only what is still queued after one normal submission.

    Parameters: batch - open taskbar batch.
    Returns: None.
    """
    print(f"batch={batch}")
    submitted = batch.reviewer._push_candidate
    for code in (ecodes.KEY_RIGHT, ecodes.KEY_RIGHT, ecodes.KEY_ENTER):
        _press(batch.router, code)
    assert "Queued review 2/2" in batch.reviewer.overlay.last_text()
    batch.save.reset_mock()
    _press_skip_all(batch.router)
    assert "Skip all 1 queued review?" in batch.reviewer.overlay.last_text()
    assert submitted.project_name not in batch.reviewer.overlay.last_text()
    assert "request pushes for 1 repository" in batch.reviewer.overlay.last_text()
    _press(batch.router, ecodes.KEY_ENTER)
    _press(batch.router, ecodes.KEY_ENTER)
    assert [call.args[0] == submitted for call in batch.save.call_args_list] == [False]
    print(None)


def test_failed_save_is_reported_and_others_still_publish(batch):
    """Name the failed project and publish the saved one.

    Parameters: batch - open taskbar batch.
    Returns: None.
    """
    print(f"batch={batch}")

    def save(item, **kwargs):
        """Fail one project's save.

        Parameters: item - candidate; kwargs - save options.
        Returns: None.
        """
        print(f"item={item.project_name} kwargs={kwargs}")
        if item.project_name == "Upper":
            raise RuntimeError("offline")
        print(None)

    batch.save.side_effect = save
    _press_skip_all(batch.router)
    _press(batch.router, ecodes.KEY_ENTER)
    _press(batch.router, ecodes.KEY_ENTER)
    text = batch.reviewer.overlay.last_text()
    assert "1 review could not be skipped" in text and "Upper: offline" in text
    batch.workers.pop()()
    assert [call.args[0].project_name for call in batch.publish.call_args_list] == ["Lower"]
    _press(batch.router, ecodes.KEY_ENTER)
    assert batch.save.call_count == 2
    _press(batch.router, ecodes.KEY_ESC)
    assert not batch.reviewer.active
    print(None)


@pytest.mark.parametrize("origin", ["single", "closed"])
def test_shortcut_is_disabled_outside_the_taskbar_batch(batch, origin):
    """Ignore the chord in another review, even one opened after a batch.

    Parameters: batch - open taskbar batch; origin - how the later state arose.
    Returns: None.
    """
    print(f"batch={batch} origin={origin}")
    _press(batch.router, ecodes.KEY_ESC)
    assert not batch.reviewer.active
    if origin == "single":
        batch.reviewer.open_for_unpushed_project(
            batch.items["/upper"], on_push=Mock(), on_reviewed=Mock(), on_close=Mock(),
        )
        assert "Ctrl+Left Alt+Enter" not in batch.reviewer.overlay.last_text()
    _press_skip_all(batch.router)
    assert "queued review" not in batch.reviewer.overlay.last_text().replace("Queued review", "")
    assert "(1/2)" not in batch.reviewer.overlay.last_text()
    batch.save.assert_not_called()
    print(None)


def test_skip_pages_show_every_repository_before_publication(batch):
    """Page through both confirmations and submit only the listed targets.

    Parameters: batch - open taskbar batch with isolated publication.
    Returns: None.
    """
    print(f"batch={object.__repr__(batch)}")
    from dataclasses import replace
    from src.code_review.progress import Totals
    from src.code_review.session_review import SessionPatch

    lower = batch.items["/lower"]
    extras = [
        replace(lower, project_name=f"Repo-{i:02}", repo_path=f"/repo{i}", delivery_repo=f"/repo{i}",
                review_head=f"change{i}", delivery_head=f"change{i}")
        for i in range(12)
    ]
    extras[0] = replace(extras[0], project_name="Lower", delivery_repo="/peer/Lower")
    extras.append(replace(lower, review_head="followup", delivery_head="followup"))
    batch.reviewer._session_plan.patches.extend(SessionPatch(item, Totals(), ()) for item in extras)
    _press_skip_all(batch.router)
    for step in (1, 2):
        first = batch.reviewer.overlay.last_text()
        assert f"({step}/2)" in first and "Skip review and request pushes for 14 repositories" in first
        assert "Page 1/2" in first and "Lower" in first
        assert "followup" in first
        assert "/peer/Lower" in first and "/lower" in first
        _press(batch.router, ecodes.KEY_PAGEDOWN)
        second = batch.reviewer.overlay.last_text()
        assert "Page 2/2" in second and "Upper" in second
        for item in extras:
            assert item.project_name in first + second and item.review_head in first + second
        _press(batch.router, ecodes.KEY_PAGEUP)
        assert batch.reviewer.overlay.last_text() == first
        batch.save.assert_not_called()
        _press(batch.router, ecodes.KEY_ENTER)
    assert [call.args[0] for call in batch.save.call_args_list] == [lower, *extras, batch.items["/upper"]]
    print(None)
