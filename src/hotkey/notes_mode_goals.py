"""Goal refinement and brain-dump background subsystem for the notes overlay.

Both features share the same shape: the controller collects a target set,
enqueues a background job, receives progress callbacks from the worker thread,
and drains those callbacks on the hotkey thread so overlay updates stay
single-threaded. `NotesGoalsMixin` owns that whole flow.
"""

from __future__ import annotations

import re
import uuid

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
        self._backlog_review_entries = tuple(self.store.read_entries_sorted())
        self._backlog_review_ids = tuple(item.id for item in self._backlog_review_entries)
        self._backlog_review_index = 0
        self._backlog_review_active = True
        self._backlog_review_unavailable_ids.clear()
        self.mode = "backlog_review"
        self.overlay.set_color(GOAL_REFINEMENT_OVERLAY_COLOR)
        self.overlay.update(self._render_backlog_review())
        self.logger.info(
            "notes_mode.py:backlog_review_opened",
            count=len(self._backlog_review_ids),
        )
        print((False, None, None))
        return False, None, None

    def _backlog_review_target(self) -> NoteEntry | None:
        """Return the snapshot entry at the current review position.

        Parameters: self - controller.
        Returns: current review entry or None.
        """
        print(f"self={object.__repr__(self)}")
        if self._backlog_review_index >= len(self._backlog_review_entries):
            print(None)
            return None
        entry = self._backlog_review_entries[self._backlog_review_index]
        if entry.id in self._backlog_review_unavailable_ids:
            print(None)
            return None
        print("result=<private>")
        return entry

    def _return_from_backlog_action(self, *, applied: bool = False) -> None:
        """Resume review after an AI proposal is applied or cancelled.

        Parameters: self - controller; applied - advance after applying changes.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} applied={applied}")
        if self._backlog_review_active:
            if applied:
                index = self._backlog_review_index
                note_id = self._backlog_review_ids[index]
                current = next(
                    (
                        item
                        for item in self.store.read_entries_sorted()
                        if item.id == note_id
                    ),
                    None,
                )
                if current is None:
                    self._backlog_review_unavailable_ids.add(note_id)
                else:
                    entries = list(self._backlog_review_entries)
                    entries[index] = current
                    self._backlog_review_entries = tuple(entries)
                self._backlog_review_index += 1
            self.mode = "backlog_review"
            self.overlay.set_color(GOAL_REFINEMENT_OVERLAY_COLOR)
            self.overlay.update(self._render_backlog_review())
            print(None)
            return
        self.mode = "view"
        self.overlay.set_color(NOTES_OVERLAY_COLOR)
        self.overlay.update(self._render_view())
        print(None)

    def _start_task_split(self, target: NoteEntry | None = None) -> RouteDecision:
        """Start F12 model generation for one selected todo task off-thread.

        Parameters: self - controller; target - selected todo.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)} target=<private>")
        targets = (target,) if target is not None else self._goal_selected_targets()
        if len(targets) != 1:
            self.logger.info("notes_mode.py:task_split_requires_one_task")
            print((False, None, None))
            return False, None, None
        target = targets[0]
        source = (
            self.store
            if self._backlog_review_active
            else self._store_for_note_id(target.id)
        )
        if source is None or source.collection != "current_notes":
            self.logger.info("notes_mode.py:task_split_requires_todo", note_id=target.id)
            print((False, None, None))
            return False, None, None
        self._task_split_target = target
        self.mode = "task_split"
        self.overlay.set_color(GOAL_REFINEMENT_OVERLAY_COLOR)
        self._queue_task_split_generation(target)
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
        self._task_split_request_id += 1
        request_id = self._task_split_request_id
        use_project_context = self._backlog_review_active and bool(target.project)
        self._task_split_result = None
        self._task_split_running = True
        self._task_split_applying = False
        self.overlay.update(self._render_task_split())
        self.logger.info(
            "notes_mode.py:task_split_started",
            note_id=target.id,
            reprompt=bool(instructions.strip()),
        )

        def _run() -> None:
            """Generate a proposal and publish it if still current.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            try:
                if use_project_context:
                    project = next(
                        (
                            item
                            for item in self.store.read_projects()
                            if item.id == target.project
                        ),
                        None,
                    )
                    stores = {
                        "Todo": self.store,
                        "In progress": self.in_progress_store,
                        "Scheduled": self.scheduled_store,
                        "Blocked": self.blocked_store,
                        "Done": self.done_store,
                        "History": self.history_store,
                    }
                    result = self.task_split_service.generate(
                        target,
                        instructions=instructions.strip(),
                        project=project,
                        stores=stores,
                        project_prompt_service=self.project_prompt_service,
                    )
                elif instructions.strip():
                    result = self.task_split_service.generate(
                        target, instructions=instructions.strip()
                    )
                else:
                    result = self.task_split_service.generate(target)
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
        self._task_split_prompt_editor.reset("")
        self.mode = "task_split_prompt"
        body = self._render_task_split_prompt()
        if self.confirm_overlay is not None:
            self._show_confirmation_popup(body, color=GOAL_REFINEMENT_OVERLAY_COLOR)
        else:
            self.overlay.update(body)
        self.logger.info("notes_mode.py:task_split_reprompt_opened")
        print((False, None, None))
        return False, None, None

    def _refresh_task_split_prompt(self) -> None:
        """Repaint the active reprompt surface after one text edit.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        body = self._render_task_split_prompt()
        if self.confirm_overlay is not None:
            self.confirm_overlay.update(body)
        else:
            self.overlay.update(body)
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
        if pending is None or pending[0] != self._task_split_request_id:
            print(None)
            return
        self._task_split_result = pending[1]
        self._task_split_running = False
        self._task_split_applying = False
        self.logger.info(
            "notes_mode.py:task_split_complete",
            status=pending[1].status,
            count=len(pending[1].tasks),
        )
        if pending[1].status == "applied":
            self._clear_multi_select()
            self._reload_active_lists()
            self.cursor = min(self.cursor, max(len(self.notes) - 1, 0))
            self.revealed = max(
                self.revealed, min(len(self.notes), self.cursor + 1)
            )
            self._return_from_backlog_action(applied=True)
            print(None)
            return
        if self.active and self.mode == "task_split":
            self.overlay.update(self._render_task_split())
        print(None)

    def _queue_task_split_apply(self) -> None:
        """Back up and atomically replace the parent on the background worker.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        result = self._task_split_result
        target = self._task_split_target
        if result is None or result.status != "ready" or target is None:
            print(None)
            return
        request_id = self._task_split_request_id
        tasks = result.tasks
        self._task_split_running = True
        self._task_split_applying = True
        self.overlay.update(self._render_task_split())

        def _run() -> None:
            """Replace a parent and publish the worker result.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            try:
                children = self.store.replace_with_children_by_id(
                    target,
                    tasks,
                    backup=self._notes_backup,
                )
                if children is None:
                    applied = TaskSplitResult(
                        "apply_failed",
                        detail="The parent task changed while the model was working",
                    )
                else:
                    applied = TaskSplitResult(
                        "applied", tuple(child.text for child in children)
                    )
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
        decision = self.enter_compose(preserve=preserve)
        self._brain_dump = True
        self.overlay.set_color(BRAIN_DUMP_OVERLAY_COLOR)
        self.overlay.update(self._render_compose())
        self.log_entry("notes_mode.py_enter_brain_dump_compose", preserve=preserve)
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
        if self._marked_ids:
            print("result=<private>")
            return tuple(
                entry
                for index in self._marked_display_indices()
                if (entry := self._entry_at_unified_index(index)) is not None
            )
        if not self.notes:
            print(())
            return ()
        entry = self._entry_at_unified_index(min(self.cursor, len(self.notes) - 1))
        print("result=<private>")
        return (entry,) if entry is not None else ()

    def _start_goal_refinement(self, target: NoteEntry | None = None) -> RouteDecision:
        """Start F8 refinement for the current note selection off-thread.

        Parameters: self - controller; target - selected todo.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)} target=<private>")
        targets = (target,) if target is not None else self._goal_selected_targets()
        if not targets:
            print((False, None, None))
            return False, None, None
        self.mode = "goal_refinement"
        self.overlay.set_color(GOAL_REFINEMENT_OVERLAY_COLOR)
        if self._goal_refinement_running:
            self.overlay.update(self._render_goal_refinement())
            print((False, None, None))
            return False, None, None
        self._goal_refinement_targets = targets
        self._goal_refinement_stores = {
            target.id: source
            for target in targets
            if (
                source := (
                    self.store
                    if self._backlog_review_active
                    else self._store_for_note_id(target.id)
                )
            ) is not None
        }
        self._goal_questions = ()
        self._goal_answer_editor.reset("")
        self._queue_goal_generation()
        print((False, None, None))
        return False, None, None

    def _queue_goal_generation(self, answers: str = "") -> None:
        """Queue one Qwen clarification/final pass and render its progress.

        Parameters: self - controller; answers - clarification text.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} answers=<private>")
        self._goal_refinement_request_id += 1
        request_id = self._goal_refinement_request_id
        self._goal_refinement_running = True
        self._goal_refinement_applying = False
        self._goal_refinement_result = None
        self._goal_refinement_progress = GoalRefinementProgress(0, "Queued…")
        self.overlay.update(self._render_goal_refinement())
        targets = self._goal_refinement_targets
        questions = self._goal_questions
        stores = {
            "Todo": self.store,
            "In progress": self.in_progress_store,
            "Scheduled": self.scheduled_store,
            "Blocked": self.blocked_store,
            "Done": self.done_store,
            "History": self.history_store,
        }

        def _run() -> None:
            """Run refinement and queue progress for the active request.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            try:
                projects = {
                    project.id: project for project in self.store.read_projects()
                }
                self.logger.info(
                    "notes_mode.py:goal_refinement_start",
                    note_ids=[target.id for target in targets],
                    questions=len(questions),
                    answers=bool(answers.strip()),
                )
                result = self.goal_refinement_service.generate(
                    notes=targets,
                    projects=projects,
                    stores=stores,
                    clarification_questions=questions,
                    clarification_answers=answers,
                    progress_callback=lambda progress: self._queue_goal_refinement_progress(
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
        if pending is None:
            print(None)
            return
        progress, result = pending
        self._goal_refinement_progress = progress
        if result is not None:
            self._goal_refinement_result = result
            self._goal_refinement_running = False
            self._goal_refinement_applying = False
            if result.status == "questions":
                self._goal_questions = result.questions
                self._goal_answer_editor.reset("")
            elif result.status == "ready":
                self.logger.info(
                    "notes_mode.py:goal_refinement_text_ready",
                    note_ids=[item.note_id for item in result.refined_notes],
                )
            elif result.status == "applied":
                self.logger.info(
                    "notes_mode.py:goal_refinement_applied",
                    note_ids=[target.id for target in self._goal_refinement_targets],
                )
                self._clear_multi_select()
                self._reload_active_lists()
                self.cursor = min(self.cursor, max(len(self.notes) - 1, 0))
                self.revealed = max(self.revealed, min(len(self.notes), self.cursor + 1))
                self._return_from_backlog_action(applied=True)
                print(None)
                return
            self.logger.info(
                "notes_mode.py:goal_refinement_complete",
                status=result.status,
                questions=len(result.questions),
                notes=len(result.refined_notes),
            )
        if self.active and self.mode == "goal_refinement":
            self.overlay.update(self._render_goal_refinement())
        print(None)

    def _queue_goal_apply(self) -> None:
        """Backup and apply accepted refinements on the worker thread.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        result = self._goal_refinement_result
        if result is None or result.status != "ready":
            print(None)
            return
        self._goal_refinement_running = True
        self._goal_refinement_applying = True
        request_id = self._goal_refinement_request_id
        self._goal_refinement_progress = GoalRefinementProgress(0, "Backing up notes…")
        self.overlay.update(self._render_goal_refinement())
        original_by_id = {target.id: target.text for target in self._goal_refinement_targets}
        refined_by_id = {item.note_id: item.text for item in result.refined_notes}

        def _run() -> None:
            """Validate, back up and apply refinements.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            try:
                if set(self._goal_refinement_stores) != set(original_by_id):
                    raise RuntimeError(
                        "A selected note could not be resolved; nothing was applied"
                    )
                for note_id, source in self._goal_refinement_stores.items():
                    current = next(
                        (entry for entry in source.read_entries_sorted() if entry.id == note_id),
                        None,
                    )
                    if current is None or current.text != original_by_id[note_id]:
                        raise RuntimeError(
                            "A selected note changed while Qwen was working; nothing was applied"
                        )
                self._queue_goal_refinement_progress(
                    GoalRefinementProgress(25, "Creating timestamped backup…"),
                    request_id=request_id,
                )
                backup_path = self._notes_backup(self.store.path)
                self.logger.info(
                    "notes_mode.py:goal_refinement_backup_created",
                    path=str(backup_path),
                    notes=len(refined_by_id),
                )
                self.store.begin_sync_batch()
                try:
                    for note_id, source in self._goal_refinement_stores.items():
                        updated = source.update_text_by_id(
                            note_id,
                            refined_by_id[note_id],
                            # Keep the human-written wording so F9 can show and
                            # restore it after this automated rewrite.
                            record_original=True,
                        )
                        if updated is None:
                            raise RuntimeError(f"Could not update selected note {note_id}")
                finally:
                    self.store.end_sync_batch()
                applied = GoalRefinementResult(
                    "applied", detail=f"Improved {len(refined_by_id)} note(s)"
                )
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
        lines = [line.strip() for line in note.splitlines()]
        lines = [line for line in lines if line]
        if not lines:
            print(None)
            return
        # Insert bottom-up. ``read_entries_sorted`` returns unpinned,
        # unprioritized notes newest-first, so adding the last typed line first
        # makes the dump read top-to-bottom in the order the user typed it
        # instead of arriving upside down.
        stored_ids: list[str] = []
        for line in reversed(lines):
            note_id = str(uuid.uuid4())
            stored = self.store.add(
                line,
                note_id=note_id,
                deadline=self._deadline_value,
                event_date=self._event_value,
                notify_before=self._notify_before_value,
                notify=self._compose_notify,
                priority=self._compose_priority,
                project=self._compose_project,
                daily=self._compose_daily,
                tags=self._compose_tags,
                agent_harness=self._compose_agent_harness,
                agent_model=self._compose_agent_model,
                agent_effort=self._compose_agent_effort,
                night_mode=self._compose_night_mode,
                cannot_one_agent=self._compose_cannot_one_agent,
                schedule_duration=self._schedule_value,
            )
            if stored:
                stored_ids.append(note_id)
        # Back to capture order so the Qwen Flash prompt sees the lines in the
        # order the user wrote them, which is what its "input order" rule means.
        note_ids = list(reversed(stored_ids))
        self.log_entry(
            "notes_mode.py__save_brain_dump",
            lines=len(lines),
            stored=len(note_ids),
        )
        if not note_ids:
            print(None)
            return
        self._start_brain_dump(tuple(note_ids))
        print(None)

    def _start_brain_dump(self, note_ids: tuple[str, ...]) -> None:
        """Queue one Qwen Flash pass tagging the freshly stored dumped notes.

        Parameters: self - controller; note_ids - captured identities.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} note_ids=<private>")
        if self._brain_dump_running:
            self.logger.warn(
                "notes_mode.py:brain_dump_already_running",
                note_ids=len(note_ids),
            )
            print(None)
            return
        by_id = {entry.id: entry for entry in self.store.read_entries_sorted()}
        targets = tuple(
            entry for note_id in note_ids if (entry := by_id.get(note_id)) is not None
        )
        if not targets:
            print(None)
            return
        self._brain_dump_running = True
        self._brain_dump_result = None
        self._brain_dump_note_ids = note_ids
        self._brain_dump_progress = BrainDumpProgress(0, "Queued…")

        def _run() -> None:
            """Tag captured notes in a worker.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            try:
                projects = {
                    project.id: project for project in self.store.read_projects()
                }
                result = self.brain_dump_service.assign(
                    notes=targets,
                    projects=projects,
                    progress_callback=self._queue_brain_dump_progress,
                )
            except Exception as error:  # defensive worker boundary
                self.logger.error(
                    "notes_mode.py:brain_dump_worker_failed",
                    error=str(error),
                )
                result = BrainDumpResult("error", detail=str(error))
            message = (
                "Brain dump tagged."
                if result.status == "ready"
                else "Brain dump tagging failed."
            )
            self._queue_brain_dump_progress(
                BrainDumpProgress(100, message), result=result
            )
            print(None)

        self.log_entry(
            "notes_mode.py_start_brain_dump",
            notes=len(targets),
            via_coordinator=self.job_coordinator is not None,
        )
        if self.job_coordinator is not None:
            def work(progress) -> None:
                """Run the tagging pass as one panel job reporting live percent.

                Parameters: progress - progress update or panel callback.
                Returns: None.
                """
                print(f"progress=<private>")
                def on_stage(stage: BrainDumpProgress) -> None:
                    """Forward stage progress to the panel.

                    Parameters: stage - worker status.
                    Returns: None.
                    """
                    print(f"stage=<private>")
                    progress(stage.percent, stage.message)
                    print(None)

                try:
                    projects = {
                        project.id: project for project in self.store.read_projects()
                    }
                    result = self.brain_dump_service.assign(
                        notes=targets,
                        projects=projects,
                        progress_callback=on_stage,
                    )
                except Exception as error:  # worker boundary: mark the job failed
                    self.logger.error(
                        "notes_mode.py:brain_dump_worker_failed",
                        error=str(error),
                    )
                    self._queue_brain_dump_progress(
                        BrainDumpProgress(100, "Brain dump tagging failed."),
                        result=BrainDumpResult("error", detail=str(error)),
                    )
                    raise
                message = (
                    "Brain dump tagged."
                    if result.status == "ready"
                    else "Brain dump tagging failed."
                )
                self._queue_brain_dump_progress(
                    BrainDumpProgress(100, message), result=result
                )
                if result.status != "ready":
                    raise RuntimeError(result.detail or "Brain dump tagging failed.")
                print(None)

            label = f"{len(targets)} note" + ("s" if len(targets) != 1 else "")
            self.job_coordinator.enqueue(
                kind=KIND_BRAIN_DUMP,
                label=label,
                work=work,
            )
            print(None)
            return

        self._brain_dump_thread_runner(_run)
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
        if pending is None:
            print(None)
            return
        progress, result = pending
        self._brain_dump_progress = progress
        if result is None:
            print(None)
            return
        self._brain_dump_result = result
        self._brain_dump_running = False
        if result.status != "ready":
            self.logger.warn(
                "notes_mode.py:brain_dump_failed",
                status=result.status,
                detail=result.detail[:300],
            )
            print(None)
            return
        tagged = 0
        for assignment in result.assignments:
            if assignment.project_id is None:
                continue
            if self.store.set_project_by_id(
                assignment.note_id, assignment.project_id
            ):
                tagged += 1
        self.logger.info(
            "notes_mode.py:brain_dump_applied",
            notes=len(self._brain_dump_note_ids),
            tagged=tagged,
        )
        self._brain_dump_note_ids = ()
        if self.mode == "view":
            self._reload_active_lists()
            self.overlay.update(self._render_view())
        print(None)
