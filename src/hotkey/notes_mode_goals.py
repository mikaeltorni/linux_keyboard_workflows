"""Goal refinement and brain-dump background subsystem for the notes overlay.

Both features share the same shape: the controller collects a target set,
enqueues a background job, receives progress callbacks from the worker thread,
and drains those callbacks on the hotkey thread so overlay updates stay
single-threaded. Rust handles selection, note updates and overlay transitions.
"""

from __future__ import annotations

import uuid

from .. import native
from ..notes.job_queue import (
    KIND_BRAIN_DUMP,
)
from ..notes.goal_refinement import (
    GoalRefinementProgress,
    GoalRefinementResult,
)
from ..notes.task_split import TaskSplitResult
from ..notes.brain_dump import (
    BrainDumpProgress,
    BrainDumpResult,
)
from ..notes.notes_store import (
    NoteEntry,
)
from ..service_console import show_message
from .notes_mode_constants import (
    BRAIN_DUMP_OVERLAY_COLOR,
    GOAL_REFINEMENT_OVERLAY_COLOR,
    NOTES_OVERLAY_COLOR,
    RouteDecision,
)


class NotesGoalsMixin:
    """Goal-refinement and brain-dump job orchestration for the notes overlay."""

    def _open_backlog_review(self) -> RouteDecision:
        """Capture every todo, including tasks hidden by the browse filter.

        Parameters: self - controller.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().open_backlog(self, GOAL_REFINEMENT_OVERLAY_COLOR)
        print((False, None, None))
        return False, None, None

    def _backlog_review_target(self) -> NoteEntry | None:
        """Return the snapshot entry at the current review position.

        Parameters: self - controller.
        Returns: current review entry or None.
        """
        print(f"self={object.__repr__(self)}")
        entry = native.review_module().backlog_target(self)
        print("result=<private>")
        return entry

    def _return_from_backlog_action(self, *, applied: bool = False) -> None:
        """Resume review after an AI proposal is applied or cancelled.

        Parameters: self - controller; applied - advance after applying changes.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} applied={applied}")
        native.review_module().resume_backlog(self, applied, GOAL_REFINEMENT_OVERLAY_COLOR, NOTES_OVERLAY_COLOR)
        print(None)

    def _start_task_split(self, target: NoteEntry | None = None) -> RouteDecision:
        """Start F12 model generation for one selected todo task off-thread.

        Parameters: self - controller; target - selected todo.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)} target=<private>")
        native.review_module().start_split(self, target, GOAL_REFINEMENT_OVERLAY_COLOR)
        print((False, None, None))
        return False, None, None

    def _queue_task_split_generation(
        self, target: NoteEntry, *, instructions: str = ""
    ) -> None:
        """Queue an initial or user-reprompted split without blocking input.

        Parameters: self - controller; target - selected todo; instructions - split revision text.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} target=<private> instructions=<private>")
        request_id, target, _, use_project_context, revision = native.review_module().prepare_split(
            self, target, instructions
        )

        def _run() -> None:
            """Generate a proposal and publish it if still current.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            try:
                result = native.review_module().generate_split(
                    self, target, use_project_context, revision
                )
            except Exception as error:  # background API boundary
                self.logger.error("notes_mode.py:task_split_failed", error=str(error))
                result = TaskSplitResult("error", detail=str(error))
            with self._task_split_lock:
                if request_id != self._task_split_request_id:
                    print(None)
                    return
                self._task_split_pending = (request_id, result)
            if self._external_edit_wakeup is not None:
                self._external_edit_wakeup()
            print(None)

        self._task_split_thread_runner(_run)
        print(None)

    def _open_task_split_prompt(self) -> RouteDecision:
        """Open the centered popup that collects split revision instructions.

        Parameters: self - controller.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().split_prompt(self, True, GOAL_REFINEMENT_OVERLAY_COLOR)
        print((False, None, None))
        return False, None, None

    def _refresh_task_split_prompt(self) -> None:
        """Repaint the active reprompt surface after one text edit.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().split_prompt(self, False, GOAL_REFINEMENT_OVERLAY_COLOR)
        print(None)

    def drain_task_split_progress(self) -> None:
        """Apply one worker result on the hotkey thread, ignoring stale requests.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        with self._task_split_lock:
            pending = self._task_split_pending
            self._task_split_pending = None
        native.review_module().drain_split(self, pending)
        print(None)

    def _queue_task_split_apply(self) -> None:
        """Back up and atomically replace the parent on the background worker.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        prepared = native.review_module().prepare_split(self, None, "")
        if prepared is None:
            print(None)
            return
        request_id, target, tasks, _, _ = prepared

        def _run() -> None:
            """Replace a parent and publish the worker result.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            try:
                applied = native.review_module().apply_split(self, target, tasks, TaskSplitResult)
            except Exception as error:  # defensive persistence boundary
                self.logger.error(
                    "notes_mode.py:task_split_apply_failed", error=str(error)
                )
                applied = TaskSplitResult("apply_failed", detail=str(error))
            with self._task_split_lock:
                if request_id != self._task_split_request_id:
                    print(None)
                    return
                self._task_split_pending = (request_id, applied)
            if self._external_edit_wakeup is not None:
                self._external_edit_wakeup()
            print(None)

        self._task_split_thread_runner(_run)
        print(None)

    def enter_brain_dump_compose(self, preserve: bool = False) -> RouteDecision:
        """Open the compose editor as a multi-line brain dump capture.

        Parameters: self - controller; preserve - keep the compose buffer.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)} preserve={preserve}")
        decision = native.review_module().compose_dump(self, preserve, BRAIN_DUMP_OVERLAY_COLOR)
        show_message(
            "§ brain dump open. One line per note (Shift+Enter for a new line); "
            "press Enter or Esc to save them all and let Qwen Flash assign "
            "projects."
        )
        print("result=<private>")
        return decision

    def _goal_selected_targets(self) -> tuple[NoteEntry, ...]:
        """Return the highlighted note or marked notes in display order.

        Parameters: self - controller.
        Returns: selected entries in display order.
        """
        print(f"self={object.__repr__(self)}")
        result = native.review_module().goal_targets(self)
        print("result=<private>")
        return result

    def _start_goal_refinement(self, target: NoteEntry | None = None) -> RouteDecision:
        """Start F8 refinement for the current note selection off-thread.

        Parameters: self - controller; target - selected todo.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)} target=<private>")
        native.review_module().start_refinement(self, target, GOAL_REFINEMENT_OVERLAY_COLOR)
        print((False, None, None))
        return False, None, None

    def _queue_goal_generation(self, answers: str = "") -> None:
        """Queue one Qwen clarification/final pass and render its progress.

        Parameters: self - controller; answers - clarification text.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} answers=<private>")
        request_id, targets, questions, stores = native.review_module().prepare_refinement(
            self, False, GoalRefinementProgress
        )

        def _run() -> None:
            """Run refinement and queue progress for the active request.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            try:
                result = native.review_module().generate_refinement(
                    self, targets, questions, stores, answers,
                    lambda progress: self._queue_goal_refinement_progress(
                        progress, request_id=request_id
                    ),
                )
            except Exception as error:  # defensive worker boundary
                self.logger.error(
                    "notes_mode.py:goal_refinement_worker_failed",
                    error=str(error),
                )
                result = GoalRefinementResult("error", detail=str(error))
            message = {
                "questions": "Questions ready.",
                "ready": "Improvement ready for review.",
            }.get(result.status, "Goal improvement failed.")
            self._queue_goal_refinement_progress(
                GoalRefinementProgress(100, message),
                result=result,
                request_id=request_id,
            )
            print(None)

        self._goal_refinement_thread_runner(_run)
        print(None)

    def _queue_goal_refinement_progress(
        self,
        progress: GoalRefinementProgress,
        *,
        result: GoalRefinementResult | None = None,
        request_id: int | None = None,
    ) -> None:
        """Queue a refinement worker update and wake the interceptor loop.

        Parameters: self - controller; progress - progress update or panel callback; result - optional worker result; request_id - request generation.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} progress=<private> result=<private> request_id={request_id}")
        with self._goal_refinement_lock:
            if request_id is not None and request_id != self._goal_refinement_request_id:
                print(None)
                return
            self._goal_refinement_pending = (progress, result)
        if self._external_edit_wakeup is not None:
            self._external_edit_wakeup()
        print(None)

    def _cancel_goal_generation(self) -> None:
        """Discard callbacks from a cancelled request before reviewing another task.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        with self._goal_refinement_lock:
            self._goal_refinement_request_id += 1
            self._goal_refinement_pending = None
        self._goal_refinement_running = False
        self._goal_refinement_result = None
        self.logger.info("notes_mode.py:goal_refinement_generation_cancelled")
        print(None)

    def drain_goal_refinement_progress(self) -> None:
        """Apply the latest worker update on the hotkey thread.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        with self._goal_refinement_lock:
            pending = self._goal_refinement_pending
            self._goal_refinement_pending = None
        native.review_module().drain_refinement(self, pending)
        print(None)

    def _queue_goal_apply(self) -> None:
        """Backup and apply accepted refinements on the worker thread.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        prepared = native.review_module().prepare_refinement(self, True, GoalRefinementProgress)
        if prepared is None:
            print(None)
            return
        request_id, original_by_id, refined_by_id, _ = prepared

        def _run() -> None:
            """Validate, back up and apply refinements.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            try:
                count = native.review_module().apply_refinement(
                    self, original_by_id, refined_by_id,
                    lambda: self._queue_goal_refinement_progress(
                        GoalRefinementProgress(25, "Creating timestamped backup…"),
                        request_id=request_id,
                    ),
                )
                applied = GoalRefinementResult("applied", detail=f"Improved {count} note(s)")
            except Exception as error:  # defensive persistence boundary
                self.logger.error(
                    "notes_mode.py:goal_refinement_apply_failed", error=str(error)
                )
                applied = GoalRefinementResult("apply_failed", detail=str(error))
            self._queue_goal_refinement_progress(
                GoalRefinementProgress(
                    100,
                    "Notes improved." if applied.status == "applied" else "Could not apply improvements.",
                ),
                result=applied,
                request_id=request_id,
            )
            print(None)

        self._goal_refinement_thread_runner(_run)
        print(None)

    def _save_brain_dump(self, note: str) -> None:
        """Store every dumped line as its own note, then tag them in background.

        Parameters: self - controller; note - raw compose buffer.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} note=<private>")
        native.review_module().save_dump(self, note, uuid.uuid4)
        print(None)

    def _start_brain_dump(self, note_ids: tuple[str, ...]) -> None:
        """Queue one Qwen Flash pass tagging the freshly stored dumped notes.

        Parameters: self - controller; note_ids - captured identities.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} note_ids=<private>")
        targets = native.review_module().prepare_dump(self, note_ids, BrainDumpProgress)
        if targets is None:
            print(None)
            return

        def work(progress=None) -> None:
            """Forward assignment progress and propagate panel job failures.

            Parameters: progress - panel callback or None for a standalone thread.
            Returns: None.
            """
            print("progress=<private>" if progress is not None else "progress=None")
            callback = self._queue_brain_dump_progress
            if progress is not None:
                callback = lambda stage: progress(stage.percent, stage.message)
            try:
                result = native.review_module().assign_dump(self, targets, callback)
            except Exception as error:
                self.logger.error("notes_mode.py:brain_dump_worker_failed", error=str(error))
                self._queue_brain_dump_progress(
                    BrainDumpProgress(100, "Brain dump tagging failed."),
                    result=BrainDumpResult("error", detail=str(error)),
                )
                if progress is not None:
                    raise
                print(None)
                return
            message = (
                "Brain dump tagged."
                if result.status == "ready"
                else "Brain dump tagging failed."
            )
            self._queue_brain_dump_progress(BrainDumpProgress(100, message), result=result)
            if progress is not None and result.status != "ready":
                raise RuntimeError(result.detail or message)
            print(None)

        self.log_entry(
            "notes_mode.py_start_brain_dump",
            notes=len(targets),
            via_coordinator=self.job_coordinator is not None,
        )
        if self.job_coordinator is not None:
            label = f"{len(targets)} note" + ("s" if len(targets) != 1 else "")
            self.job_coordinator.enqueue(kind=KIND_BRAIN_DUMP, label=label, work=work)
        else:
            self._brain_dump_thread_runner(work)
        print(None)

    def _queue_brain_dump_progress(
        self,
        progress: BrainDumpProgress,
        *,
        result: BrainDumpResult | None = None,
    ) -> None:
        """Queue a brain dump worker update and wake the interceptor loop.

        Parameters: self - controller; progress - progress update or panel callback; result - optional worker result.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} progress=<private> result=<private>")
        with self._brain_dump_lock:
            self._brain_dump_pending = (progress, result)
        if self._external_edit_wakeup is not None:
            self._external_edit_wakeup()
        print(None)

    def drain_brain_dump_progress(self) -> None:
        """Apply the latest brain dump worker update on the hotkey thread.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        with self._brain_dump_lock:
            pending = self._brain_dump_pending
            self._brain_dump_pending = None
        native.review_module().drain_dump(self, pending)
        print(None)
