"""Tag subsystem: tag markers, slot assignment, sweeps, and the tag config menu."""

from __future__ import annotations

from ..overlay.notes_display import (
    TAG_NAME_TERMINATOR,
    TAG_ROW_MARKER,
)
from ..notes.notes_store import TRANSFER_NOTE_SYSTEM_TAG
from .notes_mode_constants import (
    RouteDecision,
    _color_hex,
)


class NotesTagsMixin:
    """Tagging: markers, per-slot assignment, sweeps, toggles, and tag menus."""

    def _tag_marker_for_id(self, tag_id: str | None) -> str:
        """Return the colored ``[name]`` token prefix for a tagged note row.

        Args:
            tag_id: Stable tag id from the note, or ``None``.

        Returns:
            A run of ``TAG_ROW_MARKER`` + hex + name segments for the note's
            tags (in assignment order), or ``""`` when untagged. The display
            layer turns each segment into a colored ``[name]`` token, so tags
            show as short, colored, user-named labels rather than a square.
        """
        if not tag_id:
            return ""
        entry = next((t for t in self._tags if t.id == tag_id), None)
        if entry is None:
            self._tags = self.store.read_tags()
            entry = next((t for t in self._tags if t.id == tag_id), None)
        if entry is None:
            return ""
        # Append the terminator so the markup parser can locate the end of
        # the name even when the tag sits inline (between the project square
        # and the note body); without it the parser would scan to EOL.
        return (
            f"{TAG_ROW_MARKER}{_color_hex(entry.color)}{entry.name}"
            f"{TAG_NAME_TERMINATOR}"
        )

    @staticmethod
    def _system_tag_marker(tag: str) -> str:
        """Render a recognized internal tag without consulting user tags."""
        if tag != TRANSFER_NOTE_SYSTEM_TAG:
            return ""
        return (
            f"{TAG_ROW_MARKER}c45c5c{TRANSFER_NOTE_SYSTEM_TAG}"
            f"{TAG_NAME_TERMINATOR}"
        )

    def _assign_tag_by_slot(self, slot: int, sweep_code: int) -> RouteDecision:
        """Toggle the selected note's tag in a quick-assign slot (Alt+1-9/0).

        Mirrors :meth:`_assign_project_by_slot` but for the tag list. Pressing
        the slot's number with Alt directly toggles that tag on the selected
        note without opening the submenu. A held Alt arms a hold-to-sweep so
        ↑/↓ replicate the resulting tag set onto neighbouring notes.

        Args:
            slot: Zero-based tag slot (number-row 1-9 then 0).
            sweep_code: The keycode to register for hold-to-sweep continuation.

        Returns:
            A route decision swallowing the key.
        """
        if not self.notes:
            return False, None, None
        index = min(self.cursor, len(self.notes) - 1)
        target = self._entry_at_unified_index(index)
        if target is None:
            return False, None, None
        tags = self.store.read_tags()
        if slot >= len(tags):
            return False, None, None
        tag_id = tags[slot].id
        new_tags = (
            [t for t in target.tags if t != tag_id]
            if tag_id in target.tags
            else [*target.tags, tag_id]
        )
        self.log_entry(
            "notes_mode.py__assign_tag_by_slot", note_id=target.id, tag_id=tag_id,
            tags=new_tags,
        )
        # Open a sync batch before the first mutation so the whole keypress
        # (press plus any hold-to-sweep run) lands in one git commit on release
        # instead of one blocking commit+push per swept note.
        source = self._active_store_for_cursor()
        source.begin_sync_batch()
        self._sweep_batch_open = True
        source.set_tags_at(self._store_index(index), new_tags)
        # A multi-selection converges on the cursor note's toggle direction:
        # the tag is added to (or removed from) every marked note, leaving each
        # note's other tags untouched, matching the tag submenu's behaviour.
        self._apply_to_marked(
            "tag_toggle",
            (tag_id, tag_id not in new_tags),
            skip_id=target.id,
        )
        self._reload_preserving_selection()
        self._sweep_action = ("tags", new_tags)
        self._sweep_code = sweep_code
        self.overlay.update(self._render_view())
        return False, None, None

    def _apply_tag_sweep(self, is_history: bool) -> None:
        """Replicate the armed tag hold-to-sweep onto the selected note."""
        if self._sweep_action is None:
            return
        kind, value = self._sweep_action
        if kind != "tags":
            return
        if not self.notes:
            return
        index = min(self.cursor, len(self.notes) - 1)
        target = self._entry_at_unified_index(index)
        if target is None or set(target.tags) == set(value):
            return
        self._active_store_for_cursor().set_tags_at(self._store_index(index), value)
        self.log_entry(
            "notes_mode.py__apply_tag_sweep", note_id=target.id, tags=value
        )

    def _selected_entry_tags(self) -> list[str]:
        """Return the tag ids of the currently selected list note, if any."""
        entry = self._entry_at_unified_index(min(self.cursor, max(len(self.notes) - 1, 0)))
        if entry is None:
            return []
        return list(entry.tags)

    def _delete_selected_tag(self) -> RouteDecision:
        """Remove the highlighted tag definition and refresh the submenu."""
        if not self._tags:
            return self._leave_tag_menu()
        tag = self._tags[self._tag_cursor]
        self.log_entry("notes_mode.py__delete_selected_tag", tag_id=tag.id)
        if not self.store.remove_tag(tag.id):
            return self._leave_tag_menu()
        if self._tag_return == "compose":
            self._compose_tags = [tag_id for tag_id in self._compose_tags if tag_id != tag.id]
        else:
            self._tag_filter.discard(tag.id)
            self._persist_applied_filters()
            self._reload_preserving_selection()
        self._tags = self.store.read_tags()
        self._tag_cursor = min(self._tag_cursor, max(len(self._tags) - 1, 0))
        self.mode = "tag"
        self.overlay.update(self._render_tag_menu())
        return False, None, None

    def _toggle_tag(self, tag_id: str | None) -> RouteDecision:
        """Tag the target note (or compose draft) and leave the submenu.

        Args:
            tag_id: The chosen tag id, or ``None`` to clear every tag.

        Returns:
            A route decision swallowing the key.
        """
        self.log_entry(
            "notes_mode.py__toggle_tag",
            tag_id=tag_id,
            target_note_id=self._tag_target_note_id,
        )
        if self._tag_return == "compose":
            if tag_id is None:
                self._compose_tags = []
            elif tag_id in self._compose_tags:
                self._compose_tags = [t for t in self._compose_tags if t != tag_id]
            else:
                self._compose_tags = [*self._compose_tags, tag_id]
            return self._leave_tag_menu()
        marked_ids = self._marked_note_ids()
        if marked_ids:
            cursor_entry = self._entry_at_unified_index(
                min(self.cursor, len(self.notes) - 1)
            )
            remove_tag = (
                tag_id is not None
                and cursor_entry is not None
                and tag_id in cursor_entry.tags
            )
            changed = 0
            for note_id in marked_ids:
                source = self._store_for_note_id(note_id)
                if source is None:
                    continue
                store_index = next(
                    (
                        index
                        for index, entry in enumerate(source.read_entries_sorted())
                        if entry.id == note_id
                    ),
                    None,
                )
                if store_index is None:
                    continue
                entry = source.read_entries_sorted()[store_index]
                if tag_id is None:
                    new_tags: list[str] = []
                elif remove_tag:
                    new_tags = [value for value in entry.tags if value != tag_id]
                elif tag_id in entry.tags:
                    new_tags = list(entry.tags)
                else:
                    new_tags = [*entry.tags, tag_id]
                if new_tags != list(entry.tags):
                    source.set_tags_at(store_index, new_tags)
                    changed += 1
            self.log_entry(
                "notes_mode.py__toggle_tag_multi",
                count=len(marked_ids),
                changed=changed,
                tag_id=tag_id,
            )
            self._reload_preserving_selection()
            return self._leave_tag_menu()
        if self._tag_target_note_id is not None:
            source = self._store_for_note_id(self._tag_target_note_id)
            if source is None:
                return self._leave_tag_menu()
            store_index = next(
                (
                    index
                    for index, entry in enumerate(source.read_entries_sorted())
                    if entry.id == self._tag_target_note_id
                ),
                None,
            )
        elif self.notes:
            source = self._active_store_for_cursor()
            store_index = self._store_index(min(self.cursor, len(self.notes) - 1))
        else:
            return self._leave_tag_menu()
        if store_index is not None:
            target = source.read_entries_sorted()[store_index]
            if tag_id is None:
                new_tags: list[str] = []
            elif tag_id in target.tags:
                new_tags = [t for t in target.tags if t != tag_id]
            else:
                new_tags = [*target.tags, tag_id]
            source.set_tags_at(store_index, new_tags)
            self._reload_preserving_selection()
        return self._leave_tag_menu()

    def _leave_tag_menu(self) -> RouteDecision:
        """Return from the tag submenu to wherever it was opened from."""
        if self._tag_return == "compose":
            self.mode = "compose"
            self.overlay.update(self._render_compose())
        else:
            self.mode = "view"
            self.overlay.update(self._render_view())
        return False, None, None

    def _save_tag_config(self) -> RouteDecision:
        """Persist the tag config (add or update) and return to the selector."""
        name = self._tag_name_editor.buffer
        color = (
            self._tag_color[0],
            self._tag_color[1],
            self._tag_color[2],
        )
        if self._tag_config_id is None:
            saved = self.store.add_tag(name, color)
        else:
            saved = self.store.update_tag(self._tag_config_id, name=name, color=color)
        self.log_entry(
            "notes_mode.py__save_tag_config",
            saved=saved is not None,
            editing=self._tag_config_id,
        )
        if saved is None:
            # Blank name or a full list (10 tags): stay in the editor.
            self.overlay.update(self._render_tag_config())
            return False, None, None
        self._tags = self.store.read_tags()
        self._tag_cursor = next(
            (i for i, t in enumerate(self._tags) if t.id == saved.id), 0
        )
        self.mode = "tag"
        self.overlay.update(self._render_tag_menu())
        return False, None, None

    def _assign_compose_tag_by_slot(self, slot: int) -> RouteDecision:
        """Toggle the compose draft's tag in a quick-assign slot (Alt+digit).

        Pressing ``Alt`` plus the slot's number while composing mirrors the
        browse-list Alt+digit quick-tag (and the tag-submenu digit shortcut
        ``Ctrl+G`` then ``1``-``0``) without leaving the text editor. The slot
        index follows the tag list order shown in the submenu (1 = first tag,
        …, 0 = tenth). The tag lives only in memory until the note is saved, so
        no store mutation happens.

        Args:
            slot: Zero-based tag slot (number-row 1-9 then 0).

        Returns:
            A route decision swallowing the key.
        """
        tags = self.store.read_tags()
        if slot >= len(tags):
            return False, None, None
        tag_id = tags[slot].id
        if tag_id in self._compose_tags:
            self._compose_tags = [t for t in self._compose_tags if t != tag_id]
        else:
            self._compose_tags = [*self._compose_tags, tag_id]
        self.log_entry(
            "notes_mode.py__assign_compose_tag_by_slot",
            slot=slot, tag_id=tag_id, tags=self._compose_tags,
        )
        self.overlay.update(self._render_compose())
        return False, None, None
