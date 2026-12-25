"""Select a visible ACC session for a note without blocking input handling."""

from dataclasses import replace
import threading
import time

from evdev import ecodes

from ..json_document_cache import read_json_document
from ..agent_monitor.published_status import read_published_snapshot
from ..agent_monitor.tracker_state import default_state_dir, read_session_registry
from ..notes.acc_session_binding import parse_session_candidates, parse_taskbar_candidates
from . import notes_keymap
from .notes_keymap import ACC_COMPLETION_DISMISS_KEYCODE, ACC_SESSION_BIND_KEYCODE


def read_taskbar_payload():
    """Read the ACC taskbar's published session list on a worker.

    Parameters: none.
    Returns: the taskbar document, or None if unavailable or invalid.
    """
    print("parameters=none")
    try:
        payload = read_json_document(default_state_dir() / "model_status_bar.json")
    except (OSError, ValueError):
        print(None)
        return None
    result = payload if isinstance(payload, dict) and isinstance(payload.get("providers"), list) else None
    print(object.__repr__(result) if result is not None else None)
    return result


class NotesAccBindingMixin:
    """Add the ACC session picker to the notes controller.

    Key handlers deliberately avoid synchronous stdout I/O: a blocked input
    thread would stop every grabbed keyboard and pointer device.
    """

    def set_acc_completion_poller(self, poller):
        """Store the worker used to acknowledge completion alerts.

        Parameters: self - notes controller; poller - background completion poller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} poller={poller}")
        self._acc_completion_poller = poller
        print(None)

    def update_acc_completion_alerts(self, alerts):
        """Queue new completion alerts for the next notes overlay refresh.

        Parameters: self - notes controller; alerts - pending alerts keyed by note id.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} alerts={alerts}")
        changed = getattr(self, "_acc_completion_alerts", {}) != alerts
        if changed:
            self._acc_completion_alerts = dict(alerts)
            self._navigation_indices_cache = None
        if changed or (alerts and self.active and self.mode == "view" and self.list_kind == "active"):
            self._acc_completion_refresh_pending = True
            wakeup = self._external_edit_wakeup
            if wakeup is not None:
                wakeup()
        print(None)

    def handle(self, event, shift_down, ctrl_down=False, alt_down=False,
               meta_down=False, left_alt_down=None, left_ctrl_down=None,
               right_ctrl_down=False, caps_lock=False, forwarded_down=None,
               forward=None):
        """Route binding-picker keys and delegate all other events normally.

        Parameters: self - notes controller; event - evdev event; shift_down - held shifts; ctrl_down - Ctrl state; alt_down - Alt state; meta_down - Super state; left_alt_down - left Alt state; left_ctrl_down - left Ctrl state; right_ctrl_down - right Ctrl state; caps_lock - Caps Lock state; forwarded_down - forwarded keys; forward - forwarding callback.
        Returns: the input routing decision.
        """
        if self.active and event.type == ecodes.EV_KEY and event.value in (1, 2):
            if self.mode == "acc_session_binding" and event.code != notes_keymap.HELP_KEYCODE:
                result = self._handle_acc_binding_key(event)
                return result
            if (event.value == 1 and self.mode == "view" and self.list_kind == "active"
                    and event.code == ACC_COMPLETION_DISMISS_KEYCODE
                    and not shift_down and not ctrl_down and not alt_down and not meta_down
                    and self._chain_pick is None and self._date_editor_popup is None
                    and not self._external_edit_in_progress and not self._text_entry_active()
                    and self._pending_delete is None and self._pending_project_delete is None
                    and self._pending_project_merge is None and self._pending_paste is None):
                entry = self._entry_at_unified_index(self.cursor)
                poller = getattr(self, "_acc_completion_poller", None)
                if entry is not None and poller is not None and entry.id in getattr(self, "_acc_completion_alerts", {}):
                    note_id = entry.id
                    self._session_open_thread_runner(lambda: poller.acknowledge(note_id))
                    return False, None, None
            if (event.value == 1 and self.mode == "view" and self.list_kind == "active"
                    and event.code == ACC_SESSION_BIND_KEYCODE and ctrl_down and shift_down
                    and not alt_down and not meta_down
                    and self._chain_pick is None and self._date_editor_popup is None
                    and not self._external_edit_in_progress and not self._text_entry_active()
                    and self._pending_delete is None and self._pending_project_delete is None
                    and self._pending_project_merge is None and self._pending_paste is None):
                result = self._open_acc_binding_picker()
                return result
        result = super().handle(event, shift_down, ctrl_down=ctrl_down, alt_down=alt_down,
                                meta_down=meta_down, left_alt_down=left_alt_down,
                                left_ctrl_down=left_ctrl_down, right_ctrl_down=right_ctrl_down,
                                caps_lock=caps_lock, forwarded_down=forwarded_down, forward=forward)
        return result

    def drain_agent_monitor_refresh(self):
        """Apply completion-alert updates on the event loop before normal refreshes.

        Parameters: self - notes controller.
        Returns: None.
        """
        binding_refresh = getattr(self, "_acc_binding_refresh_pending", None)
        if binding_refresh is not None:
            self._acc_binding_refresh_pending = None
            note_id, chosen = binding_refresh
            for collection in (self.in_progress_entries, self.scheduled_entries, self.entries, self.blocked_entries):
                for position, item in enumerate(collection):
                    if item.id == note_id:
                        collection[position] = replace(item, watched_acc_session_id=chosen.session_id,
                                                       watched_acc_tmux_name=chosen.tmux_name,
                                                       watched_acc_session_name=chosen.name,
                                                       watched_acc_key=chosen.key)
            self._sync_combined_notes()
            if self.active and self.mode == "view" and self.list_kind == "active":
                self.overlay.update(self._render_view())
        pending = getattr(self, "_acc_completion_refresh_pending", False)
        if pending:
            self._acc_completion_refresh_pending = False
            if self.active and self.mode == "view" and self.list_kind == "active":
                self.overlay.update(self._render_view())
        super().drain_agent_monitor_refresh()

    def _render_note_row(self, index, *, is_history):
        """Show a bound session and highlight its confirmed completion.

        Parameters: self - notes controller; index - unified note index; is_history - whether a history list is shown.
        Returns: rendered note row with session label and binding or alert background.
        """
        row = super()._render_note_row(index, is_history=is_history)
        entry = self._entry_at_unified_index(index) if not is_history else None
        alert = getattr(self, "_acc_completion_alerts", {}).get(entry.id) if entry else None
        bound = entry and (entry.watched_acc_session_id or entry.watched_acc_tmux_name or entry.watched_acc_key)
        if alert or bound:
            from ..overlay.notes_display import DEADLINE_BG_ROW_MARKER
            name = (alert[1] if alert else "") or entry.watched_acc_session_name or entry.watched_acc_tmux_name or entry.watched_acc_key
            color = ("653316" if int(time.monotonic() * 2) % 2 == 0 else "38230f") if alert else "38465b"
            if row.startswith(DEADLINE_BG_ROW_MARKER):
                row = row[7:]
            row = DEADLINE_BG_ROW_MARKER + color + row + "\ue090" + ("! " if alert else "↗ ") + name + "\ue091"
        return row

    def _navigation_indices(self):
        """Order navigation to match promoted completion-alert rows.

        Parameters: self - notes controller.
        Returns: unified indices in their displayed navigation order.
        """
        indices = super()._navigation_indices()
        alerts = getattr(self, "_acc_completion_alerts", {})
        if not alerts:
            return indices
        cached = getattr(self, "_acc_completion_navigation", None)
        if cached is not None and cached[0] is indices and cached[1] is alerts:
            return cached[2]
        is_alert = lambda index: (entry := self._entry_at_unified_index(index)) is not None and entry.id in alerts
        result = [index for index in indices if is_alert(index)]
        result.extend(index for index in indices if not is_alert(index))
        self._acc_completion_navigation = (indices, alerts, result)
        return result

    def _render_active_view(self):
        """Place alerting notes above the active list while preserving their indices.

        Parameters: self - notes controller.
        Returns: rendered active view with pending alerts at its top.
        """
        body = super()._render_active_view()
        alerts = getattr(self, "_acc_completion_alerts", {})
        if not alerts:
            return body
        promoted = []
        for index in range(len(self.notes)):
            entry = self._entry_at_unified_index(index)
            if entry is not None and entry.id in alerts:
                promoted.append(self._chain_marked_row(index))
        if promoted:
            lines = body.split("\n")
            from ..overlay.notes_display import DEADLINE_BG_ROW_MARKER
            for row in promoted:
                identity = row[7:] if row.startswith(DEADLINE_BG_ROW_MARKER) else row
                for position, line in enumerate(lines):
                    candidate = line[7:] if line.startswith(DEADLINE_BG_ROW_MARKER) else line
                    if candidate == identity:
                        del lines[position]
                        break
            body = "\n".join(promoted + lines)
        return body

    def _render_text_for_mode(self, mode):
        """Restore the picker after closing the shared F1 help screen.

        Parameters: self - notes controller; mode - requested overlay mode.
        Returns: rendered overlay text.
        """
        if mode == "acc_session_binding":
            return self._render_acc_binding_picker()
        return super()._render_text_for_mode(mode)

    def _open_acc_binding_picker(self):
        """Open a picker and request the ACC session list on a worker.

        Parameters: self - notes controller.
        Returns: a swallowed input decision.
        """
        entry = self._entry_at_unified_index(self.cursor)
        if entry is None:
            result = (False, None, None)
            return result
        if not hasattr(self, "_acc_binding_save_lock"):
            self._acc_binding_save_lock = threading.Lock()
            self._acc_binding_save_generation = {}
        pending = {"note_id": entry.id, "store": self._active_store_for_cursor(),
                   "candidates": (), "cursor": 0, "loading": True,
                   "current": (entry.watched_acc_session_id, entry.watched_acc_tmux_name, entry.watched_acc_key)}
        self._acc_binding_picker = pending
        self.mode = "acc_session_binding"
        self.overlay.update(self._render_acc_binding_picker())
        self._session_open_thread_runner(lambda: self._load_acc_binding_candidates(pending))
        result = (False, None, None)
        return result

    def _load_acc_binding_candidates(self, pending):
        """Read ACC data on a worker and repaint the still-open picker.

        Parameters: self - notes controller; pending - identity of the open picker.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} pending={object.__repr__(pending)}")
        payload = read_taskbar_payload()
        candidates = (parse_taskbar_candidates(payload) if payload is not None else
                      parse_session_candidates(read_published_snapshot(), read_session_registry()))
        sources = {}
        for store in (self.store, self.in_progress_store, self.scheduled_store, self.blocked_store):
            if store is not None:
                sources.update((item.id, item) for item in store.read_entries_sorted())
        candidates = [replace(candidate,
            priority=(source.priority or ""), effort=(source.agent_effort or ""),
            model=(candidate.model or source.agent_model or ""),
            note_text=source.text.split("\n", 1)[0], harness=(source.agent_harness or ""))
            if (source := sources.get(candidate.note_id)) is not None else candidate
            for candidate in candidates]
        current = next((entry for entry in pending["store"].read_entries_sorted()
                        if entry.id == pending["note_id"]), None)
        if current is not None:
            pending["current"] = (current.watched_acc_session_id, current.watched_acc_tmux_name,
                                  current.watched_acc_key)
        if self.active and self._acc_binding_picker is pending:
            pending["candidates"] = tuple(candidates)
            pending["loading"] = False
            if self.mode == "acc_session_binding":
                self.overlay.update(self._render_acc_binding_picker())
        print(None)

    def _render_acc_binding_picker(self):
        """Render the selected note's ACC session picker.

        Parameters: self - notes controller.
        Returns: picker text with choices and controls.
        """
        pending = self._acc_binding_picker
        lines = ["Bind note to ACC session"]
        if pending["loading"]:
            lines.append("  Loading sessions…")
        elif not pending["candidates"]:
            lines.append("  No visible ACC sessions")
        for index, candidate in enumerate(pending["candidates"]):
            current_id, current_tmux, current_key = pending["current"]
            selected = ((current_id and current_id == candidate.session_id)
                        or (not current_id and current_tmux and current_tmux == candidate.tmux_name)
                        or (not current_id and not current_tmux and current_key and current_key == candidate.key))
            from ..overlay.notes_display import PRIORITY_ROW_MARKERS, build_agent_config_badge
            harness = candidate.harness or {"codex": "ca", "claude": "cca", "grok": "ga", "qwen": "qa"}.get(candidate.kind.lower(), candidate.kind)
            badge = build_agent_config_badge(harness, candidate.model or None, candidate.effort or None) if candidate.model or candidate.harness else ""
            details = " ".join(part for part in (
                f"[{candidate.priority.upper()}]" if candidate.priority else "",
                badge, f"[{candidate.phase}]" if candidate.phase else "",
            ) if part)
            context = " ".join(part for part in (
                f"· {candidate.project}" if candidate.project else "",
                f"· {candidate.note_text}" if candidate.note_text and candidate.note_text != candidate.name else "",
            ) if part)
            lines.append(PRIORITY_ROW_MARKERS.get(candidate.priority, "")
                         + ("▶ " if index == pending["cursor"] else "  ")
                         + (details + "  " if details else "")
                         + ("✓ " if selected else "") + candidate.name
                         + ("  " + context if context else "")
                         + "  [" + (candidate.tmux_name or candidate.key) + "]")
        lines.append("↑/↓ choose  Enter bind  Esc cancel")
        result = "\n".join(lines)
        return result

    def _handle_acc_binding_key(self, event):
        """Navigate, cancel, or asynchronously save the chosen session.

        Parameters: self - notes controller; event - pressed key event.
        Returns: a swallowed input decision.
        """
        pending = self._acc_binding_picker
        candidates = pending["candidates"]
        if event.code in (ecodes.KEY_UP, ecodes.KEY_DOWN) and candidates:
            delta = -1 if event.code == ecodes.KEY_UP else 1
            pending["cursor"] = (pending["cursor"] + delta) % len(candidates)
            self.overlay.update(self._render_acc_binding_picker())
        elif event.code in (ecodes.KEY_ESC, ecodes.KEY_LEFT, ecodes.KEY_BACKSPACE):
            self._acc_binding_picker = None
            self.mode = "view"
            self.overlay.update(self._render_view())
        elif event.value == 1 and event.code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER) and candidates:
            chosen = candidates[pending["cursor"]]
            self._acc_binding_picker = None
            self.mode = "view"
            self.overlay.update(self._render_view())
            generations = self._acc_binding_save_generation
            generation = generations.get(pending["note_id"], 0) + 1
            generations[pending["note_id"]] = generation
            self._session_open_thread_runner(lambda: self._save_acc_binding(pending, chosen, generation))
        result = (False, None, None)
        return result

    def _save_acc_binding(self, pending, chosen, generation):
        """Persist the chosen association off the grabbed input thread.

        Parameters: self - notes controller; pending - selected note and store; chosen - selected ACC session; generation - latest-selection sequence.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} pending={object.__repr__(pending)} chosen={chosen} generation={generation}")
        with self._acc_binding_save_lock:
            if self._acc_binding_save_generation.get(pending["note_id"]) == generation:
                saved = pending["store"].set_watched_acc_session_by_id(
                    pending["note_id"], chosen.session_id, chosen.tmux_name, chosen.name, chosen.key)
                if saved:
                    self._acc_binding_refresh_pending = (pending["note_id"], chosen)
                    wakeup = self._external_edit_wakeup
                    if wakeup is not None:
                        wakeup()
        print(None)
