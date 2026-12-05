"""Tests for lossless JSON notes persistence and legacy migration."""

import json
from concurrent.futures import ThreadPoolExecutor
import subprocess
import sys
import threading
import pytest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.notes import notes_store
from src.notes.browse_filter import BrowseFilterState, FILTER_NONE
from src.notes.notes_store import (
    CHRONOTYPES,
    TRANSFER_NOTE_SYSTEM_TAG,
    AgentPreset,
    NotesStore,
    ProjectCompletion,
    SCHEMA_VERSION,
    chain_note_after,
    current_chronotype,
    normalize_project_label,
    sort_by_chronotype,
    sort_by_last_edited,
)
from src.notes.workflow_notifier import (
    CORNER,
    DONE_RGB,
    WorkflowNotifier,
    format_done_notification_body,
    format_in_progress_notification_body,
)
from src.overlay.notes_display import format_progress_bar
from tests.test_workflow_notifier import RecordingOverlay


def _store(tmp_path):
    return NotesStore(path=tmp_path / "notes.json", collection="current_notes")


def test_missing_file_reads_as_empty(tmp_path):
    store = _store(tmp_path)
    assert store.read_newest_first() == []


def test_note_similarity_does_not_hold_the_shared_document_lock(tmp_path, monkeypatch):
    """Keep readers available while add computes its advisory similarity results.

    Parameters: tmp_path - isolated notes directory; monkeypatch - ranking hook.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    store = _store(tmp_path)
    observer = _store(tmp_path)
    text = "Verify the keyboard recovery path"
    assert store.add(text, detect_duplicates=False)
    old_id = store.read_entries_sorted()[0].id
    started = threading.Event()
    release = threading.Event()
    rank = notes_store._ranked_duplicates

    def blocked_rank(text, pairs, *, limit, min_score):
        """Pause real ranking at the boundary that previously held the lock.

        Parameters: text - candidate note; pairs - candidate entries by collection;
            limit - result cap; min_score - reporting threshold.
        Returns: the ranked matches for the pre-add snapshot.
        """
        print(f"text={text} pairs={pairs} limit={limit} min_score={min_score}")
        started.set()
        assert release.wait(5)
        result = rank(text, pairs, limit=limit, min_score=min_score)
        print(result)
        return result

    monkeypatch.setattr(notes_store, "_ranked_duplicates", blocked_rank)
    with ThreadPoolExecutor(max_workers=2) as pool:
        adding = pool.submit(store.add, text, dedupe=True)
        try:
            assert started.wait(2)
            current = pool.submit(observer.read_entries_sorted).result(timeout=0.5)
            assert len(current) == 1
            assert current[0].text == text
        finally:
            release.set()
        assert adding.result(timeout=2)
    assert [match.note.id for match in store.last_similar_notes] == [old_id]
    assert current[0].id != old_id
    print(None)


def test_transfer_system_tag_is_internal_reserved_metadata(tmp_path):
    """Transfer marks a note without exposing its reserved tag to users."""
    store = _store(tmp_path)
    store.add("continue this")

    updated = store.set_agent_transferred_at(0, True)

    assert updated is not None
    assert updated.agent_transferred is True
    assert updated.system_tags == [TRANSFER_NOTE_SYSTEM_TAG]
    assert store.read_tags() == []
    assert store.add_tag(TRANSFER_NOTE_SYSTEM_TAG, (1, 2, 3)) is None
    ordinary = store.add_tag("ordinary", (4, 5, 6))
    assert ordinary is not None
    assert (
        store.update_tag(
            ordinary.id,
            name=TRANSFER_NOTE_SYSTEM_TAG.upper(),
            color=(7, 8, 9),
        )
        is None
    )

    document = json.loads(store.path.read_text(encoding="utf-8"))
    document["current_notes"][0]["system_tags"].append("future-system-tag")
    store.path.write_text(json.dumps(document), encoding="utf-8")
    cleared = store.set_agent_transferred_at(0, False)

    assert cleared is not None
    assert cleared.agent_transferred is False
    assert cleared.system_tags == ["future-system-tag"]


def test_sorted_read_trace_requires_explicit_verbose_logging(tmp_path):
    """Repeated browse renders must not enter the general synchronous debug log."""
    from unittest.mock import MagicMock

    logger = MagicMock()
    store = NotesStore(
        path=tmp_path / "notes.json",
        collection="current_notes",
        logger=logger,
    )
    logger.reset_mock()

    store.read_entries_sorted()

    logger.log_entry.assert_not_called()
    logger.verbose.assert_called_once()


def test_agent_presets_persist_and_do_not_mutate_notes(tmp_path):
    """Reusable preset CRUD lives in the catalog, not in note entries."""
    store = _store(tmp_path)
    store.add("keep this note")
    created = store.add_agent_preset("ca", "gpt-6-astra", "high")

    assert store.read_agent_presets() == [created]
    updated = store.update_agent_preset(created.id, "cca", "opus", "max")
    assert updated == AgentPreset(created.id, "cca", "opus", "max")
    assert store.read_newest_first() == ["keep this note"]
    assert store.remove_agent_preset(created.id) is True
    assert store.read_agent_presets() == []


def test_move_agent_preset_reorders_catalog_without_losing_shared_data(tmp_path):
    """Preset reordering preserves notes and additive metadata in the shared JSON."""
    store = _store(tmp_path)
    store.add("keep this note")
    first = store.add_agent_preset("ca", "gpt-6-astra", "high")
    second = store.add_agent_preset("ga", "grok-4.5", None)
    document = json.loads(store.path.read_text(encoding="utf-8"))
    document["future_top_level"] = {"keep": True}
    document["agent_presets"][1]["future_preset_field"] = "keep"
    store.path.write_text(json.dumps(document), encoding="utf-8")

    reordered = store.move_agent_preset(second.id, -1)

    assert [preset.id for preset in reordered] == [second.id, first.id]
    assert store.read_newest_first() == ["keep this note"]
    persisted = json.loads(store.path.read_text(encoding="utf-8"))
    assert persisted["future_top_level"] == {"keep": True}
    assert persisted["agent_presets"][0]["future_preset_field"] == "keep"


def test_update_agent_model_by_id_changes_only_the_selected_note_model(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="in_progress_notes")
    store.add(
        "live task",
        agent_harness="ca",
        agent_model="gpt-5.5",
        agent_effort="high",
    )
    entry = store.read_entries_sorted()[0]

    updated = store.update_agent_model_by_id(entry.id, "gpt-6-astra")

    assert updated is not None
    assert updated.agent_model == "gpt-6-astra"
    assert updated.agent_harness == "ca"
    assert updated.agent_effort == "high"


def test_update_agent_codex_instance_by_id_sets_and_clears_only_the_override(
    tmp_path,
):
    """A Codex account override is additive note metadata keyed by stable id."""
    store = NotesStore(path=tmp_path / "notes.json", collection="in_progress_notes")
    store.add(
        "live task",
        agent_harness="ca",
        agent_model="gpt-6-astra",
        agent_effort="high",
    )
    entry = store.read_entries_sorted()[0]

    updated = store.update_agent_codex_instance_by_id(entry.id, 2)

    assert updated is not None
    assert updated.agent_codex_instance == 2
    assert updated.agent_harness == "ca"
    assert updated.agent_model == "gpt-6-astra"
    assert updated.agent_effort == "high"
    assert NotesStore(
        path=store.path, collection="in_progress_notes"
    ).read_entries_sorted()[0].agent_codex_instance == 2

    cleared = store.update_agent_codex_instance_by_id(entry.id, None)

    assert cleared is not None
    assert cleared.agent_codex_instance is None


def test_update_agent_codex_instance_by_id_rejects_non_positive_ids(tmp_path):
    """Stored instance ids follow ACC's positive CXn registry ids."""
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.add("task")
    entry = store.read_entries_sorted()[0]

    with pytest.raises(ValueError, match="positive integer"):
        store.update_agent_codex_instance_by_id(entry.id, 0)


def test_add_is_newest_first(tmp_path):
    store = _store(tmp_path)
    store.add("first")
    store.add("second")
    store.add("third")
    assert store.read_newest_first() == ["third", "second", "first"]


def test_catalog_reads_share_one_document_snapshot(tmp_path, monkeypatch):
    """Projects, tags, groups, and entries reuse one parse until the file changes."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    in_progress = NotesStore(path=path, collection="in_progress_notes")
    store.add("todo")
    in_progress.add("doing")
    store.add_project("alpha", (10, 20, 30))
    store.add_tag("urgent", (200, 20, 20))
    store.add_group("core")
    notes_path = path.resolve()
    real_read_text = Path.read_text
    reads = []

    def counting_read_text(self, *args, **kwargs):
        if Path(self).resolve() == notes_path:
            reads.append(1)
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", counting_read_text)
    store.read_projects()
    store.read_tags()
    store.read_groups()
    store.read_entries_sorted()
    in_progress.read_entries_sorted()
    store.read_daily_entries()
    assert len(reads) <= 1

    document = json.loads(path.read_text(encoding="utf-8"))
    document["current_notes"][0]["text"] = "todo from other checkout"
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    assert store.read_newest_first() == ["todo from other checkout"]


def test_add_persists_to_disk(tmp_path):
    path = tmp_path / "notes.json"
    NotesStore(path=path, collection="current_notes").add("remember this")
    # A fresh store instance must see the persisted note.
    assert NotesStore(path=path, collection="current_notes").read_newest_first() == ["remember this"]


def test_add_persists_compose_metadata_atomically(tmp_path):
    store = _store(tmp_path)

    store.add(
        "scheduled work",
        deadline="2030-01-02T03:04:00+00:00",
        notify=False,
        priority="medium",
    )

    entry = store.read_entries_sorted()[0]
    assert entry.deadline == "2030-01-02T03:04+00:00"
    assert entry.notify is False
    assert entry.priority == "medium"


def test_relative_schedule_persists_wall_clock_start(tmp_path):
    store = _store(tmp_path)

    store.add("scheduled", schedule_duration="01:02:03")

    entry = store.read_entries_sorted()[0]
    assert entry.schedule_duration == "01:02:03"
    assert entry.schedule_started_at is not None
    assert entry.schedule_due_at() - datetime.fromisoformat(entry.schedule_started_at) == timedelta(hours=1, minutes=2, seconds=3)


def test_update_text_and_metadata_is_one_stable_note_mutation(tmp_path):
    store = _store(tmp_path)
    store.add("before")
    original = store.read_entries_sorted()[0]

    updated = store.update_text_and_metadata_at(
        0,
        "after",
        deadline="2030-01-02T03:04:00+00:00",
        notify=False,
        priority="high",
    )

    assert updated is not None
    assert updated.id == original.id
    assert updated.text == "after"
    assert updated.deadline == "2030-01-02T03:04+00:00"
    assert updated.notify is False
    assert updated.priority == "high"


def test_update_text_preserves_note_metadata(tmp_path):
    store = _store(tmp_path)
    store.add("before")
    store.set_priority_at(0, "high")
    original = store.read_entries_sorted()[0]

    updated = store.update_text_at(0, "after")

    assert updated.text == "after"
    assert updated.id == original.id
    assert updated.created_at == original.created_at
    assert updated.priority == "high"


def test_update_text_by_id_preserves_agent_and_unknown_fields_losslessly(tmp_path):
    store = _store(tmp_path)
    store.add(
        "vague",
        priority="high",
        agent_harness="ca",
        agent_model="gpt-6-astra",
        agent_effort="high",
    )
    entry = store.read_entries_sorted()[0]
    document = json.loads(store.path.read_text(encoding="utf-8"))
    document["future_top_level"] = {"keep": True}
    document["current_notes"][0]["future_note_field"] = "keep"
    store.path.write_text(json.dumps(document), encoding="utf-8")

    updated = store.update_text_by_id(
        entry.id,
        "Implement the OAuth callback and cover rejected state tokens.",
    )

    assert updated is not None
    assert updated.priority == "high"
    assert updated.agent_harness == "ca"
    assert updated.agent_model == "gpt-6-astra"
    assert updated.agent_effort == "high"
    persisted = json.loads(store.path.read_text(encoding="utf-8"))
    assert persisted["future_top_level"] == {"keep": True}
    assert persisted["current_notes"][0]["future_note_field"] == "keep"


def test_json_contains_both_ordered_note_collections(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("old")
    store.add("new")
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert [note["text"] for note in document["current_notes"]] == ["old", "new"]
    assert document["current_notes"][0]["notify"] is True
    assert document["current_notes"][0]["deadline"] is None
    assert document["in_progress_notes"] == []
    assert document["used_notes"] == []
    assert document["done_notes"] == []
    assert document["projects"] == []
    assert document["groups"] == []


def test_newer_notes_document_with_extra_fields_loads_losslessly(tmp_path):
    """A newer worktree's additive fields survive an older-store update."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("keep this note")
    document = json.loads(path.read_text(encoding="utf-8"))
    document["version"] = 22
    document["workspace_filters"] = {"0": ["project-alpha"]}
    document["new_workspace_context"] = {"desktop": 0, "label": "coding"}
    document["current_notes"][0]["agent_variables"] = {"provider": "local"}
    path.write_text(json.dumps(document), encoding="utf-8")

    reopened = NotesStore(path=path, collection="current_notes")

    assert reopened.read_entries_sorted()[0].text == "keep this note"
    reopened.update_text_at(0, "updated note")
    persisted = json.loads(path.read_text(encoding="utf-8"))
    assert persisted["version"] == 23
    assert persisted["workspace_filters"] == {"0": ["project-alpha"]}
    assert persisted["new_workspace_context"] == {"desktop": 0, "label": "coding"}
    assert persisted["current_notes"][0]["agent_variables"] == {"provider": "local"}


def test_workspace_filter_modes_round_trip_across_restart(tmp_path):
    """Ctrl+W view choices survive a new store on the same document."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")

    assert store.read_workspace_filter_modes() == {}
    store.write_workspace_filter_modes({2: False, 5: True})

    reloaded = NotesStore(path=path, collection="current_notes")
    assert reloaded.read_workspace_filter_modes() == {2: False, 5: True}
    document = json.loads(path.read_text(encoding="utf-8"))
    # The legacy project-id list key keeps its separate meaning untouched.
    assert document["workspace_filter_modes"] == {"2": False, "5": True}
    assert "workspace_filters" not in document or document["workspace_filters"] == {}


def test_workspace_filter_modes_clear_when_empty(tmp_path):
    """An empty mapping removes the additive key instead of leaving ``{}``."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.write_workspace_filter_modes({4: True})

    store.write_workspace_filter_modes({})

    document = json.loads(path.read_text(encoding="utf-8"))
    assert "workspace_filter_modes" not in document


def test_workspace_filter_mode_read_ignores_malformed_entries(tmp_path):
    """Bad keys or values cannot wedge startup and are never rewritten."""
    path = tmp_path / "notes.json"
    NotesStore(path=path, collection="current_notes").add("keep")
    document = json.loads(path.read_text(encoding="utf-8"))
    document["workspace_filter_modes"] = {
        "3": True,
        "0": False,
        "11": True,
        "x": True,
        "4": "yes",
    }
    path.write_text(json.dumps(document), encoding="utf-8")

    store = NotesStore(path=path, collection="current_notes")

    assert store.read_workspace_filter_modes() == {3: True}


