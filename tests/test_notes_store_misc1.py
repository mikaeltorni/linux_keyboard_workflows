"""Tests for test_notes_store: misc1 scenarios (moved from tests/test_notes_store.py)."""

from tests.test_notes_store_support import *  # noqa: F401,F403
from tests.test_notes_store_support import _local, _seed_active, _store, _stored_note  # noqa: F401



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




def test_relative_schedule_persists_wall_clock_start(tmp_path):
    store = _store(tmp_path)

    store.add("scheduled", schedule_duration="01:02:03")

    entry = store.read_entries_sorted()[0]
    assert entry.schedule_duration == "01:02:03"
    assert entry.schedule_started_at is not None
    assert entry.schedule_due_at() - datetime.fromisoformat(entry.schedule_started_at) == timedelta(hours=1, minutes=2, seconds=3)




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




def test_default_night_mode_is_false(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.add("ship it")
    assert store.read_entries_sorted()[0].night_mode is False




# -- Bench (in-progress notes set aside without leaving the collection) -------


def test_default_benched_is_false(tmp_path):
    """Missing bench field defaults to False so older documents stay valid."""
    store = NotesStore(path=tmp_path / "notes.json", collection="in_progress_notes")
    store.add("ship it")
    assert store.read_entries_sorted()[0].benched is False




# -- Pin (per-category top override for active lists) -------------------------


def test_default_pin_is_false(tmp_path):
    """Missing pin field defaults to unpinned so older documents stay valid."""
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.add("ship it")
    assert store.read_entries_sorted()[0].pinned is False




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




def test_invalid_agent_effort_is_rejected(tmp_path):
    store = _store(tmp_path)
    with pytest.raises(ValueError):
        store.add("bad effort", agent_effort="super")




def test_ultra_agent_effort_is_accepted(tmp_path):
    """GPT-6 Astra's ultra reasoning effort is a valid stored level."""
    store = _store(tmp_path)
    store.add("frontier job", agent_effort="ultra")
    assert store.read_entries_sorted()[0].agent_effort == "ultra"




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




def test_event_date_preserves_time_of_day(tmp_path):
    store = _store(tmp_path)
    store.add("late entry", event_date="2030-06-20T23:59:00+00:00")
    entry = store.read_entries_sorted()[0]
    utc = entry.event_date_datetime().astimezone(timezone.utc)
    assert utc.hour == 23
    assert utc.minute == 59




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
