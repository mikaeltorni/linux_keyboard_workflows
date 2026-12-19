"""Push flow for repositories with unpushed commits, driven from the notes overlay.

The methods here cover one user gesture end to end: gathering the projects that
have unpushed commits, preparing and immediately queueing
the push jobs on the background job coordinator, and reporting the result. They
live on :class:`NotesPushMixin`, which
:class:`~src.hotkey.notes_mode.NotesModeController` inherits; they are written
against the controller's own attributes, so the mixin is a readability seam
rather than a standalone component.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Sequence
from pathlib import Path
from threading import Lock

from ..code_review.progress import ReviewPlan, patch_inventory, review_plan
from ..code_review.local_range import LocalRange, local_range
from ..notes.stack_review_policy import stack_review_required
from ..code_review.resume import saved_positions
from ..code_review.state import ReviewStateStore
from ..code_review.session_review import SessionPatch, SessionReview
from ..agent_monitor.published_status import edited_worktrees, read_published_snapshot, snapshot_is_fresh
from ..notes.default_branch_review import record_default_review
from ..notes.default_review_queue import (
    advance_review_push_queue,
    advance_saved_submission,
    clear_failed_review_push_requests,
    queued_review_candidates,
    request_review_push,
)
from ..notes.job_queue import KIND_REPO_PUSH, KIND_REPO_SCAN, STATUS_FAILED
from ..notes.project_unpushed import (
    UnpushedPushCandidate,
    build_local_branch_push_plan,
    build_session_review_candidates,
    format_public_push_preview,
    format_push_result_body,
    primary_review_checkout,
    push_session_review_candidate,
    push_unpushed_repos,
    scan_unpushed_repos,
)
from ..notes.vibe_auto_push import read_projects_safe
from ..overlay.notes_display import format_visibility_indicator
from .notes_mode_constants import (
    NOTES_OVERLAY_COLOR,
    PUSH_RESULT_OVERLAY_COLOR,
    RouteDecision,
)


def review_summary(parts):
    """Keep the most actionable blockers visible in the corner toast.
    Parameters: parts - repository notices in queue order.
    Returns: compact text with the number of further rows in the panel.
    """
    print(f"parts={parts}")
    ordered = sorted(parts, key=lambda text: "conflict" not in text.lower())
    result = " · ".join(ordered[:3])
    if len(ordered) > 3:
        result += f" (+{len(ordered) - 3} more in Jobs)"
    print(result)
    return result


class NotesPushMixin:
    """Unpushed-commit push flow mixed into the notes controller."""

    _acc_review_scan_pending = False
    _failed_clear_pending = False
    _publication_lock = Lock()
    _approved_patches: deque[UnpushedPushCandidate] | None = None

    def clear_failed_jobs(self) -> None:
        """Schedule background cleanup of failed queue jobs and diverged push requests.

        Parameters: self - Notes controller sharing the jobs panel.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        panel = self.job_coordinator.panel if self.job_coordinator else None
        if panel is not None and not self._failed_clear_pending:
            self._failed_clear_pending = True
            paths = panel.failed_review_paths()
            self._unpushed_push_thread_runner(lambda: self._clear_failed_jobs_worker(paths))
        print(None)

    def _clear_failed_jobs_worker(self, paths: tuple[str, ...]) -> None:
        """Delete failed diverged push requests and drop failed transient queue jobs.

        Parameters: self - Notes controller; paths - failed review-push repository paths.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} paths={paths}")
        try:
            panel = self.job_coordinator.panel if self.job_coordinator else None
            cleared = panel.clear_failed_queue_jobs() if panel is not None else 0
            for path in paths:
                try:
                    removed = clear_failed_review_push_requests(path, runner=self._unpushed_push_runner)
                    if panel is not None:
                        removed = not panel.sync_review_push(
                            path, runner=self._unpushed_push_runner, dismiss=True,
                        ) or removed
                    cleared += int(removed)
                except Exception:
                    continue
            if cleared:
                self._notify_unpushed_push(f"Cleared {cleared} failed job(s).")
            else:
                self._notify_unpushed_push("No failed jobs to clear.")
        finally:
            self._failed_clear_pending = False
        print(None)

    def open_queued_push_review(self) -> None:
        """Start the jobs indicator review without blocking input forwarding.

        Parameters: self - Notes controller sharing the jobs panel and reviewer.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        panel = self.job_coordinator.panel if self.job_coordinator else None
        reviewer = self.review_controller
        if (panel and reviewer and not self.active and not reviewer.active
                and not reviewer.preparing_open and not self._acc_review_scan_pending
                and self._approved_patches is None):
            self._acc_review_scan_pending = True
            rows = panel.review_order()
            self._unpushed_push_thread_runner(lambda: self._load_queued_reviews(rows))
        print(None)

    def _load_queued_reviews(self, rows) -> None:
        """Collect every queued project's missing patches in panel order.

        Parameters: self - Notes controller; rows - immutable jobs captured at invocation.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} rows={rows}")
        try:
            panel = self.job_coordinator.panel
            panel.sync_review_batch(
                [path for path, job in rows if getattr(job, "review_destination", "")], runner=self._unpushed_push_runner,
            )
            # Refresh status, but never expand the clicked request or delivery set.
            current = dict(panel.review_order())
            rows = [(path, job) for path, job in rows if path in current]
            candidates = tuple(
                item for path, job in rows if getattr(current[path], "status", None) != STATUS_FAILED
                for item in queued_review_candidates(path, snapshot=job, runner=self._unpushed_push_runner)
            )
            if candidates:
                warnings = [
                    f"{Path(path).name}: {current[path].message}" for path, _ in rows
                    if getattr(current[path], "status", None) == STATUS_FAILED
                    or "conflict" in getattr(current[path], "message", "").lower()
                    or "refresh failed" in getattr(current[path], "message", "").lower()
                ]
                if warnings:
                    self._notify_unpushed_push("Review warnings — " + review_summary(warnings))
                self._open_queued_patch(review_plan(candidates, self._unpushed_push_runner), len(candidates))
            else:
                self._notify_unpushed_push(self._resolve_empty_review_queue(rows))
        finally:
            self._acc_review_scan_pending = False
        print(None)

    def _resolve_empty_review_queue(self, rows) -> str:
        """Advance ready pushes and summarize why no patches are open for review.

        Parameters: self - Notes controller; rows - queued panel rows captured at invocation.
        Returns: user-facing status summary explaining published or blocked repositories.
        """
        print(f"self={object.__repr__(self)} rows={rows}")
        panel = self.job_coordinator.panel if self.job_coordinator else None
        parts = []
        for path, job in rows:
            try:
                if job.review_requests and job.status != STATUS_FAILED and advance_review_push_queue(
                    path, allowed=job.review_requests, runner=self._unpushed_push_runner,
                ):
                    parts.append(f"Published {Path(path).name}")
                if panel is not None:
                    if job.review_requests and job.status != STATUS_FAILED:
                        panel.sync_review_push(path, runner=self._unpushed_push_runner)
                    updated = panel.review_push_jobs.get(path)
                    if updated:
                        parts.append(f"{Path(path).name}: {updated.message}")
            except Exception:
                parts.append(f"Could not check {Path(path).name}")
        result = review_summary(parts) if parts else "No queued patches are ready for review."
        print(result)
        return result

    def _open_queued_patch(self, candidates: ReviewPlan, total: int) -> None:
        """Open one committed diff and advance only after explicit submission.

        Parameters: self - Notes controller; candidates - remaining patches paired with later totals; total - original batch size.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} candidates={candidates} total={total}")
        reviewer = self.review_controller
        # Continuations run inside the current review's submission callback.
        continuing = len(candidates) < total
        if candidates and not self.active and (continuing or not reviewer.active) and not reviewer.preparing_open:
            current, following = candidates[0]
            reviewer.open_for_unpushed_project(
                current, following=following,
                batch_position=(total - len(candidates) + 1, total),
                on_reviewed=lambda item: None, on_close=lambda: None,
                save_submission=lambda item: request_review_push(item, publish=False, runner=self._unpushed_push_runner),
                on_push=lambda item: self._submit_queued_patch(item, candidates[1:], total),
            )
        print(None)

    def _submit_queued_patch(self, candidate, remaining, total: int) -> None:
        """Queue an approval in submission order and advance the visible review immediately.

        Parameters: self - Notes controller; candidate - approved patch; remaining - later patches; total - original batch size.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} candidate={candidate} remaining={remaining} total={total}")
        with self._publication_lock:
            start_worker = self._approved_patches is None
            if start_worker:
                self._approved_patches = deque()
            self._approved_patches.append(candidate)
        if start_worker:
            self._unpushed_push_thread_runner(self._publish_approved_patches)
        self._open_queued_patch(remaining, total)
        print(None)

    def _publish_approved_patches(self) -> None:
        """Serialize Git and panel updates without holding the submission lock during I/O.

        Parameters: self - Notes controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        while True:
            with self._publication_lock:
                if not self._approved_patches:
                    self._approved_patches = None
                    break
                candidate = self._approved_patches.popleft()
            try:
                detail = advance_saved_submission(candidate, runner=self._unpushed_push_runner)
                self._notify_unpushed_push(detail)
                self.job_coordinator.panel.sync_review_push(candidate.delivery_repo)
            except Exception as error:
                self._notify_unpushed_push(f"Review update failed for {candidate.project_name}: {error}")
        print(None)

    def open_acc_session_review(self, outline_id: str) -> None:
        """Schedule committed-change review for one tracked ACC terminal.

        Parameters: self - notes controller; outline_id - frame identity from ACC.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} outline_id={outline_id}")
        if (not self._acc_review_scan_pending and not self.active
                and self.review_controller is not None and not self.review_controller.active):
            self._acc_review_scan_pending = True
            self._unpushed_push_thread_runner(lambda: self._load_acc_session_review(outline_id))
        print(None)

    def _load_acc_session_review(self, outline_id: str) -> None:
        """Resolve the ACC frame and prepare its eligible committed diffs.

        Parameters: self - notes controller; outline_id - frame identity from ACC.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} outline_id={outline_id}")
        try:
            snapshot = read_published_snapshot()
            matches = [
                row for row in snapshot.get("entries", ())
                if isinstance(row, dict) and row.get("tmux_name")
                and outline_id == (row.get("note_id") or row["tmux_name"])
            ] if snapshot_is_fresh(snapshot) else []
            if len(matches) == 1:
                paths = edited_worktrees(matches[0])
                if not paths:
                    self._notify_unpushed_push("No edited worktrees recorded for this session.")
                    print(None)
                    return
                candidates = build_session_review_candidates(
                    paths, runner=self._unpushed_push_runner, exact_checkout=True,
                )
                eligible = self._session_ranges(paths, candidates)
                if eligible:
                    self._open_acc_review(eligible, matches[0]["tmux_name"])
                elif (not candidates and not self.active
                      and not self.review_controller.active
                      and not self.review_controller.preparing_open):
                    # An edited task can have a diff without its own push destination.
                    name = matches[0]["tmux_name"]
                    self.review_controller.open_for_title(name, tmux_name=name)
                else:
                    self._notify_unpushed_push("No outgoing commits with a push target outside vibe mode.")
        finally:
            self._acc_review_scan_pending = False
        print(None)

    def _session_ranges(self, paths, candidates):
        """Keep session order and include verifiable local ranges without enabling pushes.
        Parameters: self - Notes controller; paths - exact ACC edit scope; candidates - pushable ranges.
        Returns: eligible committed reviews for this CLI.
        """
        print(f"self={object.__repr__(self)} paths={paths} candidates={len(candidates)}")
        by_path = {item.repo_path: item for item in candidates}
        ranges = []
        for path in paths:
            item = by_path.get(path)
            if item is None and len(paths) > 1:
                item = local_range(path, self._unpushed_push_runner)
            if item is None:
                continue
            if (getattr(item, "delivery_repo", "") or
                    (isinstance(item, LocalRange) and stack_review_required(path)) or
                    not self._acc_candidate_is_vibe(item)):
                ranges.append(item)
        result = tuple(ranges)
        print([item.repo_path for item in result])
        return result

    def _acc_candidate_is_vibe(self, candidate: UnpushedPushCandidate | LocalRange) -> bool:
        """Read the repository's current vibe preference without touching Notes data.

        Parameters: self - notes controller; candidate - selected repository branch.
        Returns: whether all project tags for that repository enable vibe mode.
        """
        print(f"self={object.__repr__(self)} candidate={candidate.repo_path}")
        repo = primary_review_checkout(candidate.repo_path, runner=self._unpushed_push_runner)
        matches = [
            project for project in read_projects_safe(self.store)
            if project.path and str(Path(project.path).expanduser().resolve()) == repo
        ]
        result = bool(matches) and all(project.vibe for project in matches)
        print(result)
        return result

    def _open_acc_review(self, candidates: tuple[UnpushedPushCandidate | LocalRange, ...], tmux_name: str) -> None:
        """Open the eligible session branches in one review overlay.

        Parameters: self - notes controller; candidates - eligible pinned session patches; tmux_name - originating terminal.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} candidates={len(candidates)} {tmux_name=}")
        plan = SessionReview([
            SessionPatch(item, *patch_inventory(item, self._unpushed_push_runner))
            for item in candidates
        ], tmux_name=tmux_name)
        if candidates and not self.active and not self.review_controller.active:
            store = getattr(self.review_controller, "state_store", None)
            if isinstance(store, ReviewStateStore):
                plan.resume(saved_positions(store, "push"))
            current, following = plan.select(0)
            self.review_controller.open_for_unpushed_project(
                current, following=following,
                session_plan=plan,
                on_push=lambda item: self._unpushed_push_thread_runner(
                    lambda: self._push_acc_reviewed_candidate(item)
                ),
                on_reviewed=self._record_acc_review,
                on_close=lambda: None,
            )
        print(None)

    def _record_acc_review(self, candidate: UnpushedPushCandidate) -> None:
        """Save completion and wake any previously requested push.

        Parameters: self - Notes controller; candidate - completed committed review.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} candidate={candidate}")

        def work() -> None:
            """Record the exact approval and recheck queued requests.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            if record_default_review(candidate, runner=self._unpushed_push_runner):
                published = advance_review_push_queue(candidate.delivery_repo, runner=self._unpushed_push_runner)
                if published:
                    self._notify_unpushed_push(f"Published queued review to {candidate.display_target}")
                refresh = getattr(self.review_controller, "refresh_queued_review_hint", None)
                if refresh is not None:
                    refresh(candidate.delivery_repo, published=bool(published), runner=self._unpushed_push_runner)
            print(None)

        if getattr(candidate, "delivery_head", ""):
            self._unpushed_push_thread_runner(work)
        print(None)

    def _push_acc_reviewed_candidate(self, candidate: UnpushedPushCandidate) -> None:
        """Recheck vibe mode and publish one explicitly approved session branch.

        Parameters: self - notes controller; candidate - approved commit and destination.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} candidate={candidate}")
        if getattr(candidate, "delivery_repo", ""):
            try:
                detail = request_review_push(candidate, runner=self._unpushed_push_runner)
            except RuntimeError as error:
                detail = str(error)
            refresh = getattr(self.review_controller, "refresh_queued_review_hint", None)
            if (
                refresh is not None and getattr(self.review_controller, "queued_review_hint", None) is not None
                and detail.startswith("Queued")
            ):
                refresh(candidate.delivery_repo, waiting=detail, runner=self._unpushed_push_runner)
            else:
                self._notify_unpushed_push(detail)
            print(None)
            return
        if self._acc_candidate_is_vibe(candidate):
            results = [(candidate.push_key, False, "Vibe mode was enabled during review.")]
        else:
            results = push_session_review_candidate(candidate, runner=self._unpushed_push_runner)
        self._finish_unpushed_pushes((candidate,), results)
        print(None)

    def _open_unpushed_overview(self) -> RouteDecision:
        """Open a read-only overview and scan repositories off the evdev thread."""
        self.mode = "unpushed_overview"
        self._unpushed_overview_page = 0
        projects = tuple((project.name, project.path) for project in self._projects)
        scan_state, generation = self._claim_unpushed_overview_scan()
        self.log_entry(
            "notes_mode.py:unpushed_overview_open",
            projects=len(projects),
            cached=scan_state == "ready",
            reused_scan=scan_state == "loading",
        )
        self.overlay.set_color(NOTES_OVERLAY_COLOR)
        if scan_state == "ready":
            self.overlay.update(self._render_unpushed_overview())
        else:
            self.overlay.update("↑ unpushed repositories · scanning… · Esc back")
            if scan_state == "started":
                assert generation is not None
                self._schedule_unpushed_overview_scan(projects, generation)
            else:
                # A very fast worker can finish between the state check and
                # painting "scanning". Repaint its result instead of leaving
                # the completed recap covered by stale progress text.
                with self._unpushed_overview_lock:
                    ready = self._unpushed_overview_ready
                if ready:
                    self.overlay.update(self._render_unpushed_overview())
        return False, None, None

    def _prefetch_unpushed_overview(self) -> None:
        """Warm the recap snapshot after browse opens without blocking input."""
        projects = tuple((project.name, project.path) for project in self._projects)
        scan_state, generation = self._claim_unpushed_overview_scan()
        if scan_state != "started":
            return
        self.log_entry(
            "notes_mode.py:unpushed_overview_prefetch_started",
            projects=len(projects),
        )
        assert generation is not None
        self._schedule_unpushed_overview_scan(projects, generation)

    def _claim_unpushed_overview_scan(self) -> tuple[str, int | None]:
        """Atomically reuse a pending recap or claim one new background scan."""
        with self._unpushed_overview_lock:
            if self._unpushed_overview_ready:
                return "ready", None
            if self._unpushed_overview_loading:
                return "loading", None
            self._unpushed_overview_rows = ()
            self._unpushed_overview_loading = True
            self._unpushed_overview_ready = False
            self._unpushed_overview_generation += 1
            return "started", self._unpushed_overview_generation

    def _schedule_unpushed_overview_scan(
        self,
        projects: tuple[tuple[str, str | None], ...],
        generation: int,
    ) -> None:
        """Run a claimed recap scan and publish only its current result."""

        def scan() -> None:
            rows = scan_unpushed_repos(
                projects, runner=self._unpushed_push_runner, logger=self.logger
            )
            with self._unpushed_overview_lock:
                current = (
                    self.active
                    and generation == self._unpushed_overview_generation
                )
                if current:
                    self._unpushed_overview_rows = rows
                    self._unpushed_overview_loading = False
                    self._unpushed_overview_ready = True
                    show_result = self.mode == "unpushed_overview"
                else:
                    show_result = False
            if not current:
                return
            if show_result:
                self.overlay.update(self._render_unpushed_overview())
            self.log_entry(
                "notes_mode.py:unpushed_overview_ready", repositories=len(rows)
            )

        self._unpushed_push_thread_runner(scan)

    def _render_unpushed_overview(self) -> str:
        """Render a bounded page so numerous repositories remain readable."""
        rows = self._unpushed_overview_rows
        page_size = 5
        pages = max(1, (len(rows) + page_size - 1) // page_size)
        self._unpushed_overview_page = min(self._unpushed_overview_page, pages - 1)
        lines = [
            f"↑ unpushed repositories · {len(rows)} repo(s) · "
            f"page {self._unpushed_overview_page + 1}/{pages}"
        ]
        if self._unpushed_overview_loading:
            return "↑ unpushed repositories · scanning… · Esc back"
        if not rows:
            lines.append("No local-only project commits found.")
        start = self._unpushed_overview_page * page_size
        for row in rows[start:start + page_size]:
            lines.append(
                f"• {row.name} — {row.identity}"
                f"{format_visibility_indicator(row.visibility)} "
                f"· local-only {row.ahead} · ↓{row.behind}"
            )
            lines.append(
                f"  {row.branch} → {row.upstream} · "
                f"{'modified' if row.dirty else 'clean'}"
            )
            lines.append(f"  last: {row.latest}")
            lines.append(f"  {row.path}")
        lines.append("←/→ page · Esc back · local tracking refs (no fetch)")
        return "\n".join(lines)

    def _start_unpushed_push(self, *, private_only: bool = False) -> RouteDecision:
        """Schedule an unpushed-commit plan off the grabbed input thread.

        Collecting visibility (``gh``) and running ``git push`` must never run
        on the grabbed hotkey/evdev thread. This method only arms a worker via
        :attr:`_unpushed_push_thread_runner` and returns immediately.

        Prefers :attr:`job_coordinator` so the scan shows as a ``Repo scan``
        job in the bottom-right panel (and queues behind running work) instead
        of racing an unrelated background thread.

        Args:
            private_only: When ``True`` (Ctrl+Alt+P), retain only candidates
                whose visibility is verified private.

        Returns:
            A swallow decision; the worker queues eligible current branches.
        """
        self.log_entry(
            "notes_mode.py__start_unpushed_push",
            via_coordinator=self.job_coordinator is not None,
            private_only=private_only,
        )
        if self.job_coordinator is not None:
            def work(progress) -> None:
                """Run the scan/plan step on the queue worker.

                Args:
                    progress: ``(percent, message)`` sink from the job queue.
                """
                self._unpushed_push_prepare_worker(
                    progress=progress, private_only=private_only
                )

            self.job_coordinator.enqueue(
                kind=KIND_REPO_SCAN,
                label="Unpushed commits (private)" if private_only
                else "Unpushed commits",
                work=work,
            )
            return False, None, None
        self._unpushed_push_thread_runner(
            lambda: self._unpushed_push_prepare_worker(private_only=private_only)
        )
        return False, None, None
    def _project_unpushed_rows_for_push(
        self,
    ) -> list[tuple[str, str | None]]:
        """Return ``(name, path)`` rows for visible project repos.

        Returns:
            Rows consumed by :func:`build_local_branch_push_plan`.
        """
        rows: list[tuple[str, str | None]] = []
        for project in self._projects:
            if project.hidden:
                continue
            rows.append((project.name, project.path))
        return rows
    def _unpushed_push_prepare_worker(
        self,
        progress: Callable[[int, str], None] | None = None,
        *,
        private_only: bool = False,
    ) -> None:
        """Scan and immediately push eligible primary checkouts' current branches.

        Runs as a ``Repo scan`` job or a background worker. The hotkey itself
        authorizes these pushes; no picker, diff review, or confirmation is
        required. Ctrl+Alt+P keeps only verified-private repositories.

        Args:
            progress: Optional queue progress sink.
            private_only: Whether to exclude public and unknown repositories.
        """
        if progress is not None:
            progress(10, "Scanning repos…")
        plan = build_local_branch_push_plan(
            self._project_unpushed_rows_for_push(),
            runner=self._unpushed_push_runner,
            logger=self.logger,
            current_branch_only=True,
        )
        for candidate in plan.candidates:
            self._project_visibility_cache.put(
                candidate.repo_path, candidate.visibility
            )
        candidates = tuple(
            candidate for candidate in plan.candidates
            if not private_only or candidate.visibility == "private"
        )
        self.log_entry(
            "notes_mode.py__unpushed_push_plan",
            gate=plan.gate,
            branches=len(candidates),
            visibilities=[candidate.visibility for candidate in candidates],
            private_only=private_only,
        )
        if not candidates:
            if progress is not None:
                progress(100, "Nothing to push")
            self._notify_unpushed_push(
                "No private unpushed project commits to push." if private_only
                else "No unpushed project commits to push."
            )
            return
        for candidate in candidates:
            # Already on the scan worker: enqueue a per-project job, or push
            # inline here if no coordinator is installed. Never on evdev.
            self._execute_unpushed_push(candidate)
        if progress is not None:
            progress(100, f"{len(candidates)} branch(es) scheduled")

    def _enter_unpushed_push_menu(
        self,
        candidates: Sequence[UnpushedPushCandidate],
        *,
        private_only: bool = False,
    ) -> RouteDecision:
        """Open the single-candidate picker before any push."""
        self._pending_unpushed_push = None
        self._unpushed_push_candidates = tuple(candidates)
        self._unpushed_push_cursor = 0
        self._unpushed_push_reviewed_path = None
        self._unpushed_push_reviewed_paths.clear()
        self._unpushed_private_only_push_menu = private_only
        self.mode = "unpushed_push"
        self.log_entry(
            "notes_mode.py__enter_unpushed_push_menu",
            branches=len(self._unpushed_push_candidates),
        )
        self.overlay.set_color(NOTES_OVERLAY_COLOR)
        self.overlay.update(self._render_unpushed_push_menu())
        return False, None, None

    def _current_unpushed_push_candidate(self) -> UnpushedPushCandidate | None:
        """Return the highlighted candidate, or ``None`` for an empty menu."""
        candidates = self._unpushed_push_candidates
        if not candidates:
            return None
        self._unpushed_push_cursor %= len(candidates)
        return candidates[self._unpushed_push_cursor]

    def _open_unpushed_push_review(self) -> RouteDecision:
        """Open the shared code reviewer for the highlighted push candidate."""
        candidate = self._current_unpushed_push_candidate()
        reviewer = self.review_controller
        if candidate is None or reviewer is None:
            self.log_entry(
                "notes_mode.py:unpushed_push_review_unavailable",
                candidate=candidate is not None,
                reviewer=reviewer is not None,
            )
            return False, None, None
        self.log_entry(
            "notes_mode.py__open_unpushed_push_review",
            project=candidate.project_name,
            path=candidate.repo_path,
            branch=candidate.branch_name or "",
        )
        return reviewer.open_for_unpushed_project(
            candidate,
            on_push=self._push_reviewed_candidate,
            on_reviewed=self._mark_unpushed_push_reviewed,
            on_close=self._return_from_unpushed_push_review,
        )

    def _mark_unpushed_push_reviewed(
        self, candidate: UnpushedPushCandidate
    ) -> None:
        """Record a candidate only after its reviewer reaches the final file."""
        self._unpushed_push_reviewed_path = candidate.push_key
        self._unpushed_push_reviewed_paths.add(candidate.push_key)
        self.log_entry(
            "notes_mode.py__unpushed_push_review_completed",
            project=candidate.project_name,
            path=candidate.repo_path,
            branch=candidate.branch_name or "",
        )

    def _return_from_unpushed_push_review(self) -> None:
        """Restore the candidate menu after the shared reviewer closes."""
        if not self.active:
            return
        self.mode = "unpushed_push"
        self.overlay.set_color(NOTES_OVERLAY_COLOR)
        self.overlay.show("", centered=True)
        self.overlay.update(self._render_unpushed_push_menu())
        self.log_entry(
            "notes_mode.py__return_from_unpushed_push_review",
            reviewed_path=self._unpushed_push_reviewed_path or "",
        )

    def _leave_unpushed_push_menu(self) -> RouteDecision:
        """Leave the candidate picker without scheduling any push."""
        self._pending_unpushed_push = None
        self._unpushed_push_candidates = ()
        self._unpushed_push_cursor = 0
        self._unpushed_push_reviewed_path = None
        self._unpushed_push_reviewed_paths.clear()
        self._unpushed_private_only_push_menu = False
        self.mode = "view"
        self.overlay.set_color(NOTES_OVERLAY_COLOR)
        self.overlay.update(self._render_view())
        self.log_entry("notes_mode.py__leave_unpushed_push_menu")
        return False, None, None

    def _push_reviewed_candidate(self, candidate: UnpushedPushCandidate) -> None:
        """Queue the one candidate reviewed in the shared code screen."""
        if self._candidate_requires_push_review(candidate) and (
            candidate.push_key not in self._unpushed_push_reviewed_paths
        ):
            self.log_entry(
                "notes_mode.py:unpushed_push_candidate_blocked_unreviewed",
                project=candidate.project_name,
                path=candidate.repo_path,
                branch=candidate.branch_name or "",
            )
            return
        self._queue_approved_unpushed_push(candidate)

    def _candidate_requires_push_review(
        self, candidate: UnpushedPushCandidate
    ) -> bool:
        """Require review unless every linked project for this repo is Vibe."""
        projects = tuple(
            item
            for item in self._projects
            if item.name == candidate.project_name
            or (item.path and item.path == candidate.repo_path)
        )
        return not projects or any(not item.vibe for item in projects)

    def _queue_approved_unpushed_push(
        self, candidate: UnpushedPushCandidate
    ) -> None:
        """Return to the notes list and queue exactly one approved branch."""
        self._pending_unpushed_push = None
        self._unpushed_push_candidates = ()
        self._unpushed_push_cursor = 0
        self._unpushed_push_reviewed_path = None
        self._unpushed_push_reviewed_paths.clear()
        self._unpushed_private_only_push_menu = False
        self.mode = "view"
        self.overlay.set_color(NOTES_OVERLAY_COLOR)
        self.overlay.show("", centered=True)
        self.overlay.update(self._render_view())
        self.log_entry(
            "notes_mode.py__queue_approved_unpushed_push",
            branch=candidate.branch_name or "",
        )
        if self.job_coordinator is not None:
            self._execute_unpushed_push(candidate)
            return
        self._unpushed_push_thread_runner(
            lambda: self._execute_unpushed_push(candidate)
        )

    def _execute_unpushed_push(
        self, candidate: UnpushedPushCandidate
    ) -> None:
        """Push one hotkey or manual-review candidate (worker only).

        Prefers :attr:`job_coordinator` so the target shows as a
        ``Git push`` job in the bottom-right panel. Without a coordinator the
        push runs inline on the calling worker.

        Args:
            candidate: One branch authorized by a hotkey or manual review.
        """
        if self.job_coordinator is not None:
            self._enqueue_unpushed_push_job(candidate)
            return
        results = push_unpushed_repos(
            (candidate,),
            runner=self._unpushed_push_runner,
            logger=self.logger,
        )
        self._finish_unpushed_pushes((candidate,), results)

    def _enqueue_unpushed_push_job(
        self, candidate: UnpushedPushCandidate
    ) -> None:
        """Queue one branch's ``Git push`` job on the shared queue.

        The final job reports the result popup after the push completes.

        Args:
            candidate: One branch authorized by a hotkey or manual review.
        """
        coordinator = self.job_coordinator
        if coordinator is None:  # pragma: no cover - guarded by the caller
            return
        self.log_entry(
            "notes_mode.py__enqueue_unpushed_push_job",
            branch=candidate.branch_name or "",
        )

        def work(progress) -> None:
            """Run the selected branch push on the job worker."""
            progress(10, f"Pushing {candidate.job_label}…")
            pushed = push_unpushed_repos(
                (candidate,),
                runner=self._unpushed_push_runner,
                logger=self.logger,
            )
            ok = all(state for _path, state, _detail in pushed)
            progress(100, "Pushed" if ok else "Push failed")
            self._finish_unpushed_pushes((candidate,), pushed)
            if not ok:
                # Surface the failure on the job row (queue marks it red).
                raise RuntimeError(f"Push failed: {candidate.job_label}")

        coordinator.enqueue(
            kind=KIND_REPO_PUSH,
            label=candidate.job_label,
            work=work,
        )
    def _finish_unpushed_pushes(
        self,
        candidates: tuple[UnpushedPushCandidate, ...] | list[UnpushedPushCandidate],
        results: Sequence[tuple[str, bool, str]],
    ) -> None:
        """Report push results: cache refresh, logging, and the result popup.

        Args:
            candidates: Branches that were attempted (drives the result body).
            results: ``(candidate_key, ok, detail)`` rows from the push helper.
        """
        ok_count = sum(1 for _path, ok, _detail in results if ok)
        fail_count = len(results) - ok_count
        successful = {key for key, ok, _detail in results if ok}
        successful_paths = {
            candidate.repo_path
            for candidate in candidates
            if candidate.push_key in successful
        }
        for path in successful_paths:
            self._project_unpushed_cache.invalidate(path, recompute=True)
        self.log_entry(
            "notes_mode.py__unpushed_push_results",
            ok=ok_count,
            failed=fail_count,
            total=len(results),
        )
        body = format_push_result_body(candidates, results)
        # Prefer the dismissible green result popup (lists what was pushed).
        # Fall back to a short corner toast when notes mode is closed or no
        # confirm overlay is wired.
        if self.active and self.mode == "view":
            self._show_push_result_popup(body)
            try:
                self.overlay.update(self._render_view())
            except Exception as error:  # pragma: no cover - defensive UI boundary
                self.logger.warn(
                    "notes_mode.py:unpushed_push_redraw", error=str(error)
                )
            return
        if fail_count == 0:
            self._notify_unpushed_push(
                f"Pushed unpushed branches ({ok_count} target(s))."
            )
        else:
            self._notify_unpushed_push(
                f"Push finished: {ok_count} ok, {fail_count} failed."
            )
    def _show_push_result_popup(self, body: str) -> None:
        """Arm the green post-push result popup (dismissed by any key).

        Args:
            body: Multi-line summary from :func:`format_push_result_body`.
        """
        self._pending_push_result = body
        self.log_entry(
            "notes_mode.py__show_push_result",
            lines=body.count("\n") + 1,
        )
        if self.confirm_overlay is not None:
            self._show_confirmation_popup(body, color=PUSH_RESULT_OVERLAY_COLOR)
    def _unpushed_push_confirmation_line(self) -> str:
        """Return the inline fallback body for a pending unpushed-push confirm."""
        pending = self._pending_unpushed_push
        if pending is None:
            return "⚠ push unpushed commits? enter-confirm  esc-cancel"
        preview = pending.get("preview")
        if isinstance(preview, str) and preview.strip():
            return preview
        return "⚠ push unpushed commits? enter-confirm  esc-cancel"
    def _show_unpushed_push_confirm_popup(self) -> None:
        """Render the public unpushed-push preview in the centered popup.

        Lists each repository identity and the commit subjects that would be
        pushed. No-op when no popup overlay is wired (inline footer is used).
        """
        if self.confirm_overlay is None or self._pending_unpushed_push is None:
            return
        body = self._unpushed_push_confirmation_line()
        self._show_confirmation_popup(body)
    def _notify_unpushed_push(self, message: str) -> None:
        """Best-effort user feedback for unpushed-push outcomes.

        Args:
            message: Short status line (no secrets).
        """
        self.log_entry("notes_mode.py__unpushed_push_notify", message=message)
        notifier = self.workflow_notifier
        if notifier is None or not hasattr(notifier, "present_corner_toast"):
            return
        try:
            notifier.present_corner_toast(
                f"↑ {message}", corner="top-center"
            )
        except Exception as error:  # pragma: no cover - defensive UI boundary
            self.logger.warn(
                "notes_mode.py:unpushed_push_notify", error=str(error)
            )
    def _footer_primary_unpushed_cache(self):
        """Prime and return the footer's background primary commit cache.

        Parameters: self - notes controller.
        Returns: primary pending-commit cache.
        """
        cache = getattr(self, "_project_primary_unpushed_cache", None)
        if cache is None:
            from ..notes.project_unpushed import ProjectUnpushedCache, compute_primary_local_only_count
            cache = ProjectUnpushedCache(
                logger=self.logger, on_update=self._on_browse_git_cache_update,
                count_function=compute_primary_local_only_count,
                metric_name="primary_local_only",
            )
            self._project_primary_unpushed_cache = cache
        cache.prime([project.path for project in self._projects if not project.hidden])
        return cache

    def _public_unpushed_total(self) -> int:
        """Sum primary pending commits in visible public repositories.

        Parameters: self - notes controller.
        Returns: public primary pending commit count.
        """
        cache = self._footer_primary_unpushed_cache()
        total = 0
        seen_paths: set[str] = set()
        for project in self._projects:
            if project.hidden or not project.path:
                continue
            try:
                key = str(
                    Path(project.path).expanduser().resolve(strict=False)
                )
            except OSError:
                continue
            if key in seen_paths:
                continue
            seen_paths.add(key)
            unpushed = cache.peek(project.path)
            if not isinstance(unpushed, int) or unpushed <= 0:
                continue
            if self._project_visibility_cache.get(project.path) != "public":
                continue
            total += unpushed
        return total

    def _local_unpushed_commit_total(self) -> int:
        """Sum primary pending commits across visible repositories.

        Parameters: self - notes controller.
        Returns: primary pending commit count.
        """
        cache = self._footer_primary_unpushed_cache()
        total = 0
        seen_paths: set[str] = set()
        for project in self._projects:
            if project.hidden or not project.path:
                continue
            try:
                key = str(
                    Path(project.path).expanduser().resolve(strict=False)
                )
            except OSError:
                continue
            if key in seen_paths:
                continue
            seen_paths.add(key)
            count = cache.peek(project.path)
            if isinstance(count, int) and count > 0:
                total += count
        return total

    def _off_main_commit_total(self) -> int:
        """Return unique local commits outside main/master across visible repos.

        The commit-count cache is primed in the background with the other
        footer Git data. This render-thread read is peek-only, and duplicate
        project tags for one checkout contribute only once.
        """
        cache = getattr(self, "_project_off_main_cache", None)
        if cache is None:
            return 0
        total = 0
        seen_paths: set[str] = set()
        for project in self._projects:
            if project.hidden or not project.path:
                continue
            try:
                key = str(
                    Path(project.path).expanduser().resolve(strict=False)
                )
            except OSError:
                continue
            if key in seen_paths:
                continue
            seen_paths.add(key)
            count = cache.peek(project.path)
            if isinstance(count, int) and count > 0:
                total += count
        return total