def test_write_workspace_filter_modes_rejects_malformed_input(tmp_path):
    """Invalid modes fail before the shared document is touched."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("keep this note")
    before = json.loads(path.read_text(encoding="utf-8"))

    with pytest.raises(ValueError):
        store.write_workspace_filter_modes({0: True})
    with pytest.raises(ValueError):
        store.write_workspace_filter_modes({4: "yes"})

    assert json.loads(path.read_text(encoding="utf-8")) == before


def test_newer_document_preserves_workspace_filter_modes_losslessly(tmp_path):
    """Older stores leave the additive field and opaque version intact."""
    path = tmp_path / "notes.json"
    NotesStore(path=path, collection="current_notes").add("keep")
    document = json.loads(path.read_text(encoding="utf-8"))
    document["version"] = 99
    document["workspace_filter_modes"] = {"7": True}
    path.write_text(json.dumps(document), encoding="utf-8")

    reopened = NotesStore(path=path, collection="current_notes")
    assert reopened.read_workspace_filter_modes() == {7: True}
    reopened.update_text_at(0, "updated note")

    persisted = json.loads(path.read_text(encoding="utf-8"))
    # Version metadata stays opaque: a newer revision is never downgraded.
    assert persisted["version"] == 99
    assert persisted["workspace_filter_modes"] == {"7": True}


def test_older_notes_document_loads_without_version_migration(tmp_path):
    """Legacy version metadata is opaque and is not rewritten on read."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("keep this note")
    document = json.loads(path.read_text(encoding="utf-8"))
    document["version"] = 22
    document.pop("workspace_filters", None)
    path.write_text(json.dumps(document), encoding="utf-8")

    reopened = NotesStore(path=path, collection="current_notes")

    assert reopened.read_newest_first() == ["keep this note"]
    persisted = json.loads(path.read_text(encoding="utf-8"))
    assert persisted["version"] == 23
    assert "workspace_filters" not in persisted


