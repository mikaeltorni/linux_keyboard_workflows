"""Taskbar indicator and serial runner for queued background jobs.

Shows active and recently finished background model work (project features
export compression, project system-prompt generation, …) without taking over
the main notes overlay. Jobs are enqueued so starting a second project prompt
while the first runs lists both rather than silently dropping the second.

Components:
    - JobPanel: renders :class:`JobQueue` snapshots in the taskbar.
    - JobCoordinator: enqueues work callables, runs them one-at-a-time on a
      worker thread, and refreshes the panel.

Usage:
    coordinator = JobCoordinator(panel=panel, thread_runner=runner)
    coordinator.enqueue(
        kind=KIND_EXPORT_COMPRESS,
        label="Rocket",
        work=lambda progress: service.compress(..., progress_callback=...),
    )
"""

from __future__ import annotations

import threading
import subprocess
from concurrent.futures import ThreadPoolExecutor
from collections.abc import Callable
from typing import TYPE_CHECKING

from ..base_component import BaseComponent
from .job_queue import (
    STATUS_DONE,
    STATUS_FAILED,
    BackgroundJob,
    JobQueue,
    format_job_panel,
)

_TERMINAL = frozenset({STATUS_DONE, STATUS_FAILED})

if TYPE_CHECKING:
    from ..overlay.overlay_protocol import OverlayController

ProgressCallback = Callable[[int, str], None]
JobWork = Callable[[ProgressCallback], None]

DEFAULT_DISMISS_SECONDS = 5.0


