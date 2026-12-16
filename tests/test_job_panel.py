"""Tests for the background job coordinator and taskbar panel presenter."""

from __future__ import annotations

import threading

from src.notes.job_panel import (
    JobCoordinator,
    JobPanel,
)
from src.notes.job_queue import (
    KIND_EXPORT_COMPRESS,
    KIND_PROJECT_PROMPT,
    KIND_REPO_PUSH,
    STATUS_DONE,
    STATUS_QUEUED,
    STATUS_RUNNING,
    BackgroundJob,
    JobQueue,
    format_job_panel,
)


class RecordingOverlay:
    """Controller double recording taskbar frames."""

    def __init__(self):
        self.calls: list[tuple] = []

    def update(self, text):
        """Record one taskbar frame.

        Parameters: self - recording controller; text - rendered jobs.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} text={text}")
        self.calls.append(("update", text))
        print(None)

    def hide(self):
        self.calls.append(("hide",))

    def shutdown(self):
        self.calls.append(("shutdown",))


def test_panel_refresh_updates_taskbar_details():
    """Publish a job summary and its details through the taskbar controller.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    queue = JobQueue()
    queue.enqueue(kind=KIND_EXPORT_COMPRESS, label="Rocket")
    overlay = RecordingOverlay()
    panel = JobPanel(overlay, queue)

    panel.refresh()

    assert overlay.calls == [
        ("update", "⚙ Background jobs — 1 queued\n· Features: Rocket  #1 in queue — Queued…")
    ]
    print(None)


def test_coordinator_runs_queued_jobs_serially_and_lists_both():
    """List the second job as queued before it starts.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    queue = JobQueue()
    overlay = RecordingOverlay()
    panel = JobPanel(overlay, queue, dismiss_seconds=60.0)
    started = threading.Event()
    release = threading.Event()
    order: list[str] = []

    threads: list[threading.Thread] = []

    def thread_runner(target):
        """Start and track the coordinator thread.

        Parameters: target - job pump entrypoint.
        Returns: None.
        """
        print(f"target={target}")
        t = threading.Thread(target=target, daemon=True)
        threads.append(t)
        t.start()
        print(None)

    coordinator = JobCoordinator(
        queue=queue,
        panel=panel,
        thread_runner=thread_runner,
    )

    def work_a(progress):
        """Hold the first job until the next one queues.

        Parameters: progress - callback receiving percent and status.
        Returns: None.
        """
        print(f"progress={progress}")
        order.append("a-start")
        progress(10, "A collecting…")
        started.set()
        assert release.wait(timeout=2.0)
        progress(100, "A done")
        order.append("a-end")
        print(None)

    def work_b(progress):
        """Report progress for the job promoted after the first finishes.

        Parameters: progress - callback receiving percent and status.
        Returns: None.
        """
        print(f"progress={progress}")
        order.append("b-start")
        progress(50, "B running…")
        progress(100, "B done")
        order.append("b-end")
        print(None)

    job_a = coordinator.enqueue(
        kind=KIND_PROJECT_PROMPT, label="One", work=work_a
    )
    job_b = coordinator.enqueue(
        kind=KIND_PROJECT_PROMPT, label="Two", work=work_b
    )

    assert started.wait(timeout=2.0)
    # While A runs, B must already be listed as queued.
    snap = queue.snapshot()
    assert snap[0].id == job_a.id and snap[0].status == STATUS_RUNNING
    assert snap[1].id == job_b.id and snap[1].status == STATUS_QUEUED
    panel_text = format_job_panel(snap)
    assert "System prompt: One" in panel_text
    assert "System prompt: Two" in panel_text
    assert "queued" in panel_text

    release.set()
    for t in threads:
        t.join(timeout=2.0)

    snap = queue.snapshot()
    assert snap[0].status == STATUS_DONE
    assert snap[1].status == STATUS_DONE
    assert order == ["a-start", "a-end", "b-start", "b-end"]
    assert any(c[0] == "update" and "2 done" in c[1] for c in overlay.calls)
    panel.stop()
    print(None)


def test_coordinator_failure_does_not_drop_sibling():
    queue = JobQueue()
    panel = JobPanel(RecordingOverlay(), queue, dismiss_seconds=60.0)
    coordinator = JobCoordinator(
        queue=queue,
        panel=panel,
        thread_runner=lambda target: target(),
    )

    def fail(_progress):
        raise RuntimeError("no OPENROUTER_API_KEY")

    def ok(progress):
        progress(100, "ok")

    a = coordinator.enqueue(kind=KIND_EXPORT_COMPRESS, label="A", work=fail)
    b = coordinator.enqueue(kind=KIND_EXPORT_COMPRESS, label="B", work=ok)

    snap = queue.snapshot()
    assert snap[0].id == a.id and snap[0].status == "failed"
    assert "OPENROUTER" in snap[0].message
    assert snap[1].id == b.id and snap[1].status == STATUS_DONE


def test_auto_hide_clears_terminal_rows_while_review_push_stays_queued():
    """Dismiss finished rows even when a queued review-push row keeps the panel open.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    queue = JobQueue()
    overlay = RecordingOverlay()
    panel = JobPanel(overlay, queue, dismiss_seconds=60.0)
    job = queue.enqueue(kind=KIND_REPO_PUSH, label="LinuxConfProjects · master")
    queue.mark_running(job.id)
    queue.finish(job.id, success=False, message="Push failed: archived")
    panel.review_push_jobs["/repo"] = BackgroundJob(
        id="review-push:/repo",
        kind=KIND_REPO_PUSH,
        label="repo · abc12345",
        message="Waiting for merge or publish",
    )

    panel.refresh()
    updates = [c[1] for c in overlay.calls if c[0] == "update"]
    assert any("1 failed" in text for text in updates)

    panel._auto_hide()

    assert all(j.status == STATUS_QUEUED for j in queue.snapshot())
    updates = [c[1] for c in overlay.calls if c[0] == "update"]
    assert "1 queued" in updates[-1]
    assert "failed" not in updates[-1]

    panel.review_push_jobs.clear()
    panel._auto_hide()
    assert ("hide",) in overlay.calls
    panel.stop()
    print(None)


