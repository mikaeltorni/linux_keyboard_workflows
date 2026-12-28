"""Thread-safe queue of background jobs for the corner progress panel.

Holds ordered job records (queued → running → done/failed) so multiple
operations — project features export, project system prompts, repo scans,
per-repo git pushes, and future kinds — can be enqueued without dropping later starts while one is in flight.
Pure state only: no overlay, network, or notes I/O.

Components:
    - BackgroundJob: one queued or active operation with progress fields.
    - QueueCounts: queued/running/done/failed tallies for the panel header.
    - JobQueue: ordered enqueue, serial start, progress updates, finish, and
      a bounded finished-job history.

Usage:
    queue = JobQueue()
    job = queue.enqueue(kind="export_compress", label="Rocket")
    queue.mark_running(job.id)
    queue.update(job.id, 40, "Compressing…")
    queue.finish(job.id, success=True, message="Copied.")
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, replace

KIND_EXPORT_COMPRESS = "export_compress"
KIND_PROJECT_PROMPT = "project_prompt"
KIND_BRAIN_DUMP = "brain_dump"
KIND_REPO_SCAN = "repo_scan"
KIND_REPO_PUSH = "repo_push"
KIND_CLONE_LIST = "clone_list"
KIND_CLONE_REPOS = "clone_repos"
KIND_WORKTREE_MERGE = "worktree_merge"
KIND_TASK_COMPLETE = "task_complete"

STATUS_QUEUED = "queued"
STATUS_RUNNING = "running"
STATUS_DONE = "done"
STATUS_FAILED = "failed"

KIND_LABELS = {
    KIND_EXPORT_COMPRESS: "Features",
    KIND_PROJECT_PROMPT: "System prompt",
    KIND_BRAIN_DUMP: "Brain dump",
    KIND_REPO_SCAN: "Repo scan",
    KIND_REPO_PUSH: "Git push",
    KIND_CLONE_LIST: "Clone list",
    KIND_CLONE_REPOS: "Clone repos",
    KIND_WORKTREE_MERGE: "Git merge",
    KIND_TASK_COMPLETE: "Complete task",
}

_ACTIVE = frozenset({STATUS_QUEUED, STATUS_RUNNING})
_TERMINAL = frozenset({STATUS_DONE, STATUS_FAILED})

# How many finished jobs stay visible in the panel before the oldest is pruned.
DEFAULT_HISTORY_LIMIT = 5


@dataclass(frozen=True)
class BackgroundJob:
    """One background job shown in the corner progress panel.

    Attributes:
        id: Stable opaque id assigned at enqueue time.
        kind: Job kind key (``export_compress``, ``project_prompt``, …).
        label: Short user-facing subject (usually a project name).
        status: ``queued``, ``running``, ``done``, or ``failed``.
        percent: Progress 0–100 for running/terminal jobs.
        message: Stage or result text for the panel line.
    """

    id: str
    kind: str
    label: str
    status: str = STATUS_QUEUED
    percent: int = 0
    message: str = "Queued…"
    review_requests: tuple[str, ...] = ()
    review_blockers: tuple[str, ...] = ()
    review_destination: str = ""
    review_head: str = ""
    review_published: str = ""
    review_worktrees: tuple[tuple[str, str, str, str], ...] = ()


@dataclass(frozen=True)
class QueueCounts:
    """Tally of jobs per status, used for the panel header summary.

    Attributes:
        queued: Jobs still waiting for the worker.
        running: Jobs currently executing (0 or 1 with serial semantics).
        done: Finished successfully and still in history.
        failed: Finished with an error and still in history.
    """

    queued: int = 0
    running: int = 0
    done: int = 0
    failed: int = 0

    @property
    def total(self) -> int:
        """Total jobs currently tracked (active plus retained history)."""
        return self.queued + self.running + self.done + self.failed

    @property
    def active(self) -> int:
        """Jobs that are queued or running."""
        return self.queued + self.running


class JobQueue:
    """Ordered multi-job queue with at-most-one running slot semantics.

    Callers mark the next queued job running when their worker starts, report
    progress, then finish with success or failure. Snapshots are safe to read
    from any thread for panel rendering.
    """

    def __init__(self, *, history_limit: int = DEFAULT_HISTORY_LIMIT) -> None:
        """Create an empty queue.

        Args:
            history_limit: How many finished (done/failed) jobs stay in the
                snapshot; the oldest are pruned beyond that. Active jobs are
                never pruned. Values below 0 are clamped to 0.
        """
        self._lock = threading.RLock()
        self._jobs: list[BackgroundJob] = []
        self._history_limit = max(0, int(history_limit))

    def enqueue(
        self,
        *,
        kind: str,
        label: str,
        job_id: str | None = None,
        message: str = "Queued…",
    ) -> BackgroundJob:
        """Append a new job in ``queued`` state.

        Args:
            kind: Job kind key used for panel labels.
            label: Display label (project name or similar).
            job_id: Optional explicit id; a UUID is generated when omitted.
            message: Initial status message.

        Returns:
            The frozen job record that was stored.
        """
        job = BackgroundJob(
            id=(job_id or uuid.uuid4().hex),
            kind=(kind or "job").strip() or "job",
            label=(label or "").strip() or "(unnamed)",
            status=STATUS_QUEUED,
            percent=0,
            message=(message or "Queued…").strip() or "Queued…",
        )
        with self._lock:
            self._jobs.append(job)
            self._trim_history()
        return job

    def get(self, job_id: str) -> BackgroundJob | None:
        """Return the current record for ``job_id``, or None.

        Args:
            job_id: Id returned by :meth:`enqueue`.
        """
        with self._lock:
            for job in self._jobs:
                if job.id == job_id:
                    return job
        return None

    def next_queued(self) -> BackgroundJob | None:
        """Return the oldest job still in ``queued`` state, if any."""
        with self._lock:
            for job in self._jobs:
                if job.status == STATUS_QUEUED:
                    return job
        return None

    def running_job(self) -> BackgroundJob | None:
        """Return the job currently marked ``running``, if any."""
        with self._lock:
            for job in self._jobs:
                if job.status == STATUS_RUNNING:
                    return job
        return None

    def has_active(self) -> bool:
        """Return True when any job is queued or running."""
        with self._lock:
            return any(job.status in _ACTIVE for job in self._jobs)

    def mark_running(self, job_id: str, *, message: str = "Starting…") -> BackgroundJob | None:
        """Transition a queued job to ``running``.

        Args:
            job_id: Job to start.
            message: Initial running-stage message.

        Returns:
            Updated job, or None when the id is unknown or not queued.
        """
        with self._lock:
            job = self._find(job_id)
            if job is None or job.status != STATUS_QUEUED:
                return None
            if self.running_job() is not None:
                return None
            updated = replace(
                job,
                status=STATUS_RUNNING,
                percent=max(0, min(job.percent, 100)),
                message=(message or "Starting…").strip() or "Starting…",
            )
            self._replace(job_id, updated)
            return updated

    def update(
        self,
        job_id: str,
        percent: int,
        message: str,
    ) -> BackgroundJob | None:
        """Update progress on a running job.

        Args:
            job_id: Running job id.
            percent: Progress percent clamped to 0–100.
            message: Stage text for the panel.

        Returns:
            Updated job, or None when not running / unknown.
        """
        with self._lock:
            job = self._find(job_id)
            if job is None or job.status != STATUS_RUNNING:
                return None
            updated = replace(
                job,
                percent=max(0, min(int(percent), 100)),
                message=(message or job.message).strip() or job.message,
            )
            self._replace(job_id, updated)
            return updated

    def finish(
        self,
        job_id: str,
        *,
        success: bool,
        message: str,
    ) -> BackgroundJob | None:
        """Mark a job terminal (done or failed).

        Args:
            job_id: Job to complete.
            success: True for done, False for failed.
            message: Final user-facing status line.

        Returns:
            Updated job, or None when the id is unknown.
        """
        with self._lock:
            job = self._find(job_id)
            if job is None:
                return None
            status = STATUS_DONE if success else STATUS_FAILED
            updated = replace(
                job,
                status=status,
                percent=100,
                message=(message or ("Done" if success else "Failed")).strip()
                or ("Done" if success else "Failed"),
            )
            self._replace(job_id, updated)
            self._trim_history()
            return updated

    def queued_position(self, job_id: str) -> int | None:
        """Return the 1-based place of ``job_id`` in the pending queue.

        Args:
            job_id: Job to locate.

        Returns:
            Position among jobs still in ``queued`` state (1 = next to run),
            or None when the job is unknown, running, or already finished.
        """
        with self._lock:
            position = 0
            for job in self._jobs:
                if job.status != STATUS_QUEUED:
                    continue
                position += 1
                if job.id == job_id:
                    return position
        return None

    def counts(self) -> QueueCounts:
        """Return queued/running/done/failed tallies for the panel header."""
        with self._lock:
            jobs = tuple(self._jobs)
        return QueueCounts(
            queued=sum(1 for job in jobs if job.status == STATUS_QUEUED),
            running=sum(1 for job in jobs if job.status == STATUS_RUNNING),
            done=sum(1 for job in jobs if job.status == STATUS_DONE),
            failed=sum(1 for job in jobs if job.status == STATUS_FAILED),
        )

    def snapshot(self) -> tuple[BackgroundJob, ...]:
        """Return an ordered copy of all known jobs for panel rendering."""
        with self._lock:
            return tuple(self._jobs)

    def clear_terminal(self) -> None:
        """Drop finished jobs so the panel can hide after auto-dismiss."""
        with self._lock:
            self._jobs = [job for job in self._jobs if job.status in _ACTIVE]

    def clear_failed(self) -> int:
        """Drop only failed jobs while keeping queued, running, and done rows.

        Parameters: self - background job queue.
        Returns: number of failed jobs removed.
        """
        print(f"self={object.__repr__(self)}")
        with self._lock:
            before = len(self._jobs)
            self._jobs = [job for job in self._jobs if job.status != STATUS_FAILED]
            removed = before - len(self._jobs)
        print(removed)
        return removed

    def _trim_history(self) -> None:
        """Drop the oldest finished jobs beyond ``history_limit``.

        Caller must hold the lock. Active (queued/running) jobs are kept
        regardless of the cap so nothing pending disappears from the panel.
        """
        terminal = [job for job in self._jobs if job.status in _TERMINAL]
        excess = len(terminal) - self._history_limit
        if excess <= 0:
            return
        drop = {job.id for job in terminal[:excess]}
        self._jobs = [job for job in self._jobs if job.id not in drop]

    def _find(self, job_id: str) -> BackgroundJob | None:
        for job in self._jobs:
            if job.id == job_id:
                return job
        return None

    def _replace(self, job_id: str, updated: BackgroundJob) -> None:
        for index, job in enumerate(self._jobs):
            if job.id == job_id:
                self._jobs[index] = updated
                return


def format_job_panel(jobs: tuple[BackgroundJob, ...] | list[BackgroundJob]) -> str:
    """Render the bottom-right background job panel body.

    Args:
        jobs: Ordered jobs from :meth:`JobQueue.snapshot`.

    Returns:
        Multi-line panel text, or empty string when there is nothing to show.
    """
    if not jobs:
        return ""
    counts = QueueCounts(
        queued=sum(1 for job in jobs if job.status == STATUS_QUEUED),
        running=sum(1 for job in jobs if job.status == STATUS_RUNNING),
        done=sum(1 for job in jobs if job.status == STATUS_DONE),
        failed=sum(1 for job in jobs if job.status == STATUS_FAILED),
    )
    summary = []
    if counts.running:
        summary.append(f"{counts.running} running")
    if counts.queued:
        summary.append(f"{counts.queued} queued")
    if counts.done:
        summary.append(f"{counts.done} done")
    if counts.failed:
        summary.append(f"{counts.failed} failed")
    header = "⚙ Background jobs"
    if summary:
        header = f"{header} — {' · '.join(summary)}"
    lines = [header]
    position = 0
    for job in jobs:
        kind = KIND_LABELS.get(job.kind, job.kind)
        if job.status == STATUS_RUNNING:
            marker = "▶"
            tail = f"{job.percent}% {job.message}"
        elif job.status == STATUS_QUEUED:
            position += 1
            marker = "·"
            tail = f"#{position} in queue — {job.message}"
        elif job.status == STATUS_DONE:
            marker = "✓"
            tail = job.message
        else:
            marker = "⚠"
            tail = job.message
        lines.append(f"{marker} {kind}: {job.label}  {tail}")
    return "\n".join(lines)


__all__ = [
    "DEFAULT_HISTORY_LIMIT",
    "KIND_BRAIN_DUMP",
    "KIND_CLONE_LIST",
    "KIND_CLONE_REPOS",
    "KIND_EXPORT_COMPRESS",
    "KIND_LABELS",
    "KIND_PROJECT_PROMPT",
    "KIND_REPO_PUSH",
    "KIND_REPO_SCAN",
    "BackgroundJob",
    "JobQueue",
    "QueueCounts",
    "STATUS_DONE",
    "STATUS_FAILED",
    "STATUS_QUEUED",
    "STATUS_RUNNING",
    "format_job_panel",
]
