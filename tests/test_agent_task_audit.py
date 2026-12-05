"""Tests for detecting and repairing AI task summaries shared by two notes."""

from __future__ import annotations

import json

import pytest

from src.notes.agent_task_audit import (
    find_agent_task_conflicts,
    format_conflicts,
    ownership_score,
    repair_agent_task_conflicts,
    title_keywords,
)
from src.notes.notes_store import NotesStore

APOSTROPHE = (
    "Ignore apostrophe input - linux_configuration_setup - "
    "linux_configuration_setup-wt-feat-kitty-apostrophe-filter"
)
WORKSPACE = (
    "Task workspace assignment - agent_command_center - "
    "agent_command_center-wt-fix-cli-workspace-placement"
)


@pytest.fixture()
def store(tmp_path):
    """Return an empty in-progress store backed by a temporary notes file."""
    return NotesStore(path=tmp_path / "notes.json", collection="in_progress_notes")


def test_title_keywords_drop_branch_noise_and_short_words():
    """Only distinctive words survive; ``wt``/``feat``/``fix`` never match."""
    keywords = title_keywords(APOSTROPHE)
    assert {"apostrophe", "kitty", "filter", "ignore", "input"} <= keywords
    assert "wt" not in keywords and "feat" not in keywords


def test_title_keywords_include_projectless_worktree_words():
    """Current ACC titles contribute their worktree slug to ownership evidence."""
    keywords = title_keywords(
        "Fix broken desktop - linux_workspaces_setup-wt-fix-app-monitor-pins"
    )

    assert {"broken", "desktop", "monitor", "pins"} <= keywords


def test_ownership_score_prefers_the_note_the_run_started_from():
    """A note sharing the title's words outscores an unrelated old note."""
    related = ownership_score(WORKSPACE, "when we create a new task, its workspace is wrong")
    unrelated = ownership_score(WORKSPACE, "In the ACC repo only ca1 may change the model")
    assert related > unrelated


def test_untitled_and_unique_summaries_are_never_reported(store):
    """Plain pane titles and single owners produce no conflict."""
    store.add("one task")
    store.add("another task")
    entries = store.read_entries_sorted()
    store.update_agent_task_by_id(entries[0].id, APOSTROPHE)
    assert find_agent_task_conflicts(store.read_entries_sorted()) == []


def test_conflict_names_the_best_owner_and_lists_the_rest(store):
    """The strongest evidence wins, everyone else is a duplicate."""
    store.add("Add background research and unlock spending")
    store.add("Make the kitty console ignore the apostrophe on input")
    document = json.loads(store.path.read_text(encoding="utf-8"))
    for value in document["in_progress_notes"]:
        value["agent_task"] = APOSTROPHE
    store.path.write_text(json.dumps(document), encoding="utf-8")

    conflicts = find_agent_task_conflicts(store.read_entries_sorted())
    assert len(conflicts) == 1
    owner = next(
        entry
        for entry in store.read_entries_sorted()
        if entry.id == conflicts[0].owner_id
    )
    assert "kitty" in owner.text
    assert len(conflicts[0].duplicate_ids) == 1


def test_newest_note_wins_when_no_text_evidence_exists(store):
    """Equal evidence falls back to the most recently created note."""
    store.add("first note")
    store.add("second note")
    document = json.loads(store.path.read_text(encoding="utf-8"))
    for index, value in enumerate(document["in_progress_notes"]):
        value["agent_task"] = APOSTROPHE
        value["created_at"] = f"2026-08-{20 + index:02d}T10:00:00+00:00"
    store.path.write_text(json.dumps(document), encoding="utf-8")

    conflict = find_agent_task_conflicts(store.read_entries_sorted())[0]
    newest = max(store.read_entries_sorted(), key=lambda entry: entry.created_at)
    assert conflict.owner_id == newest.id


def test_repair_leaves_exactly_one_owner_and_keeps_the_note(store):
    """Repair clears the losers' summary without touching their text."""
    store.add("Add background research and unlock spending")
    store.add("Make the kitty console ignore the apostrophe on input")
    document = json.loads(store.path.read_text(encoding="utf-8"))
    for value in document["in_progress_notes"]:
        value["agent_task"] = APOSTROPHE
    store.path.write_text(json.dumps(document), encoding="utf-8")

    conflicts = repair_agent_task_conflicts(store)
    entries = store.read_entries_sorted()
    assert len(conflicts) == 1
    assert [entry.agent_task for entry in entries].count(APOSTROPHE) == 1
    assert len(entries) == 2
    assert all(entry.text for entry in entries)
    assert find_agent_task_conflicts(entries) == []


def test_dry_run_reports_without_writing(store):
    """``dry_run`` leaves the document exactly as it was."""
    store.add("first note")
    store.add("second note")
    document = json.loads(store.path.read_text(encoding="utf-8"))
    for value in document["in_progress_notes"]:
        value["agent_task"] = WORKSPACE
    store.path.write_text(json.dumps(document), encoding="utf-8")
    before = store.path.read_text(encoding="utf-8")

    conflicts = repair_agent_task_conflicts(store, dry_run=True)
    assert len(conflicts) == 1
    assert store.path.read_text(encoding="utf-8") == before


def test_clear_agent_task_by_id_is_a_no_op_for_unknown_or_empty(store):
    """The write boundary refuses unknown ids and notes without a summary."""
    store.add("plain note")
    entry = store.read_entries_sorted()[0]
    assert store.clear_agent_task_by_id("missing-id") is None
    assert store.clear_agent_task_by_id(entry.id) is None


def test_format_conflicts_reports_owner_and_duplicates(store):
    """The report names the kept owner and the cleared notes."""
    store.add("first note")
    store.add("second note")
    document = json.loads(store.path.read_text(encoding="utf-8"))
    for value in document["in_progress_notes"]:
        value["agent_task"] = WORKSPACE
    store.path.write_text(json.dumps(document), encoding="utf-8")

    conflicts = find_agent_task_conflicts(store.read_entries_sorted())
    report = format_conflicts(conflicts, fixed=False)
    assert WORKSPACE in report and "owner" in report
    assert "No AI task summary" in format_conflicts([], fixed=True)
