"""Tests for the pure multi-job background progress queue."""

from src.notes.job_queue import (
    KIND_EXPORT_COMPRESS,
    KIND_PROJECT_PROMPT,
    STATUS_DONE,
    STATUS_FAILED,
    STATUS_QUEUED,
    STATUS_RUNNING,
    JobQueue,
    format_job_panel,
)


def test_enqueue_multiple_keeps_order_and_queued_status():
    queue = JobQueue()
    first = queue.enqueue(kind=KIND_EXPORT_COMPRESS, label="Alpha")
    second = queue.enqueue(kind=KIND_PROJECT_PROMPT, label="Beta")
    third = queue.enqueue(kind=KIND_PROJECT_PROMPT, label="Gamma")

    snap = queue.snapshot()
    assert [job.id for job in snap] == [first.id, second.id, third.id]
    assert all(job.status == STATUS_QUEUED for job in snap)
    assert queue.next_queued().id == first.id
    assert queue.running_job() is None
    assert queue.has_active()


def test_serial_start_progress_and_promote_next():
    queue = JobQueue()
    a = queue.enqueue(kind=KIND_PROJECT_PROMPT, label="One")
    b = queue.enqueue(kind=KIND_PROJECT_PROMPT, label="Two")

    started = queue.mark_running(a.id, message="Collecting notes…")
    assert started is not None
    assert started.status == STATUS_RUNNING
    # Cannot start a second job while one is running.
    assert queue.mark_running(b.id) is None
    assert queue.next_queued().id == b.id

    queue.update(a.id, 55, "Analyzing with Qwen Flash…")
    running = queue.get(a.id)
    assert running is not None
    assert running.percent == 55
    assert "Qwen" in running.message

    finished = queue.finish(a.id, success=True, message="Saved prompt.")
    assert finished is not None
    assert finished.status == STATUS_DONE
    assert finished.percent == 100

    started_b = queue.mark_running(b.id)
    assert started_b is not None
    assert started_b.status == STATUS_RUNNING
    failed = queue.finish(b.id, success=False, message="No OPENROUTER_API_KEY")
    assert failed is not None
    assert failed.status == STATUS_FAILED
    assert queue.has_active() is False


def test_finish_failure_leaves_siblings():
    queue = JobQueue()
    a = queue.enqueue(kind=KIND_EXPORT_COMPRESS, label="A")
    b = queue.enqueue(kind=KIND_EXPORT_COMPRESS, label="B")
    queue.mark_running(a.id)
    queue.finish(a.id, success=False, message="rate limited")

    snap = queue.snapshot()
    assert snap[0].status == STATUS_FAILED
    assert snap[1].status == STATUS_QUEUED
    assert snap[1].id == b.id
    assert queue.next_queued().id == b.id


def test_format_panel_lists_kinds_status_and_queue():
    queue = JobQueue()
    a = queue.enqueue(kind=KIND_EXPORT_COMPRESS, label="Rocket")
    b = queue.enqueue(kind=KIND_PROJECT_PROMPT, label="Web")
    queue.mark_running(a.id, message="Compressing…")
    queue.update(a.id, 40, "Compressing…")

    body = format_job_panel(queue.snapshot())
    assert body.startswith("⚙ Background jobs")
    assert "Features: Rocket" in body
    assert "40%" in body
    assert "System prompt: Web" in body
    assert "queued" in body
    assert "▶" in body
    assert "·" in body

    queue.finish(a.id, success=True, message="Copied 12 tokens.")
    body_done = format_job_panel(queue.snapshot())
    assert "✓" in body_done
    assert "Copied 12 tokens." in body_done