def test_add_persists_night_mode_flag(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.add("ship it", night_mode=True)
    entry = store.read_entries_sorted()[0]
    assert entry.night_mode is True
    document = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    assert document["current_notes"][0]["night_mode"] is True


def test_default_night_mode_is_false(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.add("ship it")
    assert store.read_entries_sorted()[0].night_mode is False


def test_update_text_and_metadata_preserves_night_mode_when_unset(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.add("ship it", night_mode=True)
    # Save unrelated metadata without passing night_mode: it must survive.
    updated = store.update_text_and_metadata_at(
        0, "ship it", deadline=None, notify=True, priority=None, project=None,
        daily=False, tags=[], agent_harness=None, agent_model=None,
        agent_effort=None,
    )
    assert updated.night_mode is True
    document = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    assert document["current_notes"][0]["night_mode"] is True


def test_toggle_night_mode_round_trips(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.add("ship it")
    assert store.read_entries_sorted()[0].night_mode is False
    toggled = store.toggle_night_mode_at(0)
    assert toggled.night_mode is True
    assert store.read_entries_sorted()[0].night_mode is True
    # Toggling again returns to False.
    assert store.toggle_night_mode_at(0).night_mode is False


def test_newer_document_with_night_mode_field_preserved_by_older_store(tmp_path):
    """An additive night_mode field from a newer checkout is kept on update."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("keep this note")
    document = json.loads(path.read_text(encoding="utf-8"))
    document["version"] = 22
    document["current_notes"][0]["night_mode"] = True
    path.write_text(json.dumps(document), encoding="utf-8")

    reopened = NotesStore(path=path, collection="current_notes")
    assert reopened.read_entries_sorted()[0].night_mode is True
    reopened.update_text_at(0, "updated note")
    persisted = json.loads(path.read_text(encoding="utf-8"))
    assert persisted["current_notes"][0]["night_mode"] is True


# -- Bench (in-progress notes set aside without leaving the collection) -------


def test_default_benched_is_false(tmp_path):
    """Missing bench field defaults to False so older documents stay valid."""
    store = NotesStore(path=tmp_path / "notes.json", collection="in_progress_notes")
    store.add("ship it")
    assert store.read_entries_sorted()[0].benched is False


def test_toggle_bench_round_trips_and_persists(tmp_path):
    """Toggle flips bench, persists across reload, and a second toggle clears it."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="in_progress_notes")
    store.add("ship it")

    toggled = store.toggle_benched_at(0)
    assert toggled is not None
    assert toggled.benched is True
    assert store.read_entries_sorted()[0].benched is True
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["in_progress_notes"][0]["benched"] is True

    reopened = NotesStore(path=path, collection="in_progress_notes")
    assert reopened.read_entries_sorted()[0].benched is True
    assert reopened.toggle_benched_at(0).benched is False
    assert reopened.read_entries_sorted()[0].benched is False


def test_toggle_bench_out_of_range_returns_none(tmp_path):
    """An index past the end of the collection is a no-op, not a crash."""
    store = NotesStore(path=tmp_path / "notes.json", collection="in_progress_notes")
    assert store.toggle_benched_at(0) is None


def test_toggle_bench_keeps_collection_and_unknown_fields(tmp_path):
    """Benching never moves the note or drops fields written by other checkouts."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="in_progress_notes")
    store.add("ship it")
    document = json.loads(path.read_text(encoding="utf-8"))
    document["in_progress_notes"][0]["future_field"] = "keep me"
    document["unknown_top_level"] = {"a": 1}
    path.write_text(json.dumps(document), encoding="utf-8")

    store.toggle_benched_at(0)

    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["in_progress_notes"][0]["future_field"] == "keep me"
    assert document["in_progress_notes"][0]["benched"] is True
    assert document["unknown_top_level"] == {"a": 1}
    assert len(document["in_progress_notes"]) == 1


# -- Pin (per-category top override for active lists) -------------------------


def test_default_pin_is_false(tmp_path):
    """Missing pin field defaults to unpinned so older documents stay valid."""
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.add("ship it")
    assert store.read_entries_sorted()[0].pinned is False


def test_toggle_pin_round_trips_and_persists(tmp_path):
    """Toggle flips pin, persists across reload, and a second toggle clears it."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("ship it")
    assert store.read_entries_sorted()[0].pinned is False

    toggled = store.toggle_pin_at(0)
    assert toggled is not None
    assert toggled.pinned is True
    assert store.read_entries_sorted()[0].pinned is True
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["current_notes"][0]["pinned"] is True

    reopened = NotesStore(path=path, collection="current_notes")
    assert reopened.read_entries_sorted()[0].pinned is True
    assert reopened.toggle_pin_at(0).pinned is False
    assert reopened.read_entries_sorted()[0].pinned is False


def test_pin_sorts_above_higher_priority_and_sooner_deadline(tmp_path):
    """Pinned notes lead the active list regardless of priority or deadline."""
    store = _store(tmp_path)
    store.add("high unpinned")
    store.set_priority_at(0, "high")
    store.add("low pinned with later deadline")
    store.add("medium unpinned with sooner deadline")

    def index_of(text):
        return [entry.text for entry in store.read_entries_sorted()].index(text)

    store.update_deadline_at(
        index_of("low pinned with later deadline"), "2030-12-01T12:00:00+00:00"
    )
    store.set_priority_at(index_of("low pinned with later deadline"), "low")
    store.update_deadline_at(
        index_of("medium unpinned with sooner deadline"), "2030-01-01T12:00:00+00:00"
    )
    store.set_priority_at(index_of("medium unpinned with sooner deadline"), "medium")
    store.toggle_pin_at(index_of("low pinned with later deadline"))

    # Without pin the order would be high → medium-sooner → low-later; pin
    # pulls the low note to the top while leaving relative unpinned order alone.
    assert store.read_newest_first() == [
        "low pinned with later deadline",
        "high unpinned",
        "medium unpinned with sooner deadline",
    ]


def test_pin_sort_applies_independently_per_active_collection(tmp_path):
    """Todo, in-progress, and blocked each pin-sort only within themselves."""
    path = tmp_path / "notes.json"
    todo = NotesStore(path=path, collection="current_notes")
    progress = NotesStore(path=path, collection="in_progress_notes")
    blocked = NotesStore(path=path, collection="blocked_notes")

    todo.add("todo high unpinned")
    todo.set_priority_at(0, "high")
    todo.add("todo low pinned")
    todo.set_priority_at(1, "low")
    todo.toggle_pin_at(
        next(i for i, e in enumerate(todo.read_entries_sorted()) if e.text == "todo low pinned")
    )

    progress.add("ip high unpinned")
    progress.set_priority_at(0, "high")
    progress.add("ip low pinned")
    progress.set_priority_at(1, "low")
    progress.toggle_pin_at(
        next(
            i
            for i, e in enumerate(progress.read_entries_sorted())
            if e.text == "ip low pinned"
        )
    )

    blocked.add("blocked high unpinned")
    blocked.set_priority_at(0, "high")
    blocked.add("blocked low pinned")
    blocked.set_priority_at(1, "low")
    blocked.toggle_pin_at(
        next(
            i
            for i, e in enumerate(blocked.read_entries_sorted())
            if e.text == "blocked low pinned"
        )
    )

    assert [e.text for e in todo.read_entries_sorted()] == [
        "todo low pinned",
        "todo high unpinned",
    ]
    assert [e.text for e in progress.read_entries_sorted()] == [
        "ip low pinned",
        "ip high unpinned",
    ]
    assert [e.text for e in blocked.read_entries_sorted()] == [
        "blocked low pinned",
        "blocked high unpinned",
    ]


def test_among_pinned_existing_active_sort_still_applies(tmp_path):
    """Pin only splits bands; priority/deadline still order within each band."""
    store = _store(tmp_path)
    for text in ("pinned low", "pinned high", "unpinned high", "unpinned low"):
        store.add(text)
    for text, priority in (
        ("pinned low", "low"),
        ("pinned high", "high"),
        ("unpinned high", "high"),
        ("unpinned low", "low"),
    ):
        index = next(i for i, e in enumerate(store.read_entries_sorted()) if e.text == text)
        store.set_priority_at(index, priority)
    for text in ("pinned low", "pinned high"):
        index = next(i for i, e in enumerate(store.read_entries_sorted()) if e.text == text)
        store.toggle_pin_at(index)

    assert store.read_newest_first() == [
        "pinned high",
        "pinned low",
        "unpinned high",
        "unpinned low",
    ]


def test_done_and_used_ordering_ignore_pin(tmp_path):
    """Done and used collections keep append/recency order even if pin is set."""
    path = tmp_path / "notes.json"
    done = NotesStore(path=path, collection="done_notes")
    used = NotesStore(path=path, collection="used_notes")
    done.add("done first")
    done.add("done second")
    used.add("used older")
    used.add("used newer")

    document = json.loads(path.read_text(encoding="utf-8"))
    document["done_notes"][0]["pinned"] = True  # older done entry
    document["used_notes"][0]["pinned"] = True  # older used entry
    path.write_text(json.dumps(document), encoding="utf-8")

    # Done is newest-first (append order reversed); pin must not reorder.
    assert [e.text for e in done.read_entries_sorted()] == ["done second", "done first"]
    # Used is newest-first by created_at; pin must not reorder.
    assert [e.text for e in used.read_entries_sorted()] == ["used newer", "used older"]


def test_pin_and_unknown_fields_survive_reload_and_edit(tmp_path):
    """Pin plus unrelated unknown note fields round-trip through store writes."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("keep metadata")
    store.toggle_pin_at(0)
    document = json.loads(path.read_text(encoding="utf-8"))
    document["future_top_level"] = {"keep": True}
    document["current_notes"][0]["future_note_field"] = "preserve me"
    path.write_text(json.dumps(document), encoding="utf-8")

    reopened = NotesStore(path=path, collection="current_notes")
    assert reopened.read_entries_sorted()[0].pinned is True
    reopened.update_text_at(0, "edited text")
    persisted = json.loads(path.read_text(encoding="utf-8"))
    assert persisted["future_top_level"] == {"keep": True}
    assert persisted["current_notes"][0]["pinned"] is True
    assert persisted["current_notes"][0]["future_note_field"] == "preserve me"
    assert persisted["current_notes"][0]["text"] == "edited text"


def test_version_eleven_json_migrates_to_twelve_with_agent_fields(tmp_path):
    path = tmp_path / "notes.json"
    note = {
        "id": "n1",
        "text": "send to agent",
        "created_at": "2030-01-01T00:00:00+00:00",
        "deadline": None,
        "notify": True,
        "notified_at": None,
        "priority": "medium",
        "project": None,
        "event_date": None,
        "notify_before": None,
        "daily": False,
        "daily_done_at": None,
        "tags": [],
    }
    path.write_text(
        json.dumps(
            {
                "version": 11,
                "current_notes": [note],
                "in_progress_notes": [],
                "used_notes": [],
                "done_notes": [],
                "projects": [],
                "tags": [],
                "groups": [],
            }
        ),
        encoding="utf-8",
    )
    store = NotesStore(path=path, collection="current_notes")
    assert store.read_entries_sorted()[0].agent_harness is None
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert document["current_notes"][0]["agent_harness"] is None
    assert document["current_notes"][0]["agent_model"] is None
    assert document["current_notes"][0]["agent_effort"] is None


def test_version_fourteen_json_migrates_to_fifteen_with_browse_filters(tmp_path):
    path = tmp_path / "notes.json"
    path.write_text(
        json.dumps(
            {
                "version": 14,
                "current_notes": [],
                "in_progress_notes": [],
                "blocked_notes": [],
                "used_notes": [],
                "done_notes": [],
                "projects": [],
                "tags": [],
                "groups": [],
            }
        ),
        encoding="utf-8",
    )
    store = NotesStore(path=path, collection="current_notes")
    assert store.read_browse_filters().as_dict() == {
        "projects": [],
        "groups": [],
        "tags": [],
        "harness": [],
        "model": [],
        "effort": [],
    }
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert document["browse_filters"]["tags"] == []


def test_write_browse_filters_persists_and_prunes_stale_ids(tmp_path):
    store = _store(tmp_path)
    project = store.add_project("alpha", (1, 2, 3))
    tag = store.add_tag("ship", (4, 5, 6))
    assert project is not None and tag is not None
    store.write_browse_filters(
        BrowseFilterState(
            projects=[project.id, "missing-project"],
            groups=[],
            tags=[tag.id],
            harness=["ca"],
            model=[],
            effort=["high"],
        )
    )
    reloaded = store.read_browse_filters()
    assert reloaded.projects == [project.id]
    assert reloaded.tags == [tag.id]
    assert reloaded.harness == ["ca"]
    assert reloaded.effort == ["high"]


def test_version_thirteen_json_migrates_to_fourteen_with_hidden_flag(tmp_path):
    path = tmp_path / "notes.json"
    path.write_text(
        json.dumps(
            {
                "version": 13,
                "current_notes": [],
                "in_progress_notes": [],
                "blocked_notes": [],
                "used_notes": [],
                "done_notes": [],
                "projects": [
                    {
                        "id": "p1",
                        "name": "alpha",
                        "color": [10, 20, 30],
                    }
                ],
                "tags": [],
                "groups": [],
            }
        ),
        encoding="utf-8",
    )
    store = NotesStore(path=path, collection="current_notes")
    project = store.read_projects()[0]
    assert project.hidden is False
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert "hidden" not in document["projects"][0]


def test_project_label_round_trips_through_add_and_reload(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    project = store.add_project("agent command center", (10, 20, 30), "ACC")
    assert project is not None
    assert project.label == "ACC"
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["projects"][0]["label"] == "ACC"
    reopened = NotesStore(path=path, collection="current_notes")
    assert reopened.read_projects()[0].label == "ACC"


def test_project_without_label_omits_key_and_defaults_empty(tmp_path):
    store = _store(tmp_path)
    project = store.add_project("alpha", (1, 2, 3))
    assert project.label == ""
    document = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    assert "label" not in document["projects"][0]


def test_update_project_sets_and_clears_label(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    alpha = store.add_project("alpha", (1, 2, 3))
    tagged = store.update_project(alpha.id, name="alpha", color=(1, 2, 3), label="ACC")
    assert tagged.label == "ACC"
    assert json.loads(path.read_text(encoding="utf-8"))["projects"][0]["label"] == "ACC"
    cleared = store.update_project(alpha.id, name="alpha", color=(1, 2, 3), label="")
    assert cleared.label == ""
    assert "label" not in json.loads(path.read_text(encoding="utf-8"))["projects"][0]


def test_rename_project_preserves_stable_references_and_unknown_fields(tmp_path):
    """Renaming changes only the catalog name, never id-based references."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    project = store.add_project("old-name", (1, 2, 3), "OLD")
    assert project is not None
    store.set_project_path(project.id, str(tmp_path / "old-name"))
    store.add("linked task", project=project.id)
    group = store.add_group("bundle")
    assert group is not None
    store.toggle_group_project(group.id, project.id)
    store.write_browse_filters(BrowseFilterState(projects=[project.id]))
    document = json.loads(path.read_text(encoding="utf-8"))
    document["projects"][0]["future_field"] = {"keep": True}
    path.write_text(json.dumps(document), encoding="utf-8")

    renamed = store.rename_project(project.id, "new-name")

    assert renamed is not None
    assert renamed.id == project.id
    assert renamed.name == "new-name"
    assert renamed.path == str(tmp_path / "old-name")
    assert renamed.color == (1, 2, 3)
    assert renamed.label == "OLD"
    assert store.read_entries_sorted()[0].project == project.id
    assert store.read_groups()[0].project_ids == [project.id]
    assert store.read_browse_filters().projects == [project.id]
    persisted = json.loads(path.read_text(encoding="utf-8"))
    assert persisted["projects"][0]["future_field"] == {"keep": True}


def test_rename_project_rejects_blank_or_unknown_id_without_writing(tmp_path):
    """Invalid rename requests leave the shared document byte-for-byte alone."""
    store = _store(tmp_path)
    project = store.add_project("old-name", (1, 2, 3))
    before = store.path.read_bytes()

    assert store.rename_project(project.id, "   ") is None
    assert store.rename_project("missing", "new-name") is None
    assert store.path.read_bytes() == before


def test_field_setters_preserve_label(tmp_path):
    store = _store(tmp_path)
    alpha = store.add_project("alpha", (1, 2, 3), "ACC")
    assert store.set_project_hidden(alpha.id, True).label == "ACC"
    assert store.set_project_vibe(alpha.id, True).label == "ACC"
    assert store.set_project_workspace(alpha.id, 2).label == "ACC"
    assert store.set_project_path(alpha.id, "/tmp/repo").label == "ACC"
    assert store.read_projects()[0].label == "ACC"


def test_normalize_project_label_sanitizes_and_caps():
    assert normalize_project_label("  A C C  ") == "A C C"
    assert normalize_project_label("ACC\n") == "ACC"
    assert normalize_project_label(None) == ""
    assert len(normalize_project_label("X" * 40)) == 12


def test_unknown_project_fields_survive_label_edit(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    project = store.add_project("alpha", (10, 20, 30))
    # Simulate a sibling checkout writing a field this revision does not know.
    document = json.loads(path.read_text(encoding="utf-8"))
    document["projects"][0]["future_field"] = "keep-me"
    path.write_text(json.dumps(document), encoding="utf-8")
    reopened = NotesStore(path=path, collection="current_notes")
    reopened.update_project(project.id, name="alpha", color=(10, 20, 30), label="ACC")
    result = json.loads(path.read_text(encoding="utf-8"))
    assert result["projects"][0]["future_field"] == "keep-me"
    assert result["projects"][0]["label"] == "ACC"


def test_set_project_hidden_persists_flag(tmp_path):
    store = _store(tmp_path)
    alpha = store.add_project("alpha", (10, 20, 30))
    updated = store.set_project_hidden(alpha.id, True)
    assert updated is not None
    assert updated.hidden is True
    assert store.read_projects()[0].hidden is True
    document = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    assert document["projects"][0]["hidden"] is True
    restored = store.set_project_hidden(alpha.id, False)
    assert restored.hidden is False
    assert "hidden" not in store.read_projects()[0].as_dict()


def test_version_twelve_json_migrates_to_thirteen_with_blocked_collection(tmp_path):
    path = tmp_path / "notes.json"
    note = {
        "id": "n1",
        "text": "send to agent",
        "created_at": "2030-01-01T00:00:00+00:00",
        "deadline": None,
        "notify": True,
        "notified_at": None,
        "priority": "medium",
        "project": None,
        "event_date": None,
        "notify_before": None,
        "daily": False,
        "daily_done_at": None,
        "tags": [],
        "agent_harness": None,
        "agent_model": None,
        "agent_effort": None,
    }
    path.write_text(
        json.dumps(
            {
                "version": 12,
                "current_notes": [note],
                "in_progress_notes": [],
                "used_notes": [],
                "done_notes": [],
                "projects": [],
                "tags": [],
                "groups": [],
            }
        ),
        encoding="utf-8",
    )
    store = NotesStore(path=path, collection="current_notes")
    assert store.read_entries_sorted()[0].agent_harness is None
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert document["blocked_notes"] == []


def test_blocked_collection_round_trips_through_add_move(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("do later")
    blocked = NotesStore(path=path, collection="blocked_notes")
    assert blocked.read_entries_sorted() == []
    store.move_at_to(0, "blocked_notes")
    assert store.read_entries_sorted() == []
    assert blocked.read_entries_sorted()[0].text == "do later"
    # The blocked note stays sorted among the active collections' deadline rules.
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert document["blocked_notes"][0]["text"] == "do later"

def test_add_persists_agent_config_and_round_trips(tmp_path):
    store = _store(tmp_path)
    store.add("ship it", agent_harness="ca", agent_model="gpt-6-astra", agent_effort="high")
    entry = store.read_entries_sorted()[0]
    assert entry.agent_harness == "ca"
    assert entry.agent_model == "gpt-6-astra"
    assert entry.agent_effort == "high"
    document = json.loads(store.path.read_text(encoding="utf-8"))
    assert document["current_notes"][0]["agent_harness"] == "ca"
    # Defaults omit the agent fields when not requested.
    store.add("plain")
    plain = next(e for e in store.read_entries_sorted() if e.text == "plain")
    assert plain.agent_harness is None
    assert plain.agent_model is None
    assert plain.agent_effort is None


def test_add_accepts_external_stable_id_without_changing_boolean_contract(tmp_path):
    """External launchers can link a note while normal callers still get bools."""
    store = NotesStore(path=tmp_path / "notes.json", collection="in_progress_notes")

    assert store.add("linked task", note_id="terminal-note-1") is True
    assert store.read_entries_sorted()[0].id == "terminal-note-1"
    assert store.add("   ", note_id="ignored") is False


def test_cross_process_adds_do_not_overwrite_each_other(tmp_path):
    """Separate CLI processes serialize read-modify-write cycles for one document."""
    notes_file = tmp_path / "notes.json"
    script = """
import sys
import time
from src.notes.notes_store import NotesStore

original_write = NotesStore._write_document

def slow_write(self, document):
    time.sleep(0.01)
    original_write(self, document)

NotesStore._write_document = slow_write
store = NotesStore(path=sys.argv[1], collection="in_progress_notes")
for index in range(10):
    store.add(f"{sys.argv[2]}-{index}")
"""
    processes = [
        subprocess.Popen(
            [sys.executable, "-c", script, str(notes_file), prefix],
            cwd=Path(__file__).resolve().parents[1],
        )
        for prefix in ("left", "right")
    ]

    assert [process.wait(timeout=20) for process in processes] == [0, 0]
    entries = NotesStore(path=notes_file, collection="in_progress_notes").read_entries_sorted()
    assert {entry.text for entry in entries} == {
        *(f"left-{index}" for index in range(10)),
        *(f"right-{index}" for index in range(10)),
    }


def test_update_text_and_metadata_persists_agent_config(tmp_path):
    store = _store(tmp_path)
    store.add("ship it")
    store.update_text_and_metadata_at(
        0,
        "ship it",
        deadline=None,
        notify=True,
        priority=None,
        agent_harness="cca",
        agent_model="fable[1m]",
        agent_effort="max",
    )
    entry = store.read_entries_sorted()[0]
    assert entry.agent_harness == "cca"
    assert entry.agent_model == "fable[1m]"
    assert entry.agent_effort == "max"


def test_invalid_agent_effort_is_rejected(tmp_path):
    store = _store(tmp_path)
    with pytest.raises(ValueError):
        store.add("bad effort", agent_effort="super")


def test_ultra_agent_effort_is_accepted(tmp_path):
    """GPT-6 Astra's ultra reasoning effort is a valid stored level."""
    store = _store(tmp_path)
    store.add("frontier job", agent_effort="ultra")
    assert store.read_entries_sorted()[0].agent_effort == "ultra"


def test_version_one_json_migrates_to_note_objects(tmp_path):
    path = tmp_path / "notes.json"
    path.write_text(
        json.dumps({"version": 1, "current_notes": ["old"], "used_notes": ["used"]}),
        encoding="utf-8",
    )

    store = NotesStore(path=path, collection="current_notes")

    assert store.read_newest_first() == ["old"]
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert document["current_notes"][0]["text"] == "old"
    assert document["used_notes"][0]["text"] == "used"
    assert document["done_notes"] == []
    assert document["projects"] == []


def test_version_two_json_migrates_by_adding_unset_priority(tmp_path):
    path = tmp_path / "notes.json"
    note = {
        "id": "11111111-1111-1111-1111-111111111111",
        "text": "old style",
        "created_at": "2026-01-01T00:00:00+00:00",
        "deadline": None,
        "notify": True,
        "notified_at": None,
    }
    path.write_text(
        json.dumps({"version": 2, "current_notes": [note], "used_notes": []}),
        encoding="utf-8",
    )

    store = NotesStore(path=path, collection="current_notes")

    assert store.read_entries_sorted()[0].priority is None
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert document["current_notes"][0]["priority"] is None
    assert document["current_notes"][0]["project"] is None
    assert document["current_notes"][0]["text"] == "old style"


def test_set_priority_persists_and_sorts_high_medium_low_then_unset(tmp_path):
    store = _store(tmp_path)
    store.add("plain")
    store.add("low note")
    store.add("high note")
    store.add("medium note")
    for text, priority in (
        ("low note", "low"),
        ("high note", "high"),
        ("medium note", "medium"),
    ):
        index = next(
            i for i, entry in enumerate(store.read_entries_sorted()) if entry.text == text
        )
        store.set_priority_at(index, priority)

    assert store.read_newest_first() == ["high note", "medium note", "low note", "plain"]
    # A fresh store sees the persisted priorities.
    reloaded = NotesStore(path=store.path, collection="current_notes").read_entries_sorted()
    assert [entry.priority for entry in reloaded] == ["high", "medium", "low", None]


def test_priority_can_be_changed_and_cleared_any_time(tmp_path):
    store = _store(tmp_path)
    store.add("note")
    store.set_priority_at(0, "low")
    assert store.read_entries_sorted()[0].priority == "low"
    store.set_priority_at(0, "high")
    assert store.read_entries_sorted()[0].priority == "high"
    store.set_priority_at(0, None)
    assert store.read_entries_sorted()[0].priority is None


def test_unknown_priority_is_rejected(tmp_path):
    store = _store(tmp_path)
    store.add("note")
    try:
        store.set_priority_at(0, "urgent")
    except ValueError:
        pass
    else:  # pragma: no cover - explicit validation assertion
        raise AssertionError("unknown priority must be rejected")
    assert store.set_priority_at(5, "high") is None


def test_priority_is_primary_group_and_deadlines_lead_their_band(tmp_path):
    store = _store(tmp_path)
    store.add("high undated")
    store.set_priority_at(0, "high")
    store.add("low with sooner deadline")
    store.add("plain with later deadline")

    def index_of(text):
        return [entry.text for entry in store.read_entries_sorted()].index(text)

    store.update_deadline_at(index_of("plain with later deadline"), "2030-06-01T12:00:00+00:00")
    store.update_deadline_at(index_of("low with sooner deadline"), "2030-05-01T12:00:00+00:00")
    store.set_priority_at(index_of("low with sooner deadline"), "low")

    # Priority is the primary grouping: the high-priority undated note leads,
    # then the low-priority sooner deadline (top of the low band), then the
    # unprioritized later deadline. A low-priority deadline never outranks a
    # higher-priority note; it leads only within the low-priority band.
    assert store.read_newest_first() == [
        "high undated",
        "low with sooner deadline",
        "plain with later deadline",
    ]

def test_priority_respected_within_deadline_group(tmp_path):
    store = _store(tmp_path)
    store.add("high with later deadline")
    store.add("low with sooner deadline")
    store.add("high undated")

    def index_of(text):
        return [entry.text for entry in store.read_entries_sorted()].index(text)

    # The low-priority note has the EARLIER deadline; under the old sort it
    # floated above the high-priority note. With priority-primary ordering it
    # drops to the top of the low-priority band, below the high-priority notes.
    store.update_deadline_at(index_of("low with sooner deadline"), "2030-05-01T12:00:00+00:00")
    store.set_priority_at(index_of("low with sooner deadline"), "low")
    store.update_deadline_at(index_of("high with later deadline"), "2030-06-01T12:00:00+00:00")
    store.set_priority_at(index_of("high with later deadline"), "high")
    store.set_priority_at(index_of("high undated"), "high")

    # Priority is the primary group: both high-priority notes lead, then the
    # low-priority (sooner) deadline at the top of the low band.
    assert store.read_newest_first() == [
        "high with later deadline",
        "high undated",
        "low with sooner deadline",
    ]


def test_deadlines_sort_first_by_closest_then_undated_newest(tmp_path):
    store = _store(tmp_path)
    store.add("undated old")
    store.add("later")
    store.update_deadline_at(0, "2030-06-01T12:00:00+00:00")
    store.add("sooner")
    store.update_deadline_at(1, "2030-05-01T12:00:00+00:00")
    store.add("undated new")

    assert store.read_newest_first() == [
        "sooner",
        "later",
        "undated new",
        "undated old",
    ]


def test_project_slot_outranks_recency_within_undated_band(tmp_path):
    store = _store(tmp_path)
    # Projects created in slot order: alpha=slot1, bravo=slot2, charlie=slot3.
    alpha = store.add_project("alpha", (1, 1, 1))
    bravo = store.add_project("bravo", (2, 2, 2))
    charlie = store.add_project("charlie", (3, 3, 3))

    # Add notes in an order whose recency sort would NEVER match slot order:
    # newest-first by creation would give charlie, bravo, alpha, untagged, but
    # the project-slot grouping must win over recency.
    store.add("tagged alpha")
    store.add("tagged charlie")
    store.add("tagged bravo")
    store.add("untagged")

    def index_of(text):
        return [entry.text for entry in store.read_entries_sorted()].index(text)

    store.set_project_at(index_of("tagged alpha"), alpha.id)
    store.set_project_at(index_of("tagged bravo"), bravo.id)
    store.set_project_at(index_of("tagged charlie"), charlie.id)

    # Project quick-assign slot orders the band; untagged notes sort after every
    # tagged one, regardless of when each note was created.
    assert [entry.text for entry in store.read_entries_sorted()] == [
        "tagged alpha",
        "tagged bravo",
        "tagged charlie",
        "untagged",
    ]


def test_remove_tag_strips_definition_and_note_assignments(tmp_path):
    store = _store(tmp_path)
    store.add("one")
    store.add("two")
    tag = store.add_tag("test", (1, 2, 3))
    other = store.add_tag("keep", (4, 5, 6))
    store.set_tags_at(0, [tag.id, other.id])
    store.set_tags_at(1, [tag.id])

    assert store.remove_tag(tag.id) is True
    assert [entry.name for entry in store.read_tags()] == ["keep"]
    assert store.read_entries_sorted()[0].tags == [other.id]
    assert store.read_entries_sorted()[1].tags == []
    assert store.remove_tag("missing") is False


def test_remove_tag_prunes_browse_filters(tmp_path):
    store = _store(tmp_path)
    tag = store.add_tag("ship", (1, 2, 3))
    assert tag is not None
    store.write_browse_filters(BrowseFilterState(tags=[tag.id]))
    assert store.remove_tag(tag.id) is True
    assert store.read_browse_filters().tags == []


def test_remove_group_prunes_browse_filters(tmp_path):
    store = _store(tmp_path)
    group = store.add_group("alpha")
    assert group is not None
    store.write_browse_filters(BrowseFilterState(groups=[group.id]))
    assert store.remove_group(group.id) is True
    assert store.read_browse_filters().groups == []


def test_remove_project_strips_definition_note_and_group_refs(tmp_path):
    """remove_project drops the definition and cleans note/group references."""
    store = _store(tmp_path)
    gone = store.add_project("gone", (1, 2, 3))
    keep = store.add_project("keep", (4, 5, 6))
    assert gone is not None and keep is not None
    store.add("tagged gone")
    store.add("tagged keep")

    def index_of(text: str) -> int:
        return next(
            i
            for i, entry in enumerate(store.read_entries_sorted())
            if entry.text == text
        )

    store.set_project_at(index_of("tagged gone"), gone.id)
    store.set_project_at(index_of("tagged keep"), keep.id)
    group = store.add_group("bundle")
    assert group is not None
    store.toggle_group_project(group.id, gone.id)
    store.toggle_group_project(group.id, keep.id)

    assert store.remove_project(gone.id) is True
    assert [entry.name for entry in store.read_projects()] == ["keep"]
    notes = {entry.text: entry.project for entry in store.read_entries_sorted()}
    assert notes["tagged gone"] is None
    assert notes["tagged keep"] == keep.id
    remaining = store.read_groups()[0]
    assert remaining.project_ids == [keep.id]
    assert store.remove_project("missing") is False
    assert store.remove_project(gone.id) is False


def test_remove_project_prunes_browse_and_workspace_filters(tmp_path):
    """Deleted project ids leave browse and workspace filter selections."""
    store = _store(tmp_path)
    project = store.add_project("ship", (1, 2, 3))
    other = store.add_project("stay", (4, 5, 6))
    assert project is not None and other is not None
    store.write_browse_filters(BrowseFilterState(projects=[project.id, other.id]))
    store.write_workspace_filter(1, {project.id, other.id, FILTER_NONE})

    assert store.remove_project(project.id) is True
    assert store.read_browse_filters().projects == [other.id]
    assert store.read_workspace_filter(1) == {other.id, FILTER_NONE}


def test_remove_project_strips_all_collections(tmp_path):
    """Project tags are cleared across every note collection in the document."""
    path = tmp_path / "notes.json"
    active = NotesStore(path=path, collection="current_notes")
    project = active.add_project("alpha", (10, 20, 30))
    assert project is not None
    active.add("todo note")
    active.set_project_at(0, project.id)
    done = NotesStore(path=path, collection="done_notes", max_entries=200)
    done.add("done note")
    done.set_project_at(0, project.id)
    progress = NotesStore(path=path, collection="in_progress_notes")
    progress.add("wip note")
    progress.set_project_at(0, project.id)

    assert active.remove_project(project.id) is True
    assert active.read_entries_sorted()[0].project is None
    assert done.read_entries_sorted()[0].project is None
    assert progress.read_entries_sorted()[0].project is None


def test_merge_projects_reassigns_notes_groups_and_filters(tmp_path):
    """merge_projects moves every source ref onto destination then drops source."""
    store = _store(tmp_path)
    source = store.add_project("source", (1, 2, 3))
    dest = store.add_project("dest", (4, 5, 6))
    other = store.add_project("other", (7, 8, 9))
    assert source is not None and dest is not None and other is not None
    store.add("tagged source")
    store.add("tagged dest")
    store.add("tagged other")

    def index_of(text: str) -> int:
        return next(
            i
            for i, entry in enumerate(store.read_entries_sorted())
            if entry.text == text
        )

    store.set_project_at(index_of("tagged source"), source.id)
    store.set_project_at(index_of("tagged dest"), dest.id)
    store.set_project_at(index_of("tagged other"), other.id)
    group = store.add_group("bundle")
    assert group is not None
    store.toggle_group_project(group.id, source.id)
    store.toggle_group_project(group.id, dest.id)
    store.toggle_group_project(group.id, other.id)
    store.write_browse_filters(
        BrowseFilterState(projects=[source.id, dest.id, other.id])
    )
    store.write_workspace_filter(1, {source.id, other.id, FILTER_NONE})

    assert store.merge_projects(source.id, dest.id) is True
    assert [entry.name for entry in store.read_projects()] == ["dest", "other"]
    notes = {entry.text: entry.project for entry in store.read_entries_sorted()}
    assert notes["tagged source"] == dest.id
    assert notes["tagged dest"] == dest.id
    assert notes["tagged other"] == other.id
    remaining = store.read_groups()[0]
    # Source membership becomes dest; dest already present so no duplicate.
    assert remaining.project_ids == [dest.id, other.id]
    assert store.read_browse_filters().projects == [dest.id, other.id]
    assert store.read_workspace_filter(1) == {dest.id, other.id, FILTER_NONE}


def test_merge_projects_rewrites_all_collections(tmp_path):
    """Source project tags are rewritten across every note collection."""
    path = tmp_path / "notes.json"
    active = NotesStore(path=path, collection="current_notes")
    source = active.add_project("from", (10, 20, 30))
    dest = active.add_project("to", (40, 50, 60))
    assert source is not None and dest is not None
    active.add("todo note")
    active.set_project_at(0, source.id)
    done = NotesStore(path=path, collection="done_notes", max_entries=200)
    done.add("done note")
    done.set_project_at(0, source.id)
    progress = NotesStore(path=path, collection="in_progress_notes")
    progress.add("wip note")
    progress.set_project_at(0, source.id)

    assert active.merge_projects(source.id, dest.id) is True
    assert active.read_entries_sorted()[0].project == dest.id
    assert done.read_entries_sorted()[0].project == dest.id
    assert progress.read_entries_sorted()[0].project == dest.id
    assert [p.name for p in active.read_projects()] == ["to"]


def test_merge_projects_rejects_self_and_missing_without_mutation(tmp_path):
    """Self-merge and unknown ids leave the document unchanged."""
    store = _store(tmp_path)
    source = store.add_project("alpha", (1, 2, 3))
    dest = store.add_project("beta", (4, 5, 6))
    assert source is not None and dest is not None
    store.add("note")
    store.set_project_at(0, source.id)
    store.write_browse_filters(BrowseFilterState(projects=[source.id]))
    before = (tmp_path / "notes.json").read_text(encoding="utf-8")

    assert store.merge_projects(source.id, source.id) is False
    assert store.merge_projects(source.id, "missing") is False
    assert store.merge_projects("missing", dest.id) is False
    assert store.merge_projects("gone", "also-gone") is False
    assert (tmp_path / "notes.json").read_text(encoding="utf-8") == before
    assert [p.name for p in store.read_projects()] == ["alpha", "beta"]
    assert store.read_entries_sorted()[0].project == source.id
    assert store.read_browse_filters().projects == [source.id]


def test_tag_slot_tie_breaks_after_project_slot(tmp_path):
    store = _store(tmp_path)
    project_a = store.add_project("projA", (1, 1, 1))
    project_b = store.add_project("projB", (2, 2, 2))
    tag_one = store.add_tag("one", (1, 1, 1))
    tag_two = store.add_tag("two", (2, 2, 2))
    tag_three = store.add_tag("three", (3, 3, 3))

    # Add in an order whose recency sort would NOT group by project/tag, so the
    # project-then-tag-slot ordering has to win on its own merits.
    store.add("alpha untagged")
    store.add("alpha tag two")
    store.add("beta untagged")
    store.add("alpha tag one")
    store.add("beta tag one")
    store.add("alpha tag three")

    def index_of(text):
        return [entry.text for entry in store.read_entries_sorted()].index(text)

    def tag(text, *tags):
        store.set_tags_at(index_of(text), [t.id for t in tags])

    def project(text, proj):
        store.set_project_at(index_of(text), proj.id)

    project("alpha untagged", project_a)
    project("alpha tag two", project_a)
    project("alpha tag one", project_a)
    project("alpha tag three", project_a)
    project("beta untagged", project_b)
    project("beta tag one", project_b)

    tag("alpha tag two", tag_two)
    tag("alpha tag one", tag_one)
    tag("alpha tag three", tag_three)
    tag("beta tag one", tag_one)

    # Project slot groups first (alpha=1 before beta=2); within a project the
    # tagged notes lead, ordered by their lowest tag slot, and the untagged
    # note sits last — recency must not scatter them.
    assert [entry.text for entry in store.read_entries_sorted()] == [
        "alpha tag one",
        "alpha tag two",
        "alpha tag three",
        "alpha untagged",
        "beta tag one",
        "beta untagged",
    ]


def test_priority_remains_primary_over_project_and_tag_slots(tmp_path):
    store = _store(tmp_path)
    project_a = store.add_project("projA", (1, 1, 1))
    project_b = store.add_project("projB", (2, 2, 2))
    tag_one = store.add_tag("one", (1, 1, 1))

    store.add("high in late project")
    store.add("low in early project")
    store.add("unprioritized early project tagged")

    def index_of(text):
        return [entry.text for entry in store.read_entries_sorted()].index(text)

    store.set_priority_at(index_of("high in late project"), "high")
    store.set_priority_at(index_of("low in early project"), "low")
    store.set_project_at(index_of("high in late project"), project_b.id)
    store.set_project_at(index_of("low in early project"), project_a.id)
    store.set_project_at(index_of("unprioritized early project tagged"), project_a.id)
    store.set_tags_at(index_of("unprioritized early project tagged"), [tag_one.id])

    # Priority bands dominate: the high-priority (late project) note leads all
    # others, and the low-priority (early project) note still outranks the
    # unprioritized one even though they share the earlier project slot.
    assert [entry.text for entry in store.read_entries_sorted()] == [
        "high in late project",
        "low in early project",
        "unprioritized early project tagged",
    ]


def test_undated_notes_group_by_project_not_recency(tmp_path):
    """Reproduce the bug where same-priority undated notes scatter by recency.

    Two projects share several medium-priority undated notes. Recency would
    interleave them by creation time; the project quick-assign slot has to
    group them within the priority band instead. This is the user-visible
    regression the project/tag sort fixes.
    """
    store = _store(tmp_path)
    project_a = store.add_project("projA", (1, 1, 1))
    project_b = store.add_project("projB", (2, 2, 2))

    # Interleave the projects by creation time so recency would scatter them.
    store.add("A1")
    store.add("B1")
    store.add("A2")
    store.add("B2")
    store.add("A3")

    def index_of(text):
        return [entry.text for entry in store.read_entries_sorted()].index(text)

    for text, proj in (("A1", project_a), ("A2", project_a), ("A3", project_a),
                       ("B1", project_b), ("B2", project_b)):
        store.set_project_at(index_of(text), proj.id)

    # All shares default priority; sort key is project_slot → recency, so all
    # projA notes group together ahead of projB despite their interleaved
    # creation times.
    assert [entry.text for entry in store.read_entries_sorted()] == [
        "A3",
        "A2",
        "A1",
        "B2",
        "B1",
    ]


def test_untagged_note_sorts_after_tagged_within_a_project(tmp_path):
    """A tagged note must sit above an untagged one in the same project."""
    store = _store(tmp_path)
    project = store.add_project("projA", (1, 1, 1))
    tag_late = store.add_tag("late", (1, 1, 1))  # slot 1
    tag_early = store.add_tag("early", (2, 2, 2))  # slot 2

    # Add the untagged note LAST so recency alone would put it first.
    store.add("untagged note")
    store.add("tagged early")
    store.add("tagged late")

    def index_of(text):
        return [entry.text for entry in store.read_entries_sorted()].index(text)

    store.set_project_at(index_of("untagged note"), project.id)
    store.set_project_at(index_of("tagged early"), project.id)
    store.set_project_at(index_of("tagged late"), project.id)

    store.set_tags_at(index_of("tagged early"), [tag_early.id])
    store.set_tags_at(index_of("tagged late"), [tag_late.id])

    # Tagged notes lead by their tag slot, untagged sits last.
    assert [entry.text for entry in store.read_entries_sorted()] == [
        "tagged late",
        "tagged early",
        "untagged note",
    ]



def test_due_notification_remains_pending_until_acknowledged(tmp_path):
    store = _store(tmp_path)
    store.add("due")
    store.update_deadline_at(0, "2029-01-01T12:00:00+00:00")
    now = datetime(2030, 1, 1, tzinfo=timezone.utc)

    due = store.read_due(now)

    assert [entry.text for entry in due] == ["due"]
    assert [entry.text for entry in store.read_due(now)] == ["due"]
    store.acknowledge_notification_at(0, now)
    assert store.read_due(now) == []
    store.toggle_notification_at(0)
    assert store.read_entries_sorted()[0].notify is False


def test_notification_listener_receives_disabled_removed_and_acknowledged_ids(tmp_path):
    store = _store(tmp_path)
    dismissed = []
    store.subscribe_notification_dismissed(dismissed.append)
    store.add("disabled")
    disabled_id = store.read_entries_sorted()[0].id
    store.toggle_notification_at(0)
    store.add("acknowledged")
    acknowledged_id = store.read_entries_sorted()[0].id
    store.acknowledge_notification_at(0)
    store.add("removed")
    removed_id = store.read_entries_sorted()[0].id
    store.remove_at(0)

    assert dismissed == [disabled_id, acknowledged_id, removed_id]


def test_legacy_files_migrate_losslessly_and_remain_untouched(tmp_path):
    current = tmp_path / "notes.txt"
    used = tmp_path / "used_notes.txt"
    current.write_text("first\n  keep surrounding text  \nlast\n", encoding="utf-8")
    used.write_text("used one\nused two\n", encoding="utf-8")
    path = tmp_path / "notes.json"

    store = NotesStore(
        path=path,
        collection="current_notes",
        legacy_current_path=current,
        legacy_used_path=used,
    )

    assert store.read_newest_first() == ["last", "keep surrounding text", "first"]
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert [note["text"] for note in document["current_notes"]] == [
        "first", "keep surrounding text", "last"
    ]
    assert [note["text"] for note in document["used_notes"]] == ["used one", "used two"]
    assert current.read_text(encoding="utf-8") == "first\n  keep surrounding text  \nlast\n"
    assert used.read_text(encoding="utf-8") == "used one\nused two\n"


def test_two_stores_share_one_json_without_overwriting_each_other(tmp_path):
    path = tmp_path / "notes.json"
    current = NotesStore(path=path, collection="current_notes")
    used = NotesStore(path=path, collection="used_notes", max_entries=200)

    current.add("active")
    used.add("history")

    assert current.read_newest_first() == ["active"]
    assert used.read_newest_first() == ["history"]


def test_invalid_json_is_never_overwritten_by_a_mutation(tmp_path):
    path = tmp_path / "notes.json"
    original = '{"version": 1, "current_notes": [broken}'
    path.write_text(original, encoding="utf-8")

    store = NotesStore(path=path, collection="current_notes")

    try:
        store.add("must not replace existing data")
    except ValueError:
        pass
    else:  # pragma: no cover - explicit data-safety assertion
        raise AssertionError("malformed JSON must reject mutations")
    assert path.read_text(encoding="utf-8") == original


def test_blank_and_whitespace_notes_are_rejected(tmp_path):
    store = _store(tmp_path)
    assert store.add("   ") is False
    assert store.add("") is False
    assert store.read_newest_first() == []


def test_multiline_input_is_flattened_to_one_line(tmp_path):
    store = _store(tmp_path)
    store.add("  line one\n line two \t tabbed ")
    assert store.read_newest_first() == ["line one line two tabbed"]


def test_update_text_at_can_preserve_multiline_note_text(tmp_path):
    store = _store(tmp_path)
    store.add("alpha")
    updated = store.update_text_at(0, "alpha\nbeta\n", multiline=True)
    assert updated is not None
    assert updated.text == "alpha\nbeta"


def test_remove_at_returns_and_deletes_by_newest_first_index(tmp_path):
    store = _store(tmp_path)
    store.add("a")  # oldest
    store.add("b")
    store.add("c")  # newest -> index 0
    removed = store.remove_at(1)  # "b"
    assert removed == "b"
    assert store.read_newest_first() == ["c", "a"]


def test_duplicate_at_appends_fresh_clone_preserving_metadata(tmp_path):
    store = _store(tmp_path)
    store.add("a")
    store.add("b")  # newest -> index 0
    clone = store.duplicate_at(0)
    assert clone is not None
    assert clone.text == "b"
    entries = store.read_entries_sorted()
    # The clone is a distinct note appended alongside the original: size grows by 1
    # and the "b" text now appears twice under two different stable ids.
    assert len(entries) == 3
    b_entries = [e for e in entries if e.text == "b"]
    assert len(b_entries) == 2
    assert len({e.id for e in b_entries}) == 2
    assert clone.id in {e.id for e in b_entries}


def test_duplicate_at_copies_daily_flag_but_resets_daily_done(tmp_path):
    store = _store(tmp_path)
    from datetime import datetime, timezone
    store.add("daily task", daily=True)
    target = store.read_entries_sorted()[0]
    store.mark_daily_done(target.id, True)
    assert store.read_entries_sorted()[0].is_daily_done() is True
    clone = store.duplicate_at(0)
    assert clone is not None
    assert clone.daily is True
    # A duplicated daily task starts the day undone.
    assert clone.daily_done_at is None
    assert clone.is_daily_done() is False


def test_duplicate_at_out_of_range_is_noop(tmp_path):
    store = _store(tmp_path)
    store.add("only")
    assert store.duplicate_at(5) is None
    assert store.duplicate_at(-1) is None
    assert store.read_newest_first() == ["only"]


def test_duplicate_at_places_clone_next_to_source_not_at_top(tmp_path):
    # The clone must sit immediately after the original in the display order
    # rather than floating to the top under the recency tie-break (the clone is
    # otherwise identical to its source, so a fresh created_at would sort newest).
    store = _store(tmp_path)
    store.add("alpha")
    store.add("beta")
    store.add("gamma")  # newest -> display index 0
    # Duplicate the oldest note ("gamma", display index 2): clone lands right
    # below it, not at the head of the list.
    store.duplicate_at(2)
    assert store.read_newest_first() == ["gamma", "beta", "alpha", "alpha"]
    # Duplicate the newest ("gamma" is now duplicated at index 0): the new clone
    # sits beside the original at the top instead of below it.
    store.duplicate_at(0)
    assert store.read_newest_first() == ["gamma", "gamma", "beta", "alpha", "alpha"]


def test_duplicate_at_stays_schema_valid_when_source_could_carry_blocked_link(tmp_path):
    # Guard the docstring contract: a duplicate must NOT copy ``blocked_on``
    # even for a note that is part of a chain, because the shared-store
    # validator rejects a non-None ``blocked_on`` outside ``blocked_notes`` and
    # duplicates are written back into a non-blocked collection. Carry it and
    # the document would raise ValueError on the next load.
    notes_path = tmp_path / "notes.json"
    store = NotesStore(path=notes_path, collection="current_notes")
    store.add("parent task")
    store.add("child task")
    entries = {e.text: e for e in store.read_entries_sorted()}
    assert chain_note_after(entries["child task"].id, entries["parent task"].id, notes_path=notes_path)
    blocked = NotesStore(path=notes_path, collection="blocked_notes")
    child = blocked.read_entries_sorted()[0]
    assert child.blocked_on is not None
    # Duplicate the blocked child (it is the only entry in blocked_notes, index 0).
    clone = blocked.duplicate_at(0)
    assert clone is not None
    assert clone.blocked_on is None
    # Reload the whole document from disk: must not raise, proving the clone
    # did not carry a forbidden ``blocked_on`` into a freshly written entry.
    reloaded = NotesStore(path=notes_path, collection="blocked_notes")
    reloaded_entries = reloaded.read_entries_sorted()
    assert len(reloaded_entries) == 2
    # Original link is preserved; the clone is unlinked and schema-valid.
    linked = [e for e in reloaded_entries if e.blocked_on is not None]
    unlinked = [e for e in reloaded_entries if e.blocked_on is None]
    assert len(linked) == 1 and linked[0].blocked_on == child.blocked_on
    assert len(unlinked) == 1 and unlinked[0].text == "child task"
def test_remove_at_out_of_range_is_noop(tmp_path):
    store = _store(tmp_path)
    store.add("only")
    assert store.remove_at(5) is None
    assert store.remove_at(-1) is None
    assert store.read_newest_first() == ["only"]


def test_move_at_to_preserves_metadata_and_stable_id(tmp_path):
    path = tmp_path / "notes.json"
    used = NotesStore(path=path, collection="used_notes")
    active = NotesStore(path=path, collection="current_notes")
    used.add(
        "recover me",
        deadline="2030-01-02T03:04:00+00:00",
        notify=False,
        priority="high",
    )
    original = used.read_entries_sorted()[0]

    moved = used.move_at_to(0, "current_notes")

    assert moved == original
    assert used.read_entries_sorted() == []
    assert active.read_entries_sorted() == [original]


def test_move_out_of_active_keeps_data_and_silences_bell(tmp_path):
    path = tmp_path / "notes.json"
    active = NotesStore(path=path, collection="current_notes")
    used = NotesStore(path=path, collection="used_notes")
    active.add(
        "archive me",
        deadline="2030-01-02T03:04:00+00:00",
        notify=True,
        priority="high",
    )
    original = active.read_entries_sorted()[0]

    active.move_at_to(0, "used_notes")

    archived = used.read_entries_sorted()[0]
    # Everything survives the move except the bell, which switches off so
    # archived notes never alarm.
    assert archived.id == original.id
    assert archived.text == original.text
    assert archived.created_at == original.created_at
    assert archived.deadline == original.deadline
    assert archived.priority == original.priority
    assert archived.notify is False
    assert archived.notified_at is None


def test_move_at_to_applies_target_cap(tmp_path):
    path = tmp_path / "notes.json"
    active = NotesStore(path=path, collection="current_notes")
    used = NotesStore(path=path, collection="used_notes", max_entries=2)
    used.add("a")
    used.add("b")
    active.add("c")

    active.move_at_to(0, "used_notes", target_cap=used.max_entries)

    # "a" (oldest) falls off once the moved note exceeds the cap.
    assert used.read_newest_first() == ["c", "b"]


def test_touch_at_bumps_entry_keeping_metadata(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="used_notes")
    store.add("old", priority="high", deadline="2030-01-02T03:04:00+00:00", notify=False)
    store.add("new")
    original = store.read_entries_sorted()[1]
    assert original.text == "old"

    bumped = store.touch_at(1)

    entries = store.read_entries_sorted()
    assert [entry.text for entry in entries] == ["old", "new"]
    assert bumped.id == original.id
    assert bumped.deadline == original.deadline
    assert bumped.priority == original.priority
    assert bumped.notify is False
    assert bumped.created_at != original.created_at
    assert store.touch_at(9) is None


def test_max_entries_drops_oldest(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="used_notes", max_entries=2)
    store.add("a")
    store.add("b")
    store.add("c")
    # "a" (oldest) is dropped once the cap is exceeded.
    assert store.read_newest_first() == ["c", "b"]


def test_dedupe_bumps_existing_note_to_top(tmp_path):
    store = _store(tmp_path)
    store.add("a")
    store.add("b")
    store.add("a", dedupe=True)
    # The earlier "a" is removed and re-added as the newest entry, no duplicate.
    assert store.read_newest_first() == ["a", "b"]


def test_mutations_notify_git_sync(tmp_path):
    class Sync:
        def __init__(self):
            self.messages = []

        def record_change(self, message):
            self.messages.append(message)
            return True

    sync = Sync()
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes", sync=sync)
    store.add("a")
    store.remove_at(0)

    assert sync.messages == ["Add note", "Remove note"]


def test_project_completion_counts_done_and_todo_under_project(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.ensure_exists()
    done = NotesStore(path=tmp_path / "notes.json", collection="done_notes", max_entries=200)
    alpha = store.add_project("alpha", (10, 20, 30))
    beta = store.add_project("beta", (40, 50, 60))
    # Two todo + one done under alpha, one todo + two done under beta.
    store.add("a-todo-1", project=alpha.id)
    store.add("a-todo-2", project=alpha.id)
    done.add("a-done", project=alpha.id)
    store.add("b-todo", project=beta.id)
    done.add("b-done-1", project=beta.id)
    done.add("b-done-2", project=beta.id)
    # An untagged note must not count toward any project.
    store.add("untagged")

    completion = store.project_completion()
    assert completion[alpha.id] == ProjectCompletion(
        project_id=alpha.id, name="alpha", color=(10, 20, 30),
        done=1, total=3,
    )
    assert completion[beta.id].done == 2
    assert completion[beta.id].total == 3
    # Percentages round to whole numbers.
    assert completion[alpha.id].percent == 33
    assert completion[beta.id].percent == 67


def test_project_completion_reports_zero_for_empty_project(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.ensure_exists()
    gamma = store.add_project("gamma", (1, 2, 3))
    completion = store.project_completion()
    assert completion[gamma.id].done == 0
    assert completion[gamma.id].total == 0
    assert completion[gamma.id].percent == 0
    assert completion[gamma.id].remaining == 0


def test_project_completion_counts_in_progress_under_project(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.ensure_exists()
    done = NotesStore(path=tmp_path / "notes.json", collection="done_notes", max_entries=200)
    alpha = store.add_project("alpha", (10, 20, 30))
    # One todo + one in-progress + one done under alpha.
    store.add("a-todo", project=alpha.id)
    done.add("a-done", project=alpha.id)
    # A task already promoted into in progress is still open work.
    in_progress = NotesStore(path=tmp_path / "notes.json", collection="in_progress_notes")
    in_progress.add("a-in-progress", project=alpha.id)

    completion = store.project_completion()
    # The promoted task must still count as pending, not vanish from the total.
    assert completion[alpha.id] == ProjectCompletion(
        project_id=alpha.id, name="alpha", color=(10, 20, 30),
        done=1, total=3,
    )
    assert completion[alpha.id].percent == 33
    assert completion[alpha.id].remaining == 2


def test_project_completion_full_project_is_one_hundred_percent(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.ensure_exists()
    done = NotesStore(path=tmp_path / "notes.json", collection="done_notes", max_entries=200)
    alpha = store.add_project("alpha", (10, 20, 30))
    done.add("a-done", project=alpha.id)
    completion = store.project_completion()
    assert completion[alpha.id].done == 1
    assert completion[alpha.id].total == 1
    assert completion[alpha.id].percent == 100
    assert completion[alpha.id].remaining == 0


def test_project_completion_counts_blocked_under_project(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.ensure_exists()
    done = NotesStore(path=tmp_path / "notes.json", collection="done_notes", max_entries=200)
    blocked = NotesStore(path=tmp_path / "notes.json", collection="blocked_notes")
    alpha = store.add_project("alpha", (10, 20, 30))
    store.add("a-todo", project=alpha.id)
    done.add("a-done", project=alpha.id)
    blocked.add("a-blocked", project=alpha.id)

    completion = store.project_completion()
    assert completion[alpha.id] == ProjectCompletion(
        project_id=alpha.id, name="alpha", color=(10, 20, 30),
        done=1, total=3,
    )
    assert completion[alpha.id].percent == 33
    assert completion[alpha.id].remaining == 2


def test_project_completion_invariant_across_blocked_toggle(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.ensure_exists()
    done = NotesStore(path=tmp_path / "notes.json", collection="done_notes", max_entries=200)
    blocked = NotesStore(path=tmp_path / "notes.json", collection="blocked_notes")
    alpha = store.add_project("alpha", (10, 20, 30))
    store.add("a-todo", project=alpha.id)
    done.add("a-done", project=alpha.id)

    before = store.project_completion()[alpha.id]
    store.move_at_to(0, "blocked_notes")
    after_block = store.project_completion()[alpha.id]
    blocked.move_at_to(0, "current_notes")
    after_unblock = store.project_completion()[alpha.id]

    assert after_block == before
    assert after_unblock == before
    assert before.done == 1
    assert before.total == 2
    assert before.percent == 50


def test_project_vibe_flag_toggles_and_persists(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.ensure_exists()
    project = store.add_project("skin", (10, 20, 30))
    assert project is not None
    assert project.vibe is False

    updated = store.set_project_vibe(project.id, True)
    assert updated is not None
    assert updated.vibe is True
    reloaded = store.read_projects()[0]
    assert reloaded.vibe is True
    # The flag is serialized as the additive "vibe" key, not a hardcoded default.
    raw = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    assert raw["projects"][0].get("vibe") is True

    cleared = store.set_project_vibe(project.id, False)
    assert cleared is not None
    assert cleared.vibe is False
    assert store.read_projects()[0].vibe is False
    reloaded_raw = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    assert "vibe" not in reloaded_raw["projects"][0]


def test_project_vibe_is_preserved_by_sibling_field_writes(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.ensure_exists()
    project = store.add_project("skin", (10, 20, 30))
    store.set_project_vibe(project.id, True)

    # Renaming / recoloring / tagging a repo must keep the vibe flag intact.
    store.update_project(project.id, name="Skin", color=(1, 2, 3))
    store.set_project_path(project.id, str(tmp_path / "repo"))
    store.set_project_hidden(project.id, True)
    store.set_project_workspace(project.id, 3)

    reloaded = store.read_projects()[0]
    assert reloaded.vibe is True
    assert reloaded.name == "Skin"
    assert reloaded.path == str(tmp_path / "repo")
    assert reloaded.hidden is True
    assert reloaded.workspace == 3


def test_project_vibe_is_additive_for_legacy_documents(tmp_path):
    # A document produced by an older checkout (no vibe key on any project)
    # must load without error and default the flag to False for forward
    # compatibility. We build a valid document by writing a project through the
    # store (which never sets vibe) and confirming read-back yields False.
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.ensure_exists()
    legacy = store.add_project("legacy", (1, 2, 3))
    assert legacy is not None
    assert legacy.vibe is False

    # The on-disk record has no "vibe" key (additive flag), so a sibling
    # worktree that does not know the flag still loads it cleanly as False.
    raw = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    assert "vibe" not in raw["projects"][0]
    reread = store.read_projects()[0]
    assert reread.vibe is False


# -- Event date / events / scheduled tasks -----------------------------------


def test_add_persists_event_date(tmp_path):
    store = _store(tmp_path)
    store.add("dentist", event_date="2030-03-15T08:00:00+00:00")
    entry = store.read_entries_sorted()[0]
    assert entry.event_date is not None
    assert entry.event_date.startswith("2030-03-15T08:00")
    assert entry.is_event() is True
    assert entry.notify_before is None


def test_event_date_preserves_time_of_day(tmp_path):
    store = _store(tmp_path)
    store.add("late entry", event_date="2030-06-20T23:59:00+00:00")
    entry = store.read_entries_sorted()[0]
    utc = entry.event_date_datetime().astimezone(timezone.utc)
    assert utc.hour == 23
    assert utc.minute == 59


def test_update_event_date_at_sets_and_clears(tmp_path):
    store = _store(tmp_path)
    store.add("meeting")
    store.update_event_date_at(0, "2030-04-10T10:00:00+00:00")
    assert store.read_entries_sorted()[0].event_date is not None
    store.update_event_date_at(0, None)
    assert store.read_entries_sorted()[0].event_date is None


def test_event_cannot_gain_deadline_via_store_updates(tmp_path):
    store = _store(tmp_path)
    store.add("party", event_date="2030-01-01T00:00:00+00:00")
    store.update_deadline_at(0, "2030-02-01T17:00:00+00:00")
    entry = store.read_entries_sorted()[0]
    assert entry.is_event() is True
    assert entry.deadline is None


def test_event_cannot_retain_deadline_via_metadata_update(tmp_path):
    store = _store(tmp_path)
    store.add("party", event_date="2030-01-01T00:00:00+00:00")
    updated = store.update_text_and_metadata_at(
        0,
        "party",
        deadline="2030-02-01T17:00:00+00:00",
        event_date="2030-01-01T00:00:00+00:00",
        notify=True,
        priority=None,
    )
    assert updated is not None
    assert updated.deadline is None


def test_version_nine_json_migrates_to_ten_strips_event_deadlines(tmp_path):
    path = tmp_path / "notes.json"
    path.write_text(
        json.dumps(
            {
                "version": 9,
                "current_notes": [
                    {
                        "id": "abc",
                        "text": "dated task",
                        "created_at": "2026-01-01T00:00:00+00:00",
                        "deadline": "2030-02-01T17:00:00+00:00",
                        "notify": True,
                        "notified_at": None,
                        "priority": None,
                        "project": None,
                        "event_date": "2030-01-01T00:00+00:00",
                        "daily": False,
                        "daily_done_at": None,
                        "tags": [],
                    }
                ],
                "in_progress_notes": [],
                "used_notes": [],
                "done_notes": [],
                "projects": [],
                "tags": [],
            }
        ),
        encoding="utf-8",
    )
    store = NotesStore(path=path, collection="current_notes")
    entry = store.read_entries_sorted()[0]
    assert entry.deadline is None
    assert entry.notify_before is None
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert document["current_notes"][0]["notify_before"] is None
    assert document["current_notes"][0]["deadline"] is None


def test_read_due_uses_event_notify_before_offset(tmp_path):
    store = _store(tmp_path)
    store.add("concert", event_date="2030-06-01T00:00:00+00:00")
    store.update_notify_before_at(0, "01:00:00")
    event = store.read_entries_sorted()[0].event_date_datetime().astimezone(timezone.utc)
    offset = timedelta(hours=1)
    before = event - offset - timedelta(seconds=1)
    at = event - offset
    after = event - offset + timedelta(seconds=1)
    assert store.read_due(before) == []
    assert [entry.text for entry in store.read_due(at)] == ["concert"]
    assert [entry.text for entry in store.read_due(after)] == ["concert"]


def test_update_notify_before_arms_the_bell(tmp_path):
    store = _store(tmp_path)
    store.add("concert", event_date="2030-06-01T00:00:00+00:00", notify=False)
    updated = store.update_notify_before_at(0, "01:00:00")
    assert updated.notify is True
    event = store.read_entries_sorted()[0].event_date_datetime().astimezone(timezone.utc)
    assert [entry.text for entry in store.read_due(event)] == ["concert"]


def test_clearing_notify_before_keeps_the_bell_state(tmp_path):
    store = _store(tmp_path)
    store.add("concert", event_date="2030-06-01T00:00:00+00:00", notify=False)
    store.update_notify_before_at(0, None)
    assert store.read_entries_sorted()[0].notify is False


def test_read_events_returns_dated_notes_soonest_first(tmp_path):
    store = _store(tmp_path)
    store.add("undated note")
    store.add("later event", event_date="2030-12-01T00:00:00+00:00")
    store.add("earlier event", event_date="2030-01-01T00:00:00+00:00")
    events = store.read_events()
    assert [e.text for e in events] == ["earlier event", "later event"]
    assert "undated note" not in [e.text for e in events]


def test_version_seven_json_migrates_to_eight_with_event_date(tmp_path):
    path = tmp_path / "notes.json"
    path.write_text(
        json.dumps(
            {
                "version": 7,
                "current_notes": [
                    {
                        "id": "abc",
                        "text": "old event",
                        "created_at": "2026-01-01T00:00:00+00:00",
                        "deadline": None,
                        "notify": True,
                        "notified_at": None,
                        "priority": None,
                        "project": None,
                        "tags": [],
                        "daily": False,
                        "daily_done_at": None,
                    }
                ],
                "used_notes": [],
                "done_notes": [],
                "projects": [],
                "tags": [],
            }
        ),
        encoding="utf-8",
    )
    store = NotesStore(path=path, collection="current_notes")
    entry = store.read_entries_sorted()[0]
    assert entry.event_date is None
    assert entry.tags == []
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert "event_date" in document["current_notes"][0]
    assert "notify_before" in document["current_notes"][0]
    assert document["tags"] == []


def test_version_five_json_migrates_through_to_eight(tmp_path):
    path = tmp_path / "notes.json"
    path.write_text(
        json.dumps(
            {
                "version": 5,
                "current_notes": [
                    {
                        "id": "abc",
                        "text": "legacy note",
                        "created_at": "2026-01-01T00:00:00+00:00",
                        "deadline": None,
                        "notify": True,
                        "notified_at": None,
                        "priority": None,
                        "project": None,
                    }
                ],
                "used_notes": [],
                "done_notes": [],
                "projects": [],
            }
        ),
        encoding="utf-8",
    )
    store = NotesStore(path=path, collection="current_notes")
    entry = store.read_entries_sorted()[0]
    assert entry.event_date is None
    assert entry.daily is False
    assert entry.tags == []
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert "event_date" in document["current_notes"][0]
    assert "notify_before" in document["current_notes"][0]
    assert "daily" in document["current_notes"][0]
    assert "tags" in document["current_notes"][0]


def test_events_sort_after_deadlines_before_undated(tmp_path):
    # Within one priority band (here: unprioritized) a deadline leads, then an
    # event by its date, then a plain undated note. Master keeps priority as the
    # primary sort group, so this fixes all three notes to the same band.
    store = _store(tmp_path)
    store.add("undated")
    store.add("event", event_date="2030-06-01T00:00:00+00:00")
    store.add("deadline", deadline="2030-03-01T12:00:00+00:00")
    entries = store.read_entries_sorted()
    assert entries[0].text == "deadline"
    assert entries[1].text == "event"
    assert entries[2].text == "undated"


def _seed_active(path, texts_with_created):
    """Write a v8 current_notes document with controlled creation timestamps."""
    notes = [
        {
            "id": f"{i:032d}",
            "text": text,
            "created_at": created,
            "deadline": None,
            "notify": True,
            "notified_at": None,
            "priority": None,
            "project": None,
            "event_date": None,
            "notify_before": None,
            "daily": False,
            "daily_done_at": None,
            "tags": [],
        }
        for i, (text, created) in enumerate(texts_with_created)
    ]
    document = {
        "version": 9,
        "current_notes": notes,
        "used_notes": [],
        "done_notes": [],
        "projects": [],
        "tags": [],
    }
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")


def test_done_notes_show_most_recently_removed_first(tmp_path):
    # The done menu must show the most recently marked-done task at the top,
    # independent of each note's original creation time. Marking a long-standing
    # task done last must lift it above tasks finished earlier, so position is
    # governed only by when the note was *removed* into done, not by its age.
    path = tmp_path / "notes.json"
    _seed_active(
        path,
        [
            ("A old task", "2026-01-01T10:00:00+00:00"),
            ("B mid task", "2026-02-01T10:00:00+00:00"),
            ("C new task", "2026-06-01T10:00:00+00:00"),
        ],
    )
    active = NotesStore(path=path, collection="current_notes")
    done = NotesStore(path=path, collection="done_notes", max_entries=200)

    # Mark C (newest) done first, then A (oldest), then B (most recent).
    c_index = [i for i, e in enumerate(active.read_entries_sorted()) if e.text == "C new task"][0]
    active.move_at_to(c_index, "done_notes", target_cap=done.max_entries)
    a_index = [i for i, e in enumerate(active.read_entries_sorted()) if e.text == "A old task"][0]
    active.move_at_to(a_index, "done_notes", target_cap=done.max_entries)
    b_index = [i for i, e in enumerate(active.read_entries_sorted()) if e.text == "B mid task"][0]
    active.move_at_to(b_index, "done_notes", target_cap=done.max_entries)

    # The most recently removed note (B) leads; creation-date order (A, B, C)
    # must not override the moment each was added to the done menu.
    assert done.read_newest_first() == ["B mid task", "A old task", "C new task"]


def test_done_notes_newest_first_order_survives_reload(tmp_path):
    # The newest-first ordering is a property of how the done menu is read from
    # the persisted list, so a freshly-constructed store must read it identically
    # (most recently *removed* note at the top).
    path = tmp_path / "notes.json"
    _seed_active(
        path,
        [
            ("first added", "2026-01-01T10:00:00+00:00"),
            ("second added", "2026-05-01T10:00:00+00:00"),
        ],
    )
    active = NotesStore(path=path, collection="current_notes")
    done = NotesStore(path=path, collection="done_notes", max_entries=200)

    # Mark "first added" done first, then "second added" most recently.
    first_idx = [i for i, e in enumerate(active.read_entries_sorted()) if e.text == "first added"][0]
    active.move_at_to(first_idx, "done_notes", target_cap=done.max_entries)
    second_idx = [i for i, e in enumerate(active.read_entries_sorted()) if e.text == "second added"][0]
    active.move_at_to(second_idx, "done_notes", target_cap=done.max_entries)

    reloaded = NotesStore(path=path, collection="done_notes")
    # The most recently removed note ("second added") leads after reload.
    assert reloaded.read_newest_first() == ["second added", "first added"]


def test_done_notes_entry_at_index_matches_newest_first_order(tmp_path):
    # Editing / recovering a done note uses _entry_at, which must resolve an
    # index against the same newest-first order that read_entries_sorted shows.
    path = tmp_path / "notes.json"
    _seed_active(
        path,
        [
            ("x", "2026-01-01T10:00:00+00:00"),
            ("y", "2026-05-01T10:00:00+00:00"),
        ],
    )
    active = NotesStore(path=path, collection="current_notes")
    done = NotesStore(path=path, collection="done_notes", max_entries=200)

    # Mark x done first, then y most recently (so y is at the top of the menu).
    x_idx = [i for i, e in enumerate(active.read_entries_sorted()) if e.text == "x"][0]
    active.move_at_to(x_idx, "done_notes", target_cap=done.max_entries)
    y_idx = [i for i, e in enumerate(active.read_entries_sorted()) if e.text == "y"][0]
    active.move_at_to(y_idx, "done_notes", target_cap=done.max_entries)

    entries = done.read_entries_sorted()
    # The in-memory index of each entry lines up with the displayed order.
    assert done._entry_at(done._read_document(), 0).id == entries[0].id
    assert done._entry_at(done._read_document(), 1).id == entries[1].id
    # Most recently removed ('y') leads; a creation-date sort would put 'x' first.
    assert entries[0].text == "y"
    assert entries[1].text == "x"


def test_move_between_todo_in_progress_and_done_preserves_metadata(tmp_path):
    path = tmp_path / "notes.json"
    todo = NotesStore(path=path, collection="current_notes")
    in_progress = NotesStore(path=path, collection="in_progress_notes")
    done = NotesStore(path=path, collection="done_notes", max_entries=50)
    project = todo.add_project("work", (10, 20, 30))
    assert project is not None
    todo.add(
        "ship feature",
        deadline="2030-06-01T12:00:00+00:00",
        priority="high",
        project=project.id,
        notify=True,
    )
    original = todo.read_entries_sorted()[0]

    promoted = todo.move_at_to(0, "in_progress_notes")
    assert promoted is not None
    assert promoted.id == original.id
    assert promoted.priority == "high"
    assert promoted.deadline == original.deadline
    assert promoted.project == project.id
    assert promoted.notify is True

    moved = in_progress.move_at_to(0, "done_notes", target_cap=done.max_entries)
    assert moved is not None
    stored = done.read_entries_sorted()[0]
    assert stored.priority == "high"
    assert stored.project == project.id
    assert stored.deadline == original.deadline
    assert stored.notify is False

    demoted = in_progress.add("retry", priority="low")
    assert demoted is True
    back = in_progress.move_at_to(0, "current_notes")
    assert back is not None
    assert back.text == "retry"
    assert back.priority == "low"


def test_version_eight_json_migrates_in_progress_collection(tmp_path):
    path = tmp_path / "notes.json"
    note = {
        "id": "n1",
        "text": "todo",
        "created_at": "2030-01-01T00:00:00+00:00",
        "deadline": None,
        "notify": True,
        "notified_at": None,
        "priority": "medium",
        "project": None,
        "event_date": None,
        "daily": False,
        "daily_done_at": None,
        "tags": [],
    }
    path.write_text(
        json.dumps(
            {
                "version": 8,
                "current_notes": [note],
                "used_notes": [],
                "done_notes": [],
                "projects": [],
                "tags": [],
            }
        ),
        encoding="utf-8",
    )
    store = NotesStore(path=path, collection="current_notes")
    store.ensure_exists()
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert document["in_progress_notes"] == []
    assert document["current_notes"][0]["priority"] == "medium"


def test_version_ten_json_migrates_with_empty_groups(tmp_path):
    path = tmp_path / "notes.json"
    path.write_text(
        json.dumps(
            {
                "version": 10,
                "current_notes": [],
                "in_progress_notes": [],
                "used_notes": [],
                "done_notes": [],
                "projects": [],
                "tags": [],
            }
        ),
        encoding="utf-8",
    )
    store = NotesStore(path=path, collection="current_notes")
    store.ensure_exists()
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert document["groups"] == []


def test_group_crud_and_membership(tmp_path):
    store = _store(tmp_path)
    pa = store.add_project("alpha", (1, 2, 3))
    pb = store.add_project("beta", (4, 5, 6))
    assert pa is not None and pb is not None

    group = store.add_group("work")
    assert group is not None
    assert group.name == "work"
    assert group.project_ids == []

    updated = store.toggle_group_project(group.id, pa.id)
    assert updated is not None
    assert updated.project_ids == [pa.id]

    renamed = store.update_group(group.id, name="focus")
    assert renamed is not None
    assert renamed.name == "focus"
    assert renamed.project_ids == [pa.id]

    groups = store.read_groups()
    assert len(groups) == 1
    assert groups[0].id == group.id
    assert groups[0].project_ids == [pa.id]

    assert store.remove_group(group.id) is True
    assert store.read_groups() == []


def test_group_filter_predicate_keeps_matching_project_notes(tmp_path):
    store = _store(tmp_path)
    pa = store.add_project("alpha", (1, 2, 3))
    pb = store.add_project("beta", (4, 5, 6))
    assert pa is not None and pb is not None

    group = store.add_group("alpha-only")
    assert group is not None
    store.toggle_group_project(group.id, pa.id)

    store.add("note-a", project=pa.id)
    store.add("note-b", project=pb.id)
    store.add("note-u")

    groups = store.read_groups()
    assert len(groups) == 1
    assert groups[0].project_ids == [pa.id]

    allowed = {pa.id}
    visible = [
        entry
        for entry in store.read_entries_sorted()
        if entry.project is not None and entry.project in allowed
    ]
    assert [entry.text for entry in visible] == ["note-a"]


def test_format_in_progress_notification_body_trims_and_handles_blank():
    assert format_in_progress_notification_body("  ship it  ") == "ship it"
    assert format_in_progress_notification_body("   ") == "(empty)"


def test_wrap_corner_notification_text_breaks_long_lines_for_yellow_toast():
    from src.notes.workflow_notifier import (
        CORNER_NOTIFICATION_MAX_LINE_CHARS,
        wrap_corner_notification_text,
    )

    wrapped = wrap_corner_notification_text(" ".join(["ship"] * 25))
    assert len(wrapped.splitlines()) > 1
    assert all(
        len(line) <= CORNER_NOTIFICATION_MAX_LINE_CHARS for line in wrapped.splitlines()
    )


def _stored_note(tmp_path, text):
    """Persist one note and return its stored :class:`NoteEntry`.

    ``format_done_notification_body`` renders a whole note (title, text and
    metadata lines), so its tests need a real entry rather than bare text.

    Args:
        tmp_path: Per-test directory holding the notes document.
        text: Note text to store.

    Returns:
        The stored note entry.
    """
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.add(text)
    return next(entry for entry in store.read_entries_sorted() if entry.text == text)


def test_format_done_notification_body_includes_default_width_gauge_when_tagged(
    tmp_path,
):
    completion = ProjectCompletion(
        project_id="p1",
        name="Alpha",
        color=(10, 20, 30),
        done=2,
        total=5,
    )
    body = format_done_notification_body(_stored_note(tmp_path, "finish docs"), completion)
    gauge = format_progress_bar(completion.percent)
    assert len(gauge) == 8
    assert set(gauge) <= {"█", "░"}
    assert "finish docs" in body
    assert f"{gauge} {completion.percent}% {completion.done}/{completion.total}" in body


def test_format_done_notification_body_omits_gauge_when_untagged(tmp_path):
    body = format_done_notification_body(_stored_note(tmp_path, "solo task"), None)
    assert "solo task" in body
    assert "█" not in body
    assert "░" not in body


def test_chain_note_after_moves_child_into_blocked_with_link(tmp_path):
    path = tmp_path / "notes.json"
    todo = NotesStore(path=path, collection="current_notes")
    todo.add("parent task")
    todo.add("child task")
    parent = next(e for e in todo.read_entries_sorted() if e.text == "parent task")
    child = next(e for e in todo.read_entries_sorted() if e.text == "child task")

    assert chain_note_after(child.id, parent.id, notes_path=path) is True

    blocked = NotesStore(path=path, collection="blocked_notes")
    stored = blocked.read_entries_sorted()[0]
    assert stored.id == child.id
    assert stored.blocked_on == parent.id
    # The child left the todo list; the parent stays put and carries no link.
    assert [e.text for e in todo.read_entries_sorted()] == ["parent task"]
    assert todo.read_entries_sorted()[0].blocked_on is None


def test_chained_schedule_stays_frozen_until_parent_is_released(tmp_path):
    path = tmp_path / "notes.json"
    todo = NotesStore(path=path, collection="current_notes")
    todo.add("parent")
    todo.add("child", schedule_duration="00:00:01")
    entries = {entry.text: entry for entry in todo.read_entries_sorted()}

    assert chain_note_after(entries["child"].id, entries["parent"].id, notes_path=path)
    blocked = NotesStore(path=path, collection="blocked_notes").read_entries_sorted()[0]
    assert blocked.schedule_started_at is None
    assert blocked.schedule_due_at() is None

    parent_index = next(i for i, entry in enumerate(todo.read_entries_sorted()) if entry.id == entries["parent"].id)
    todo.move_at_to(parent_index, "done_notes")
    released = next(entry for entry in todo.read_entries_sorted() if entry.text == "child")
    assert released.schedule_started_at is not None
    assert released.schedule_due_at() is not None


def test_schedule_is_cleared_when_a_move_consumes_it(tmp_path):
    store = _store(tmp_path)
    store.add("scheduled", schedule_duration="00:00:01")

    moved = store.move_at_to(0, "in_progress_notes", clear_schedule=True)

    assert moved is not None
    assert moved.schedule_duration is None
    assert moved.schedule_started_at is None


def test_clear_schedule_at_nulls_fields_in_place(tmp_path):
    store = _store(tmp_path)
    store.add("scheduled", schedule_duration="00:00:01")

    cleared = store.clear_schedule_at(0)

    assert cleared is not None
    assert cleared.schedule_duration is None
    assert cleared.schedule_started_at is None
    assert cleared.text == "scheduled"
    persisted = store.read_entries_sorted()[0]
    assert persisted.schedule_duration is None
    assert persisted.schedule_started_at is None


def test_chain_note_after_rejects_self_missing_and_cycles(tmp_path):
    path = tmp_path / "notes.json"
    todo = NotesStore(path=path, collection="current_notes")
    todo.add("parent task")
    todo.add("child task")
    parent = next(e for e in todo.read_entries_sorted() if e.text == "parent task")
    child = next(e for e in todo.read_entries_sorted() if e.text == "child task")

    assert chain_note_after(child.id, child.id, notes_path=path) is False
    assert chain_note_after("missing", parent.id, notes_path=path) is False
    assert chain_note_after(child.id, "missing", notes_path=path) is False
    assert chain_note_after(child.id, parent.id, notes_path=path) is True
    # Chaining the parent under its own (transitive) dependent is a cycle.
    assert chain_note_after(parent.id, child.id, notes_path=path) is False
    # Nothing changed: the parent is still an unchained todo note.
    assert [e.text for e in todo.read_entries_sorted()] == ["parent task"]


def test_chain_note_after_allows_multi_level_chains_onto_blocked_parents(tmp_path):
    path = tmp_path / "notes.json"
    todo = NotesStore(path=path, collection="current_notes")
    todo.add("a root")
    todo.add("b middle")
    todo.add("c leaf")
    entries = {e.text: e for e in todo.read_entries_sorted()}

    assert chain_note_after(entries["b middle"].id, entries["a root"].id, notes_path=path) is True
    # b now lives in blocked_notes, yet it must still accept dependents.
    assert chain_note_after(entries["c leaf"].id, entries["b middle"].id, notes_path=path) is True

    blocked = {e.text: e for e in NotesStore(path=path, collection="blocked_notes").read_entries_sorted()}
    assert blocked["b middle"].blocked_on == entries["a root"].id
    assert blocked["c leaf"].blocked_on == entries["b middle"].id


def test_marking_parent_done_releases_only_direct_children(tmp_path):
    path = tmp_path / "notes.json"
    todo = NotesStore(path=path, collection="current_notes")
    todo.add("a root")
    todo.add("b middle")
    todo.add("c leaf")
    entries = {e.text: e for e in todo.read_entries_sorted()}
    assert chain_note_after(entries["b middle"].id, entries["a root"].id, notes_path=path) is True
    assert chain_note_after(entries["c leaf"].id, entries["b middle"].id, notes_path=path) is True

    a_index = next(
        i for i, e in enumerate(todo.read_entries_sorted()) if e.text == "a root"
    )
    todo.move_at_to(a_index, "done_notes")

    # b is freed back into the todo list with its link cleared…
    freed = {e.text: e for e in todo.read_entries_sorted()}
    assert "b middle" in freed
    assert freed["b middle"].blocked_on is None
    # …while the grandchild stays chained to b.
    blocked = NotesStore(path=path, collection="blocked_notes").read_entries_sorted()
    assert [e.text for e in blocked] == ["c leaf"]
    assert blocked[0].blocked_on == entries["b middle"].id


def test_deleting_parent_releases_chained_children(tmp_path):
    path = tmp_path / "notes.json"
    todo = NotesStore(path=path, collection="current_notes")
    todo.add("parent task")
    todo.add("child task")
    parent = next(e for e in todo.read_entries_sorted() if e.text == "parent task")
    child = next(e for e in todo.read_entries_sorted() if e.text == "child task")
    assert chain_note_after(child.id, parent.id, notes_path=path) is True

    parent_index = next(
        i for i, e in enumerate(todo.read_entries_sorted()) if e.text == "parent task"
    )
    assert todo.remove_at(parent_index) == "parent task"

    freed = todo.read_entries_sorted()
    assert [e.text for e in freed] == ["child task"]
    assert freed[0].blocked_on is None
    assert NotesStore(path=path, collection="blocked_notes").read_entries_sorted() == []


def test_moving_chained_note_out_of_blocked_clears_link(tmp_path):
    path = tmp_path / "notes.json"
    todo = NotesStore(path=path, collection="current_notes")
    todo.add("parent task")
    todo.add("child task")
    parent = next(e for e in todo.read_entries_sorted() if e.text == "parent task")
    child = next(e for e in todo.read_entries_sorted() if e.text == "child task")
    assert chain_note_after(child.id, parent.id, notes_path=path) is True

    blocked = NotesStore(path=path, collection="blocked_notes")
    blocked.move_at_to(0, "current_notes")

    unchained = next(e for e in todo.read_entries_sorted() if e.text == "child task")
    assert unchained.blocked_on is None
    # Completing the old parent later must not resurrect or move anything.
    parent_index = next(
        i for i, e in enumerate(todo.read_entries_sorted()) if e.text == "parent task"
    )
    todo.move_at_to(parent_index, "done_notes")
    assert [e.text for e in todo.read_entries_sorted()] == ["child task"]


def test_version_fifteen_json_migrates_to_sixteen_with_blocked_on(tmp_path):
    path = tmp_path / "notes.json"
    note = {
        "id": "n1",
        "text": "todo",
        "created_at": "2030-01-01T00:00:00+00:00",
        "deadline": None,
        "notify": True,
        "notified_at": None,
        "priority": None,
        "project": None,
        "event_date": None,
        "notify_before": None,
        "daily": False,
        "daily_done_at": None,
        "tags": [],
        "agent_harness": None,
        "agent_model": None,
        "agent_effort": None,
    }
    path.write_text(
        json.dumps(
            {
                "version": 15,
                "current_notes": [note],
                "in_progress_notes": [],
                "blocked_notes": [],
                "used_notes": [],
                "done_notes": [],
                "projects": [],
                "tags": [],
                "groups": [],
                "browse_filters": BrowseFilterState.empty_dict(),
            }
        ),
        encoding="utf-8",
    )
    store = NotesStore(path=path, collection="current_notes")
    assert store.read_entries_sorted()[0].blocked_on is None
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert document["current_notes"][0]["blocked_on"] is None


def test_browse_filter_none_preserved_through_prune_and_read(tmp_path):
    store = _store(tmp_path)
    project = store.add_project("alpha", (1, 2, 3))
    tag = store.add_tag("ship", (4, 5, 6))
    group = store.add_group("alpha")
    assert project is not None and tag is not None and group is not None
    store.write_browse_filters(
        BrowseFilterState(
            projects=[project.id, FILTER_NONE],
            groups=[group.id, FILTER_NONE],
            tags=[tag.id, FILTER_NONE],
        )
    )
    reloaded = store.read_browse_filters()
    assert FILTER_NONE in reloaded.projects
    assert FILTER_NONE in reloaded.groups
    assert FILTER_NONE in reloaded.tags


def test_browse_filter_none_not_pruned_when_entity_deleted(tmp_path):
    store = _store(tmp_path)
    project = store.add_project("alpha", (1, 2, 3))
    tag = store.add_tag("ship", (4, 5, 6))
    group = store.add_group("alpha")
    assert project and tag and group
    # Combine each real id with the FILTER_NONE sentinel and a stale ghost id.
    store.write_browse_filters(
        BrowseFilterState(
            projects=[project.id, "ghost-project", FILTER_NONE],
            groups=[group.id, "ghost-group", FILTER_NONE],
            tags=[tag.id, "ghost-tag", FILTER_NONE],
        )
    )
    assert store.remove_tag(tag.id) is True
    assert store.remove_group(group.id) is True
    reloaded = store.read_browse_filters()
    # Stale ghost ids are pruned; the removed real ids are dropped; the FILTER_NONE
    # sentinel is preserved in every dimension.
    assert reloaded.projects == [project.id, FILTER_NONE]
    assert reloaded.groups == [FILTER_NONE]
    assert reloaded.tags == [FILTER_NONE]


def test_browse_filter_none_passes_validation(tmp_path):
    store = _store(tmp_path)
    store.add_project("alpha", (1, 2, 3))
    store.add_tag("ship", (4, 5, 6))
    store.add_group("alpha")
    path = store.path
    document = json.loads(path.read_text(encoding="utf-8"))
    document["browse_filters"] = {
        "projects": [FILTER_NONE],
        "groups": [FILTER_NONE],
        "tags": [FILTER_NONE],
        "harness": [],
        "model": [],
        "effort": [],
    }
    path.write_text(json.dumps(document), encoding="utf-8")
    # Re-opening must not raise on the FILTER_NONE sentinels.
    store2 = NotesStore(path=path, collection="current_notes")
    reloaded = store2.read_browse_filters()
    assert FILTER_NONE in reloaded.projects
    assert FILTER_NONE in reloaded.tags
    assert FILTER_NONE in reloaded.groups


def test_version_eighteen_json_migrates_to_nineteen_with_scheduled_collection(tmp_path):
    """A v18 document gains an empty ``scheduled_notes`` list and keeps its notes."""
    path = tmp_path / "notes.json"
    seed = NotesStore(path=path, collection="current_notes")
    seed.add("keep me", schedule_duration="01:00:00")
    document = json.loads(path.read_text(encoding="utf-8"))
    document["version"] = 18
    document.pop("scheduled_notes", None)
    path.write_text(json.dumps(document), encoding="utf-8")

    store = NotesStore(path=path, collection="current_notes")
    assert store.read_newest_first() == ["keep me"]
    migrated = json.loads(path.read_text(encoding="utf-8"))
    assert migrated["version"] == 23
    assert migrated["scheduled_notes"] == []
    assert migrated["current_notes"][0]["text"] == "keep me"
    assert migrated["current_notes"][0]["schedule_duration"] == "01:00:00"


def test_scheduled_collection_round_trips_through_move(tmp_path):
    """Notes move into and out of ``scheduled_notes`` with their timer intact."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("timed", schedule_duration="00:30:00")
    scheduled = NotesStore(path=path, collection="scheduled_notes")
    assert scheduled.read_entries_sorted() == []

    moved = store.move_at_to(0, "scheduled_notes")

    assert moved is not None and moved.schedule_duration == "00:30:00"
    assert store.read_entries_sorted() == []
    assert scheduled.read_entries_sorted()[0].text == "timed"
    back = scheduled.move_at_to(0, "current_notes")
    assert back is not None and back.schedule_duration == "00:30:00"


def test_update_agent_task_by_id_persists_ai_summary_across_reloads(tmp_path):
    """The monitor-observed AI task summary survives a store reload (reboot)."""
    store = NotesStore(path=tmp_path / "notes.json", collection="in_progress_notes")
    store.add("live task", agent_harness="ca", agent_model="gpt-5.5")
    entry = store.read_entries_sorted()[0]

    updated = store.update_agent_task_by_id(entry.id, "Align task · demo · feature/x")

    assert updated is not None
    assert updated.agent_task == "Align task · demo · feature/x"
    assert updated.agent_model == "gpt-5.5"
    reloaded = NotesStore(
        path=tmp_path / "notes.json", collection="in_progress_notes"
    ).read_entries_sorted()[0]
    assert reloaded.agent_task == "Align task · demo · feature/x"


def test_update_agent_task_by_id_persists_projectless_acc_title(tmp_path):
    """The current ACC ``summary - worktree`` form remains a durable link."""
    store = NotesStore(path=tmp_path / "notes.json", collection="in_progress_notes")
    store.add("live task")
    entry = store.read_entries_sorted()[0]
    title = "Fix broken desktop - linux_workspaces_setup-wt-fix-app-monitor-pins"

    updated = store.update_agent_task_by_id(entry.id, title)

    assert updated is not None
    assert updated.agent_task == title


def test_update_agent_task_recovers_skill_worktree_link_without_changing_task(tmp_path):
    """A real Claude title replaces stale main-checkout metadata by note id."""
    store = NotesStore(path=tmp_path / "notes.json", collection="in_progress_notes")
    store.add("more productivity stuff like graphs")
    entry = store.read_entries_sorted()[0]
    store.update_agent_task_by_id(entry.id, "GitHub commit graph - no worktree")
    title = "GitHub commit graph - claude_feat-commit-graph"

    updated = store.update_agent_task_by_id(entry.id, title)

    assert updated is not None
    assert updated.agent_task == title
    assert updated.text == entry.text
    reloaded = NotesStore(path=tmp_path / "notes.json", collection="in_progress_notes")
    assert reloaded.read_entries_sorted()[0].agent_task == title


def test_update_agent_task_by_id_rejects_blank_and_unknown_ids(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="in_progress_notes")
    store.add("live task")
    entry = store.read_entries_sorted()[0]

    assert store.update_agent_task_by_id(entry.id, "   ") is None
    assert store.update_agent_task_by_id("missing-id", "summary") is None
    assert store.read_entries_sorted()[0].agent_task is None


def test_update_agent_task_by_id_rejects_a_plain_shell_title(tmp_path):
    """An untitled pane reporting ``bash`` must not erase a real AI summary.

    Regression: ``bash`` was persisted verbatim on linked notes, replacing the
    AI description and the worktree link the notes overlay reads from it.
    """
    store = NotesStore(path=tmp_path / "notes.json", collection="in_progress_notes")
    store.add("live task")
    entry = store.read_entries_sorted()[0]
    store.update_agent_task_by_id(entry.id, "Ignore input - demo - demo-wt-fix")

    assert store.update_agent_task_by_id(entry.id, "bash") is None

    assert (
        store.read_entries_sorted()[0].agent_task
        == "Ignore input - demo - demo-wt-fix"
    )


def test_update_agent_task_by_id_refuses_a_title_owned_by_another_note(tmp_path):
    """One AI title belongs to one task; the first owner keeps it.

    Regression: a single agent session's title (with its worktree name) was
    copied onto two and three unrelated in-progress notes, so the overlay
    showed the same AI description and worktree for different tasks.
    """
    store = NotesStore(path=tmp_path / "notes.json", collection="in_progress_notes")
    store.add("first task")
    store.add("second task")
    owner, other = store.read_entries_sorted()[0], store.read_entries_sorted()[1]
    title = "Ignore apostrophe input - setup - setup-wt-feat-filter"
    assert store.update_agent_task_by_id(owner.id, title) is not None

    assert store.update_agent_task_by_id(other.id, title) is None

    stored = {item.id: item.agent_task for item in store.read_entries_sorted()}
    assert stored[owner.id] == title
    assert stored[other.id] is None


def test_update_agent_task_by_id_still_updates_the_owning_note(tmp_path):
    """Re-titling a note that already owns the summary keeps working."""
    store = NotesStore(path=tmp_path / "notes.json", collection="in_progress_notes")
    store.add("live task")
    entry = store.read_entries_sorted()[0]
    store.update_agent_task_by_id(entry.id, "Fix thing - demo - no worktree")

    updated = store.update_agent_task_by_id(
        entry.id, "Fix thing - demo - demo-wt-fix-thing"
    )

    assert updated is not None
    assert updated.agent_task == "Fix thing - demo - demo-wt-fix-thing"


def test_agent_task_is_additive_and_preserved_for_older_documents(tmp_path):
    """Documents written before agent_task existed still load; field defaults None."""
    store = NotesStore(path=tmp_path / "notes.json", collection="in_progress_notes")
    store.add("legacy task")
    path = tmp_path / "notes.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    for value in document["in_progress_notes"]:
        value.pop("agent_task", None)
    path.write_text(json.dumps(document), encoding="utf-8")

    reloaded = NotesStore(path=path, collection="in_progress_notes")
    assert reloaded.read_entries_sorted()[0].agent_task is None


def test_sort_by_last_edited_orders_newest_edit_first(tmp_path):
    """The F10 sort must float the most recently edited note to the top."""
    path = tmp_path / "notes.json"
    current = NotesStore(path=path, collection="current_notes")
    current.add("first")
    current.add("second")
    current.add("third")

    # Editing the oldest note must float it to the top of the sorted list.
    oldest = next(
        entry for entry in current.read_entries_sorted() if entry.text == "first"
    )
    assert current.update_text_by_id(oldest.id, "first edited") is not None

    ordered = sort_by_last_edited(current.read_entries_sorted())
    assert [note.text for note in ordered] == ["first edited", "third", "second"]


def test_sort_by_last_edited_falls_back_to_creation_time_for_unedited_notes(tmp_path):
    """Notes written before ``edited_at`` existed still sort by creation time."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("older")
    store.add("newer")
    document = json.loads(path.read_text(encoding="utf-8"))
    for value in document["current_notes"]:
        value.pop("edited_at", None)
    path.write_text(json.dumps(document), encoding="utf-8")

    reloaded = NotesStore(path=path, collection="current_notes")
    ordered = sort_by_last_edited(reloaded.read_entries_sorted())
    assert [note.text for note in ordered] == ["newer", "older"]


def _local(hour):
    """Return a local-time instant at ``hour`` on a fixed day, for band tests."""
    return datetime(2026, 3, 4, hour, 30).astimezone()


def test_current_chronotype_covers_every_hour_of_the_day():
    """The bands tile the clock, so every hour resolves to exactly one band."""
    assert [current_chronotype(_local(hour)) for hour in (6, 13, 19, 23, 2)] == [
        "morning",
        "midday",
        "night",
        "night",
        "night",
    ]
    assert {current_chronotype(_local(hour)) for hour in range(24)} == set(CHRONOTYPES)


def test_version_twentytwo_json_migrates_four_bands_into_three(tmp_path):
    """The old ``afternoon``/``evening`` bands fold into ``midday``/``night``."""
    path = tmp_path / "notes.json"
    seed = NotesStore(path=path, collection="current_notes")
    for text in ("lunch", "dinner", "dawn"):
        seed.add(text)
    document = json.loads(path.read_text(encoding="utf-8"))
    document["version"] = 22
    for value, band in zip(
        document["current_notes"], ("afternoon", "evening", "morning")
    ):
        value["chronotype"] = band
    path.write_text(json.dumps(document), encoding="utf-8")

    store = NotesStore(path=path, collection="current_notes")
    bands = {entry.text: entry.chronotype for entry in store.read_entries_sorted()}
    assert bands == {"lunch": "midday", "dinner": "night", "dawn": "morning"}
    assert json.loads(path.read_text(encoding="utf-8"))["version"] == 23


def test_set_chronotype_persists_and_can_be_cleared(tmp_path):
    store = _store(tmp_path)
    store.add("deep work")

    assert store.set_chronotype_at(0, "morning").chronotype == "morning"
    assert _store(tmp_path).read_entries_sorted()[0].chronotype == "morning"
    # Re-banding is free: it is a preference, not a schedule.
    assert store.set_chronotype_at(0, "night").chronotype == "night"
    assert store.set_chronotype_at(0, None).chronotype is None
    assert _store(tmp_path).read_entries_sorted()[0].chronotype is None


def test_unknown_chronotype_is_rejected_and_bad_index_returns_none(tmp_path):
    store = _store(tmp_path)
    store.add("task")
    with pytest.raises(ValueError):
        store.set_chronotype_at(0, "brunch")
    assert store.set_chronotype_at(7, "morning") is None


def test_chronotype_absent_from_older_documents_reads_as_anytime(tmp_path):
    """Notes written before the field existed must load, not crash."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("legacy")
    document = json.loads(path.read_text(encoding="utf-8"))
    for value in document["current_notes"]:
        value.pop("chronotype", None)
    path.write_text(json.dumps(document), encoding="utf-8")

    assert NotesStore(path=path, collection="current_notes").read_entries_sorted()[
        0
    ].chronotype is None


def test_sort_by_chronotype_leads_with_the_current_band_then_walks_the_day(tmp_path):
    store = _store(tmp_path)
    for text in ("night task", "morning task", "anytime task", "midday task"):
        store.add(text)
    for text, band in (
        ("night task", "night"),
        ("morning task", "morning"),
        ("midday task", "midday"),
    ):
        index = next(
            i
            for i, entry in enumerate(store.read_entries_sorted())
            if entry.text == text
        )
        store.set_chronotype_at(index, band)

    ordered = sort_by_chronotype(store.read_entries_sorted(), _local(13))
    assert [entry.text for entry in ordered] == [
        "midday task",
        "night task",
        "morning task",
        "anytime task",
    ]


def test_sort_by_chronotype_keeps_the_incoming_order_inside_a_band(tmp_path):
    """The band is the only key term, so priority still leads its own band."""
    store = _store(tmp_path)
    store.add("low morning")
    store.add("high morning")
    for text, priority in (("low morning", "low"), ("high morning", "high")):
        index = next(
            i
            for i, entry in enumerate(store.read_entries_sorted())
            if entry.text == text
        )
        store.set_priority_at(index, priority)
        store.set_chronotype_at(index, "morning")

    ordered = sort_by_chronotype(store.read_entries_sorted(), _local(8))
    assert [entry.text for entry in ordered] == ["high morning", "low morning"]


def test_chronotype_sort_flag_defaults_to_off_and_round_trips(tmp_path):
    store = _store(tmp_path)
    assert store.read_chronotype_sort() is False
    store.write_chronotype_sort(True)
    assert store.read_chronotype_sort() is True
    assert _store(tmp_path).read_chronotype_sort() is True
    store.write_chronotype_sort(False)
    assert _store(tmp_path).read_chronotype_sort() is False


def test_chronotype_sort_flag_tolerates_a_corrupt_value(tmp_path):
    store = _store(tmp_path)
    store.write_chronotype_sort(True)
    document = json.loads(store.path.read_text(encoding="utf-8"))
    document["chronotype_sort"] = "yes"
    store.path.write_text(json.dumps(document), encoding="utf-8")
    assert _store(tmp_path).read_chronotype_sort() is False


def test_bench_reveal_flag_defaults_to_hidden_and_round_trips(tmp_path):
    store = _store(tmp_path)
    assert store.read_bench_revealed() is False
    store.write_bench_revealed(True)
    assert store.read_bench_revealed() is True
    assert _store(tmp_path).read_bench_revealed() is True
    store.write_bench_revealed(False)
    assert _store(tmp_path).read_bench_revealed() is False


def test_bench_reveal_flag_tolerates_a_corrupt_value(tmp_path):
    store = _store(tmp_path)
    store.write_bench_revealed(True)
    document = json.loads(store.path.read_text(encoding="utf-8"))
    document["bench_revealed"] = "yes"
    store.path.write_text(json.dumps(document), encoding="utf-8")
    assert _store(tmp_path).read_bench_revealed() is False


def test_set_dispatch_skills_persists_selection(tmp_path):
    """The multi-select skill dispatch picker persists its selection."""
    store = _store(tmp_path)
    store.add("optimize the readme")
    updated = store.set_dispatch_skills_at(0, ["github-seo-outreach", "refactoring"])
    assert updated is not None
    assert updated.dispatch_skills == ["github-seo-outreach", "refactoring"]
    document = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    assert document["current_notes"][0]["dispatch_skills"] == [
        "github-seo-outreach",
        "refactoring",
    ]


def test_default_dispatch_skills_is_empty(tmp_path):
    """Notes carry no dispatch skills until the picker assigns them."""
    store = _store(tmp_path)
    store.add("plain note")
    assert store.read_entries_sorted()[0].dispatch_skills == []


def test_set_dispatch_skills_deduplicates_and_keeps_order(tmp_path):
    """A repeated pick collapses to one entry without reordering the rest."""
    store = _store(tmp_path)
    store.add("note")
    updated = store.set_dispatch_skills_at(0, ["seo", "refactoring", "seo", " "])
    assert updated is not None
    assert updated.dispatch_skills == ["seo", "refactoring"]


def test_set_dispatch_skills_clears_with_empty_selection(tmp_path):
    """Unchecking every skill removes the dispatch metadata from the note."""
    store = _store(tmp_path)
    store.add("note")
    store.set_dispatch_skills_at(0, ["seo"])
    updated = store.set_dispatch_skills_at(0, [])
    assert updated is not None
    assert updated.dispatch_skills == []


def test_set_dispatch_skills_out_of_range_returns_none(tmp_path):
    """An out-of-range index is a no-op, matching the other note mutators."""
    store = _store(tmp_path)
    assert store.set_dispatch_skills_at(3, ["seo"]) is None


def test_unknown_dispatch_skills_type_is_rejected(tmp_path):
    """A malformed additive field fails validation instead of loading."""
    store = _store(tmp_path)
    store.add("note")
    path = tmp_path / "notes.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    document["current_notes"][0]["dispatch_skills"] = "seo"
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(ValueError):
        store.read_entries_sorted()


def test_dispatch_skills_absent_in_older_documents_load(tmp_path):
    """Documents written before this field still load (purely additive)."""
    store = _store(tmp_path)
    store.add("note")
    path = tmp_path / "notes.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    document["current_notes"][0].pop("dispatch_skills", None)
    path.write_text(json.dumps(document), encoding="utf-8")
    assert store.read_entries_sorted()[0].dispatch_skills == []
