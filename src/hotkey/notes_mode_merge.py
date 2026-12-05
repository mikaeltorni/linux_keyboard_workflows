"""Merge the primary branch into in-progress worktrees from the notes overlay.

Unmodified O merges the repository's primary branch into the highlighted
in-progress note's checkout. Shift+O does the same for every in-progress note
that owns a worktree. Git never runs on the grabbed hotkey/evdev thread: the
handler only collects already-loaded checkout paths, arms a worker, and
returns. A clean merge skips the LLM picker; a conflicted merge asks which
live instance should receive the shipped conflict-fix prompt.

Methods live on :class:`NotesMergeMixin`, mixed into
:class:`~src.hotkey.notes_mode.NotesModeController`.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from evdev import InputEvent, ecodes

from ..notes.agent_continue import send_continue_to_session
from ..notes.job_queue import KIND_WORKTREE_MERGE
from ..notes.worktree_merge import (
    WorktreeMergeResult,
    conflict_fix_prompt,
    merge_primary_into_worktree,
)
from .notes_mode_constants import RouteDecision


@dataclass(frozen=True)
class MergeFixInstance:
    """One live LLM instance the conflict-fix prompt can be typed into.

    Attributes:
        label: Overlay row text (kind, instance number, project).
        tmux_name: Live ``acc-*`` session the prompt is sent to.
        harness: Agent kind used to pick the tmux Enter settle delay.
        note_id: Linked notes id, or empty when the session has none.
    """

    label: str
    tmux_name: str
    harness: str | None
    note_id: str


class NotesMergeMixin:
    """Primary-into-worktree merge flow mixed into the notes controller."""

    def _start_worktree_master_merge(
        self, *, all_in_progress: bool = False
    ) -> RouteDecision:
        """Arm an off-thread merge of primary into in-progress worktree(s).

        Collects checkout paths from already-loaded note and monitor data so
        the grabbed hotkey thread never runs Git. Notes that are not in
        progress, or have no resolvable worktree, are skipped.

        Args:
            all_in_progress: When ``True`` (Shift+O) merge every in-progress
                checkout; otherwise only the highlighted in-progress row.

        Returns:
            A swallow decision; the worker may toast or open the instance
            picker after Git finishes.
        """
        targets = self._worktree_merge_targets(all_in_progress=all_in_progress)
        self.log_entry(
            "notes_mode.py:_start_worktree_master_merge",
            all_in_progress=all_in_progress,
            targets=len(targets),
            via_coordinator=self.job_coordinator is not None,
        )
        if not targets:
            return False, None, None
        paths = tuple(path for _note_id, path in targets)
        label = (
            f"Merge primary ({len(paths)})"
            if all_in_progress
            else "Merge primary"
        )
        if self.job_coordinator is not None:

            def work(progress) -> None:
                """Run the merge batch on the job-queue worker.

                Args:
                    progress: ``(percent, message)`` sink from the job queue.
                """
                self._worktree_merge_worker(paths, progress=progress)

            self.job_coordinator.enqueue(
                kind=KIND_WORKTREE_MERGE,
                label=label,
                work=work,
            )
            return False, None, None
        captured = paths
        self._worktree_merge_thread_runner(
            lambda: self._worktree_merge_worker(captured)
        )
        return False, None, None

    def _worktree_merge_targets(
        self, *, all_in_progress: bool
    ) -> list[tuple[str, str]]:
        """Return ``(note_id, checkout)`` rows this hotkey should merge.

        Uses the same checkout resolution as the In Progress behind-badge
        (pinned ``agent_worktree``, then the live session, then the published
        title, then the tagged project). No Git runs here.

        Args:
            all_in_progress: Collect every in-progress row with a checkout
                when ``True``; otherwise only the highlighted in-progress row.

        Returns:
            Unique checkout paths paired with the note that owns them.
        """
        project_paths = {
            project.id: (project.path or "").strip()
            for project in self.store.read_projects()
        }
        if all_in_progress:
            entries = list(getattr(self, "in_progress_entries", []) or [])
        else:
            if getattr(self, "list_kind", "active") != "active":
                return []
            if self._cursor_section() != "in_progress":
                return []
            entry = self._entry_at_unified_index(self.cursor)
            entries = [entry] if entry is not None else []
        seen: set[str] = set()
        targets: list[tuple[str, str]] = []
        for entry in entries:
            if entry is None:
                continue
            path = self._behind_checkout_for_entry(entry, project_paths)
            if not path or path in seen:
                continue
            seen.add(path)
            targets.append((entry.id, path))
        return targets

    def _worktree_merge_worker(
        self,
        paths: Sequence[str],
        progress: Callable[[int, str], None] | None = None,
    ) -> None:
        """Merge primary into each checkout and report or open the picker.

        Args:
            paths: Checkout directories to merge into, in overlay order.
            progress: Optional job-queue progress sink.
        """
        ordered = tuple(path for path in paths if str(path).strip())
        if not ordered:
            return
        results: list[WorktreeMergeResult] = []
        total = len(ordered)
        for index, path in enumerate(ordered, start=1):
            if progress is not None:
                progress(
                    int(10 + (80 * (index - 1) / total)),
                    f"Merging {index}/{total}…",
                )
            result = merge_primary_into_worktree(
                path,
                runner=self._worktree_merge_runner,
                logger=self.logger,
            )
            results.append(result)
            if result.ok:
                self._worktree_behind_cache.put(result.worktree_path, 0)
        if progress is not None:
            progress(100, self._worktree_merge_progress_message(results))
        self._finish_worktree_merges(results)

    def _worktree_merge_progress_message(
        self, results: Sequence[WorktreeMergeResult]
    ) -> str:
        """Return a short job-panel line for a finished merge batch.

        Args:
            results: Per-checkout outcomes.

        Returns:
            One-line status for the corner job panel.
        """
        conflicts = sum(1 for item in results if item.conflicted)
        failed = sum(1 for item in results if item.status == "failed")
        merged = sum(1 for item in results if item.ok)
        if conflicts:
            return f"{conflicts} conflict(s)"
        if failed and not merged:
            return "Merge failed"
        if failed:
            return f"{merged} merged, {failed} failed"
        return f"Merged {merged}"

    def _finish_worktree_merges(
        self, results: Sequence[WorktreeMergeResult]
    ) -> None:
        """Toast successes/failures and open the instance picker on conflict.

        A clean merge never opens the picker. Conflicts leave the worktree in
        Git's conflicted merge state and ask which live LLM instance should
        receive the shipped conflict-fix prompt.

        Args:
            results: Per-checkout outcomes from :func:`merge_primary_into_worktree`.
        """
        merged = [item for item in results if item.ok]
        failed = [item for item in results if item.status == "failed"]
        conflicts = [item for item in results if item.conflicted]
        self.log_entry(
            "notes_mode.py:_finish_worktree_merges",
            merged=len(merged),
            failed=len(failed),
            conflicts=len(conflicts),
        )
        if conflicts:
            instances = self._live_merge_fix_instances()
            if not instances:
                self._notify_worktree_merge(
                    "Merge conflicted; no live LLM instance to fix it."
                )
                self._redraw_worktree_merge_view()
                return
            self._open_merge_instance_picker(conflicts, instances)
            return
        if failed and not merged:
            first = failed[0]
            self._notify_worktree_merge(first.message or "Merge failed.")
        elif failed:
            self._notify_worktree_merge(
                f"Merged {len(merged)}; {len(failed)} failed."
            )
        elif merged:
            if len(merged) == 1 and merged[0].status == "already_up_to_date":
                self._notify_worktree_merge(merged[0].message)
            else:
                self._notify_worktree_merge(
                    f"Merged primary into {len(merged)} worktree(s)."
                )
        self._redraw_worktree_merge_view()

    def _redraw_worktree_merge_view(self) -> None:
        """Repaint the browse list after a merge worker finishes."""
        if not self.active or self.mode != "view":
            return
        try:
            self.overlay.update(self._render_view())
        except Exception as error:  # pragma: no cover - defensive UI boundary
            self.logger.warn(
                "notes_mode.py:worktree_merge_redraw", error=str(error)
            )

    def _live_merge_fix_instances(self) -> tuple[MergeFixInstance, ...]:
        """Return live LLM instances the conflict-fix prompt can target.

        Reads the monitor's cached review-session list and live tmux map —
        both are snapshot reads, safe on any thread, including the hotkey
        loop. Sessions without a live tmux name cannot receive keystrokes
        and are omitted.

        Returns:
            Picker rows in the monitor's display order.
        """
        provider = getattr(self, "_review_session_provider", None)
        if provider is None:
            return ()
        try:
            sessions = provider() or ()
        except Exception as error:  # pragma: no cover - defensive provider boundary
            self.logger.warn(
                "notes_mode.py:merge_instance_list_failed", error=str(error)
            )
            return ()
        tmux_lookup = getattr(self, "_live_tmux_provider", None)
        rows: list[MergeFixInstance] = []
        seen: set[str] = set()
        for session in sessions:
            note_id = str(getattr(session, "note_id", "") or "").strip()
            tmux_name = ""
            if tmux_lookup is not None and note_id:
                try:
                    tmux_name = str(tmux_lookup(note_id) or "").strip()
                except Exception as error:  # pragma: no cover - defensive
                    self.logger.warn(
                        "notes_mode.py:merge_instance_tmux_failed",
                        note_id=note_id,
                        error=str(error),
                    )
                    tmux_name = ""
            if not tmux_name:
                continue
            if tmux_name in seen:
                continue
            seen.add(tmux_name)
            kind = str(getattr(session, "kind", "") or "").strip() or "agent"
            try:
                instance = int(getattr(session, "instance_number", 1) or 1)
            except (TypeError, ValueError):
                instance = 1
            project = str(getattr(session, "project_name", "") or "").strip()
            task = str(getattr(session, "task_description", "") or "").strip()
            label = f"{kind} #{instance}"
            if project:
                label = f"{label} — {project}"
            if task:
                label = f"{label} — {task}"
            rows.append(
                MergeFixInstance(
                    label=label,
                    tmux_name=tmux_name,
                    harness=kind,
                    note_id=note_id,
                )
            )
        return tuple(rows)

    def _open_merge_instance_picker(
        self,
        conflicts: Sequence[WorktreeMergeResult],
        instances: Sequence[MergeFixInstance],
    ) -> None:
        """Show the live-instance picker for conflicted merge(s).

        Args:
            conflicts: Conflicted :class:`WorktreeMergeResult` rows to fix.
            instances: Live instances the user may pick.
        """
        if not self.active:
            return
        self._merge_conflict_results = list(conflicts)
        self._merge_instance_picker = {
            "instances": tuple(instances),
            "cursor": 0,
        }
        self.mode = "merge_instance"
        self.log_entry(
            "notes_mode.py:merge_instance_picker_opened",
            conflicts=len(conflicts),
            instances=len(instances),
        )
        try:
            self.overlay.update(self._render_merge_instance_picker())
        except Exception as error:  # pragma: no cover - defensive UI boundary
            self.logger.warn(
                "notes_mode.py:merge_instance_picker_draw", error=str(error)
            )

    def _handle_merge_instance(self, event: InputEvent) -> RouteDecision:
        """Route keys inside the conflict-fix LLM instance picker.

        ↑/↓ move, Enter sends the shipped conflict-fix prompt to the
        highlighted instance (off the evdev thread), Esc/← cancels and
        leaves the conflicted merge in place.

        Args:
            event: Key-down event to route.

        Returns:
            A swallow decision.
        """
        pending = self._merge_instance_picker or {}
        instances: tuple[MergeFixInstance, ...] = tuple(
            pending.get("instances") or ()
        )
        cursor = int(pending.get("cursor") or 0)
        code = event.code
        if code == ecodes.KEY_UP and instances:
            cursor = len(instances) - 1 if cursor <= 0 else cursor - 1
            pending = {**pending, "cursor": cursor}
            self._merge_instance_picker = pending
            self.overlay.update(self._render_merge_instance_picker())
            return False, None, None
        if code == ecodes.KEY_DOWN and instances:
            last = len(instances) - 1
            cursor = 0 if cursor >= last else cursor + 1
            pending = {**pending, "cursor": cursor}
            self._merge_instance_picker = pending
            self.overlay.update(self._render_merge_instance_picker())
            return False, None, None
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER) and instances:
            chosen = instances[min(cursor, len(instances) - 1)]
            conflicts = list(self._merge_conflict_results)
            self._close_merge_instance_picker()
            self.log_entry(
                "notes_mode.py:merge_instance_chosen",
                tmux_name=chosen.tmux_name,
                harness=chosen.harness,
                conflicts=len(conflicts),
            )
            captured_chosen = chosen
            captured_conflicts = tuple(conflicts)
            self._worktree_merge_thread_runner(
                lambda: self._send_merge_conflict_prompts(
                    captured_chosen, captured_conflicts
                )
            )
            return False, None, None
        if code in (ecodes.KEY_ESC, ecodes.KEY_LEFT, ecodes.KEY_BACKSPACE):
            self.log_entry("notes_mode.py:merge_instance_picker_cancelled")
            self._close_merge_instance_picker()
            return False, None, None
        return False, None, None

    def _close_merge_instance_picker(self) -> None:
        """Leave the instance picker and restore the browse list."""
        self._merge_conflict_results = []
        self._merge_instance_picker = None
        self.mode = "view"
        if self.active:
            self.overlay.update(self._render_view())

    def _send_merge_conflict_prompts(
        self,
        instance: MergeFixInstance,
        conflicts: Sequence[WorktreeMergeResult],
    ) -> None:
        """Type the shipped conflict-fix prompt into the chosen instance.

        Uses :func:`send_continue_to_session` so harness settle delays and
        tmux ``send-keys -l`` quoting stay on the shared prompt path. One
        prompt is issued per conflicted worktree.

        Args:
            instance: Live tmux session chosen in the picker.
            conflicts: Conflicted merge results to describe in the prompt.
        """
        sent = 0
        for result in conflicts:
            prompt = conflict_fix_prompt(result)
            ok = send_continue_to_session(
                instance.tmux_name,
                harness=instance.harness,
                text=prompt,
                run=self._merge_prompt_run,
                sleep=self._merge_prompt_sleep,
                which=self._merge_prompt_which,
                logger=self.logger,
            )
            self.log_entry(
                "notes_mode.py:merge_conflict_prompt_sent",
                tmux_name=instance.tmux_name,
                worktree=result.worktree_path,
                ok=ok,
            )
            if ok:
                sent += 1
        if sent:
            self._notify_worktree_merge(
                f"Asked {instance.label} to fix {sent} merge conflict(s)."
            )
        else:
            self._notify_worktree_merge(
                "Could not send the conflict-fix prompt to that instance."
            )

    def _notify_worktree_merge(self, message: str) -> None:
        """Best-effort corner toast for merge outcomes.

        Args:
            message: Short status line (no secrets).
        """
        self.log_entry("notes_mode.py:worktree_merge_notify", message=message)
        notifier = self.workflow_notifier
        if notifier is None or not hasattr(notifier, "present_corner_toast"):
            return
        try:
            notifier.present_corner_toast(
                f"⎇ {message}", corner="top-center"
            )
        except Exception as error:  # pragma: no cover - defensive UI boundary
            self.logger.warn(
                "notes_mode.py:worktree_merge_notify", error=str(error)
            )
