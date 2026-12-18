"""Recover abandoned terminal launches only after corroborated absence."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from ..notes.backup import create_notes_backup
from .published_status import snapshot_is_fresh
from .tracker_state import phrase_automation_link_from_registry


def published_owners(snapshot, panes, now):
    """Check that the taskbar accounts for every tmux pane before inferring absence.
    Parameters: snapshot - published state; panes - ACC tmux names or None after a failed probe; now - poll clock.
    Returns: protected note IDs or None for incomplete or stale evidence.
    """
    print(f"snapshot={object.__repr__(snapshot)} {panes=} {now=}")
    rows = snapshot.get("entries")
    index = snapshot.get("by_note_id")
    result = None
    if (snapshot_is_fresh(snapshot, now=now) and isinstance(index, dict)
            and isinstance(rows, list) and all(isinstance(row, dict) for row in rows)
            and all(isinstance(row.get("tmux_name"), str) and row["tmux_name"]
                    and isinstance(row.get("note_id"), str) and row["note_id"] for row in rows)
            and {row["tmux_name"] for row in rows} == panes):
        result = set(index)
        result.update(row["note_id"] for row in rows)
    print(result)
    return result


@dataclass
class TerminalRecovery:
    """Track continuous absence separately from historical session bookmarks."""

    missing: dict[str, datetime] = field(default_factory=dict)
    observed: set[str] = field(default_factory=set)
    last_check: datetime | None = None

    def observe(self, store, snapshot, panes, registry, linked, now):
        """Recover abandoned terminal prompts on the background monitor thread.
        Parameters: self - absence history; store - In Progress store; snapshot - ACC state;
            panes - verified tmux names; registry - saved sessions; linked - live local note IDs;
            now - UTC observation time.
        Returns: IDs returned to Todo.
        """
        print(f"self={self} store={object.__repr__(store)} snapshot={object.__repr__(snapshot)} "
              f"{panes=} registry={object.__repr__(registry)} {linked=} {now=}")
        live = published_owners(snapshot, panes, now)
        if live is None or not registry:
            self.missing.clear()
            self.last_check = None
            print(set())
            return set()

        live.update(linked)
        self.observed.update(live)
        for uid in live:
            self.missing.pop(uid, None)
        if self.last_check is not None:
            elapsed = (now - self.last_check).total_seconds()
            if 0 <= elapsed < 10:
                print(set())
                return set()
            if elapsed < 0 or elapsed > 30:
                self.missing.clear()
        self.last_check = now

        # A saved session may still be awaiting once-per-boot restoration.
        saved = {phrase_automation_link_from_registry(row)[0] for row in registry}
        eligible = store.terminal_launch_ids()
        self.observed.intersection_update(eligible)
        absent = eligible - live - (saved - self.observed)
        self.missing = {uid: self.missing.get(uid, now) for uid in absent}
        due = {uid for uid, start in self.missing.items() if now - start >= timedelta(minutes=2)}
        recovered = set()
        if due:
            with store.mutation_transaction():
                confirmed = due & store.terminal_launch_ids()
                if confirmed:
                    create_notes_backup(store.path)
                for uid in sorted(confirmed):
                    if store.move_by_id(uid, "current_notes") is not None:
                        recovered.add(uid)
        print(recovered)
        return recovered