def test_auto_hide_does_not_rearm_timer_for_failed_review_push_row():
    """Keep a failed review-push row visible without scheduling an endless dismiss loop.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.notes.job_queue import STATUS_FAILED

    queue = JobQueue()
    overlay = RecordingOverlay()
    panel = JobPanel(overlay, queue, dismiss_seconds=60.0)
    panel.review_push_jobs["/repo"] = BackgroundJob(
        id="review-push:/repo",
        kind=KIND_REPO_PUSH,
        label="repo · 385",
        status=STATUS_FAILED,
        message="Diverged from origin/master — rebase before pushing",
    )

    panel.refresh()
    assert panel._hide_timer is None
    updates = [c[1] for c in overlay.calls if c[0] == "update"]
    assert "1 failed" in updates[-1]
    assert "Diverged from origin/master" in updates[-1]
    panel.stop()
    print(None)


def test_clear_failed_queue_jobs_preserves_queued_running_and_done():
    """Drop only failed jobs from JobQueue while keeping active and succeeded rows.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    queue = JobQueue()
    overlay = RecordingOverlay()
    panel = JobPanel(overlay, queue, dismiss_seconds=60.0)
    done_job = queue.enqueue(kind=KIND_REPO_PUSH, label="DoneRepo")
    queue.mark_running(done_job.id)
    queue.finish(done_job.id, success=True, message="Pushed")
    failed_job = queue.enqueue(kind=KIND_REPO_PUSH, label="FailedRepo")
    queue.mark_running(failed_job.id)
    queue.finish(failed_job.id, success=False, message="Push failed")
    running_job = queue.enqueue(kind=KIND_REPO_PUSH, label="RunningRepo")
    queue.mark_running(running_job.id)
    queued_job = queue.enqueue(kind=KIND_REPO_PUSH, label="QueuedRepo")

    removed = panel.clear_failed_queue_jobs()
    assert removed == 1
    ids = [job.id for job in queue.snapshot()]
    assert failed_job.id not in ids
    assert ids == [done_job.id, running_job.id, queued_job.id]
    assert "failed" not in overlay.calls[-1][1]
    panel.stop()
    print(None)
