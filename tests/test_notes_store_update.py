"""Tests for test_notes_store: update scenarios (moved from tests/test_notes_store.py)."""

from tests.test_notes_store_support import *  # noqa: F401,F403
from tests.test_notes_store_support import _local, _seed_active, _store, _stored_note  # noqa: F401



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




def test_update_text_at_can_preserve_multiline_note_text(tmp_path):
    store = _store(tmp_path)
    store.add("alpha")
    updated = store.update_text_at(0, "alpha\nbeta\n", multiline=True)
    assert updated is not None
    assert updated.text == "alpha\nbeta"




def test_update_event_date_at_sets_and_clears(tmp_path):
    store = _store(tmp_path)
    store.add("meeting")
    store.update_event_date_at(0, "2030-04-10T10:00:00+00:00")
    assert store.read_entries_sorted()[0].event_date is not None
    store.update_event_date_at(0, None)
    assert store.read_entries_sorted()[0].event_date is None




def test_update_notify_before_arms_the_bell(tmp_path):
    store = _store(tmp_path)
    store.add("concert", event_date="2030-06-01T00:00:00+00:00", notify=False)
    updated = store.update_notify_before_at(0, "01:00:00")
    assert updated.notify is True
    event = store.read_entries_sorted()[0].event_date_datetime().astimezone(timezone.utc)
    assert [entry.text for entry in store.read_due(event)] == ["concert"]



def test_update_notify_before_normalizes_and_rejects_durations(tmp_path):
    """Verify duration canonicalization, rejection, and preserved stored state.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    store = _store(tmp_path)
    store.add("concert", event_date="2030-06-01T00:00:00+00:00")
    updated = store.update_notify_before_at(
        0, timedelta(hours=100, minutes=2, seconds=3, microseconds=999999)
    )
    assert updated.notify_before == "100:02:03"
    for bad in ("1:2", "00:60:00", "00:00:60", -timedelta(microseconds=1), 1):
        with pytest.raises(ValueError):
            store.update_notify_before_at(0, bad)
        assert store.read_entries_sorted()[0].notify_before == "100:02:03"
    print(None)



def test_update_schedule_normalizes_long_timedelta(tmp_path):
    """Verify schedule hours are not wrapped at 24 and fractions are truncated.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    store = _store(tmp_path)
    store.add("scheduled")
    updated = store.update_schedule_at(
        0, timedelta(days=2, hours=3, minutes=4, seconds=5, microseconds=999999)
    )
    assert updated.schedule_duration == "51:04:05"
    assert updated.schedule_duration_value() == timedelta(hours=51, minutes=4, seconds=5)
    print(None)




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