class JobPanel(BaseComponent):
    """Taskbar indicator listing queued and running background jobs."""

    def __init__(
        self,
        overlay: OverlayController | None,
        queue: JobQueue,
        *,
        dismiss_seconds: float = DEFAULT_DISMISS_SECONDS,
        logger=None,
    ):
        """Initialize the panel presenter.

        Parameters: self - presenter; overlay - optional taskbar renderer; queue - shared jobs;
            dismiss_seconds - delay after termination; logger - project diagnostics.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} overlay={overlay} queue={queue} "
              f"dismiss_seconds={dismiss_seconds} logger={logger}")
        super().__init__(logger)
        self.overlay = overlay
        self.queue = queue
        self.review_push_jobs = {}
        self._dismissed_reviews = {}
        self.dismiss_seconds = max(float(dismiss_seconds), 0.5)
        self._hide_timer: threading.Timer | None = None
        self._timer_lock = threading.Lock()
        self.log_entry(
            "job_panel.py_JobPanel.__init__",
            has_overlay=overlay is not None,
        )
        print(None)

    def refresh(self) -> None:
        """Publish the queue snapshot to the taskbar and time out finished jobs.

        Queued review-push rows keep the panel visible, but they must not keep
        finished (done/failed) history on screen: the dismiss timer is armed
        whenever the queue itself is idle and still holds terminal rows.

        Parameters: self - presenter with a dedicated taskbar controller and queue.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        queue_jobs = self.queue.snapshot()
        with self._timer_lock:
            jobs = (*queue_jobs, *self.review_push_jobs.values())
        body = format_job_panel(jobs)
        if self.overlay is None:
            print(None)
            return
        self._cancel_hide_timer()
        if not body:
            self.overlay.hide()
            print(None)
            return
        try:
            self.overlay.update(body)
        except Exception as error:  # pragma: no cover - defensive render boundary
            self.logger.warn("job_panel.py:refresh_failed", error=str(error))
            print(None)
            return
        queue_active = self.queue.has_active()
        terminal = any(job.status in _TERMINAL for job in queue_jobs)
        self.logger.info("job_panel.py:refresh", jobs=len(jobs), active=queue_active, surface="taskbar")
        if not queue_active and terminal:
            self._schedule_hide()
        print(None)

    def review_order(self) -> tuple[tuple[str, BackgroundJob], ...]:
        """Read the persistent push rows in bottom-to-top panel order.

        Parameters: self - taskbar jobs presenter.
        Returns: primary paths and immutable jobs, excluding unrelated background jobs.
        """
        print(f"self={object.__repr__(self)}")
        with self._timer_lock:
            result = tuple(reversed(self.review_push_jobs.items()))
        print(result)
        return result

    def failed_review_paths(self) -> tuple[str, ...]:
        """List owning repository paths whose persistent review-push job is failed.

        Parameters: self - taskbar jobs presenter.
        Returns: tuple of primary repository paths with ``STATUS_FAILED`` rows.
        """
        print(f"self={object.__repr__(self)}")
        with self._timer_lock:
            result = tuple(
                path for path, job in self.review_push_jobs.items()
                if job.status == STATUS_FAILED
            )
        print(result)
        return result

    def clear_failed_queue_jobs(self) -> int:
        """Remove failed rows from the transient job queue and repaint when changed.

        Parameters: self - taskbar jobs presenter.
        Returns: number of failed transient queue rows removed.
        """
        print(f"self={object.__repr__(self)}")
        removed = self.queue.clear_failed()
        if removed:
            self.refresh()
        print(removed)
        return removed

    def discard_missing_reviews(self, roots):
        """Remove disappeared discovery rows while preserving explicit requests.
        Parameters: self - jobs presenter; roots - currently configured primary paths.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} roots={roots}")
        with self._timer_lock:
            stale = [path for path, job in self.review_push_jobs.items()
                     if job.review_head and not job.review_requests and path not in roots]
            for path in stale:
                del self.review_push_jobs[path]
        if stale:
            self.refresh()
        print(None)

    def sync_review_push(
        self, primary: str, *, publishing: bool = False, runner=None, discover=False, dismiss=False,
    ) -> bool:
        """Refresh one persistent review job from Git on a background worker.
        Parameters: self - jobs presenter; primary - owning checkout; publishing - queue advance running;
            runner - Git runner; discover - include default history; dismiss - hide unchanged failed history.
        Returns: whether the repository still has a visible job.
        """
        print(f"self={object.__repr__(self)} primary={primary} publishing={publishing} "
              f"runner={runner} discover={discover} dismiss={dismiss}")
        self.sync_review_batch([primary], runner=runner, discover=discover, refresh_remote=False,
                               publishing=publishing, dismiss=dismiss)
        with self._timer_lock:
            result = primary in self.review_push_jobs
        print(result)
        return result

    def sync_review_batch(
        self, paths, *, runner=None, discover=False, refresh_remote=True, publishing=False, dismiss=False,
    ):
        """Read Git in parallel and update the panel once, preserving newer concurrent submissions.
        Parameters: self - presenter; paths - primary roots; runner - Git runner; discover - scan default tips;
            refresh_remote - fetch outstanding destinations; publishing - show progress; dismiss - clear failures.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} paths={paths} runner={runner} discover={discover} "
              f"refresh_remote={refresh_remote} publishing={publishing} dismiss={dismiss}")
        from dataclasses import replace
        from ..agent_monitor.published_status import read_published_snapshot, snapshot_is_fresh
        from .review_reconciliation import reconcile_review_job

        snapshot = read_published_snapshot()
        entries = snapshot.get("entries", ()) if snapshot_is_fresh(snapshot) else ()
        before = dict(self.review_order())
        scan = lambda path: reconcile_review_job(
            path, entries, discover=discover or bool(path in before and before[path].review_head),
            refresh=refresh_remote, runner=runner or subprocess.run,
        )
        if len(paths) > 1:
            with ThreadPoolExecutor(max_workers=6) as pool:
                results = list(pool.map(scan, paths))
        else:
            results = list(map(scan, paths))
        changed = False
        with self._timer_lock:
            for primary, job in zip(paths, results):
                previous = self.review_push_jobs.get(primary)
                if previous != before.get(primary):
                    continue
                if job and publishing and job.status != STATUS_FAILED:
                    job = replace(job, status="running", message="Checking reviewed deliveries…")
                if job and job.status == STATUS_FAILED and not job.review_requests:
                    key = (job.review_destination, job.review_head, job.review_published)
                    if dismiss:
                        self._dismissed_reviews[primary] = key
                    if self._dismissed_reviews.get(primary) == key:
                        job = None
                elif job or discover:
                    self._dismissed_reviews.pop(primary, None)
                if job is None:
                    self.review_push_jobs.pop(primary, None)
                else:
                    self.review_push_jobs[primary] = job
                changed |= previous != job
        if changed:
            self.refresh()
        print(None)

    def stop(self) -> None:
        """Cancel timers and shut down the overlay helper if present."""
        self._cancel_hide_timer()
        if self.overlay is None:
            return
        self.overlay.hide()
        shutdown = getattr(self.overlay, "shutdown", None)
        if shutdown is not None:
            shutdown()

    def _schedule_hide(self) -> None:
        timer = threading.Timer(self.dismiss_seconds, self._auto_hide)
        timer.daemon = True
        with self._timer_lock:
            self._hide_timer = timer
        timer.start()

    def _auto_hide(self) -> None:
        """Clear finished rows on dismiss and re-render, hiding only when nothing remains.

        Queued review-push rows do not block the dismiss: they are re-rendered
        after the terminal history is cleared, and the panel hides only when no
        queued or running row is left.

        Parameters: self - presenter owning the queue and indicator.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        if self.queue.has_active():
            print(None)
            return
        self.queue.clear_terminal()
        self.logger.info("job_panel.py:auto_hide", surface="taskbar")
        self.refresh()
        print(None)

    def _cancel_hide_timer(self) -> None:
        with self._timer_lock:
            timer = self._hide_timer
            self._hide_timer = None
        if timer is not None:
            timer.cancel()


class JobCoordinator(BaseComponent):
    """Serial background runner that feeds the background job panel.

    Enqueued callables run one at a time on ``thread_runner``. Each receives a
    ``progress(percent, message)`` callback. A second enqueue while a job is
    running appears as ``queued`` in the panel and starts after the first
    finishes.
    """

    def __init__(
        self,
        *,
        queue: JobQueue | None = None,
        panel: JobPanel | None = None,
        thread_runner: Callable[[Callable[[], None]], None] | None = None,
        logger=None,
    ):
        """Initialize the coordinator.

        Args:
            queue: Shared queue (created when omitted).
            panel: Optional panel presenter refreshed on state changes.
            thread_runner: Worker launcher; defaults to a daemon thread.
            logger: Centralized project logger.
        """
        super().__init__(logger)
        self.queue = queue or JobQueue()
        self.panel = panel
        self._thread_runner = thread_runner or (
            lambda target: threading.Thread(
                target=target, name="phrase-automation-job", daemon=True
            ).start()
        )
        self._lock = threading.Lock()
        self._pending_work: dict[str, JobWork] = {}
        self._worker_busy = False
        self.log_entry(
            "job_panel.py_JobCoordinator.__init__",
            has_panel=panel is not None,
        )

    def enqueue(
        self,
        *,
        kind: str,
        label: str,
        work: JobWork,
    ) -> BackgroundJob:
        """Queue one background job and ensure the worker pump is running.

        Args:
            kind: Job kind (see :mod:`job_queue` constants).
            label: User-facing subject for the panel line.
            work: Callable invoked on a worker thread as ``work(progress_cb)``
                where ``progress_cb(percent, message)`` reports stage updates.
                Raise to mark the job failed.

        Returns:
            The enqueued :class:`BackgroundJob` (status ``queued`` initially).
        """
        job = self.queue.enqueue(kind=kind, label=label)
        with self._lock:
            self._pending_work[job.id] = work
        self.logger.info(
            "job_panel.py:enqueue",
            job_id=job.id,
            kind=kind,
            label=label,
            pending=len(self._pending_work),
            queue_position=self.queue.queued_position(job.id),
        )
        self._refresh()
        self._pump()
        return job

    def _pump(self) -> None:
        """Start the next queued job when the worker is idle."""
        with self._lock:
            if self._worker_busy:
                return
            job = self.queue.next_queued()
            if job is None:
                return
            work = self._pending_work.pop(job.id, None)
            if work is None:
                self.logger.warn(
                    "job_panel.py:missing_work",
                    job_id=job.id,
                )
                self.queue.finish(job.id, success=False, message="Internal: no worker")
                return
            started = self.queue.mark_running(job.id, message="Starting…")
            if started is None:
                # Race: put work back if start failed.
                self._pending_work[job.id] = work
                return
            self._worker_busy = True
            job_id = job.id

        self._refresh()
        self.logger.info("job_panel.py:start", job_id=job_id)

        def run() -> None:
            success = False
            final_message = "Done"
            try:

                def progress(percent: int, message: str) -> None:
                    self.queue.update(job_id, percent, message)
                    self._refresh()

                work(progress)
                current = self.queue.get(job_id)
                final_message = (
                    current.message if current is not None else "Done"
                )
                # If the work left the job running, mark success at 100%.
                if current is not None and current.status == "running":
                    self.queue.finish(
                        job_id, success=True, message=final_message or "Done"
                    )
                success = True
            except Exception as error:
                final_message = str(error)[:240] or "Failed"
                self.logger.error(
                    "job_panel.py:job_failed",
                    job_id=job_id,
                    error=final_message,
                )
                self.queue.finish(job_id, success=False, message=final_message)
                success = False
            finally:
                with self._lock:
                    self._worker_busy = False
                self.logger.info(
                    "job_panel.py:complete",
                    job_id=job_id,
                    success=success,
                )
                self._refresh()
                self._pump()

        self._thread_runner(run)

    def _refresh(self) -> None:
        if self.panel is not None:
            self.panel.refresh()


__all__ = [
    "DEFAULT_DISMISS_SECONDS",
    "JobWork",
    "JobCoordinator",
    "JobPanel",
    "ProgressCallback",
]