def test_format_panel_shows_clone_list_and_repos_with_percent():
    from src.notes.job_queue import KIND_CLONE_LIST, KIND_CLONE_REPOS

    queue = JobQueue()
    listing = queue.enqueue(kind=KIND_CLONE_LIST, label="mikaeltorni")
    cloning = queue.enqueue(kind=KIND_CLONE_REPOS, label="3 repos")
    queue.mark_running(listing.id, message="starting…")
    queue.update(listing.id, 55, "1/40 found 1 repos of ~40 · page 1")
    body = format_job_panel(queue.snapshot())
    assert "Clone list: mikaeltorni" in body
    assert "55%" in body
    assert "Clone repos: 3 repos" in body
    queue.finish(listing.id, success=True, message="listed 40 repos")
    queue.mark_running(cloning.id)
    queue.update(cloning.id, 67, "2/3 ok tools")
    body2 = format_job_panel(queue.snapshot())
    assert "Clone repos: 3 repos" in body2
    assert "67%" in body2


def test_clear_terminal_keeps_active_only():
    queue = JobQueue()
    a = queue.enqueue(kind=KIND_PROJECT_PROMPT, label="A")
    b = queue.enqueue(kind=KIND_PROJECT_PROMPT, label="B")
    queue.mark_running(a.id)
    queue.finish(a.id, success=True, message="ok")
    queue.clear_terminal()
    snap = queue.snapshot()
    assert len(snap) == 1
    assert snap[0].id == b.id
    assert snap[0].status == STATUS_QUEUED


def test_format_empty_snapshot_is_blank():
    assert format_job_panel(()) == ""
    assert format_job_panel([]) == ""


def test_queued_position_is_one_based_among_queued_jobs():
    queue = JobQueue()
    a = queue.enqueue(kind=KIND_PROJECT_PROMPT, label="A")
    b = queue.enqueue(kind=KIND_PROJECT_PROMPT, label="B")
    c = queue.enqueue(kind=KIND_PROJECT_PROMPT, label="C")

    assert queue.queued_position(a.id) == 1
    assert queue.queued_position(b.id) == 2
    assert queue.queued_position(c.id) == 3
    assert queue.queued_position("missing") is None

    queue.mark_running(a.id)
    # A running job has no queue position; the rest move up.
    assert queue.queued_position(a.id) is None
    assert queue.queued_position(b.id) == 1
    assert queue.queued_position(c.id) == 2


def test_counts_report_queue_state():
    queue = JobQueue()
    a = queue.enqueue(kind=KIND_PROJECT_PROMPT, label="A")
    b = queue.enqueue(kind=KIND_PROJECT_PROMPT, label="B")
    queue.enqueue(kind=KIND_PROJECT_PROMPT, label="C")
    queue.mark_running(a.id)

    counts = queue.counts()
    assert counts.running == 1
    assert counts.queued == 2
    assert counts.done == 0
    assert counts.failed == 0
    assert counts.total == 3

    queue.finish(a.id, success=True, message="ok")
    queue.mark_running(b.id)
    queue.finish(b.id, success=False, message="boom")
    counts = queue.counts()
    assert (counts.running, counts.queued, counts.done, counts.failed) == (0, 1, 1, 1)


def test_history_limit_trims_oldest_terminal_jobs_only():
    queue = JobQueue(history_limit=2)
    finished = []
    for name in ("A", "B", "C"):
        job = queue.enqueue(kind=KIND_PROJECT_PROMPT, label=name)
        queue.mark_running(job.id)
        queue.finish(job.id, success=True, message=f"{name} done")
        finished.append(job)
    pending = queue.enqueue(kind=KIND_PROJECT_PROMPT, label="D")

    labels = [job.label for job in queue.snapshot()]
    assert labels == ["B", "C", "D"]
    assert queue.get(finished[0].id) is None
    assert queue.get(pending.id) is not None
    assert queue.counts().done == 2


def test_panel_header_shows_counts_and_queue_positions():
    queue = JobQueue()
    a = queue.enqueue(kind=KIND_EXPORT_COMPRESS, label="Rocket")
    queue.enqueue(kind=KIND_PROJECT_PROMPT, label="Web")
    queue.enqueue(kind=KIND_PROJECT_PROMPT, label="Api")
    queue.mark_running(a.id, message="Compressing…")

    body = format_job_panel(queue.snapshot())
    header = body.splitlines()[0]
    assert header.startswith("⚙ Background jobs")
    assert "1 running" in header
    assert "2 queued" in header
    assert "#1 in queue" in body
    assert "#2 in queue" in body
