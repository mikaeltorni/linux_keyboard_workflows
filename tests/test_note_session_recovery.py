"""Regression coverage for titled notes whose ACC link moved to a duplicate."""

from copy import deepcopy
from dataclasses import replace
from unittest.mock import MagicMock

import pytest

from src.agent_monitor.handoff_notes import HandoffNote, handoff_notes_from_stores
from src.agent_monitor.runner import AgentMonitorRunner
from src.agent_monitor.model_probe import ObservedAgentModel
from src.agent_monitor.tracker_state import registry_rows_with_phrase_automation_link


PROMPT = "Remove the UM tags from the notes history!"
TITLE = "Remove UM tags - phrase_automation_fix-remove-um-tags-codex"


def recovery_inputs():
    """Model the original titled note and its untitled duplicate after restore."""
    notes = [
        HandoffNote("original", "/notes.json", "/project", PROMPT, agent_task=TITLE),
        HandoffNote("duplicate", "/notes.json", "/project", PROMPT),
    ]
    registry = [{
        "id": "saved-session",
        "kind": "codex",
        "project_path": "/project",
        "summary": "Remove UM tags",
        "tmux_name": "acc-codex-saved",
        "launch_command": ["codex", "-m", "model", "/goal " + PROMPT + "\n\nBefore starting work, read every skill listed below"],
        "launch_env": {
            "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "duplicate",
            "PHRASE_AUTOMATION_NOTES_FILE": "/notes.json",
        },
    }]
    return notes, registry


def refresh(runner, notes, registry, *, live=True, agents=None):
    runner._update_attachable_session_ids(
        agents or [], registry, registry_rows_with_phrase_automation_link(registry),
        {"acc-codex-saved"} if live else set(), handoff_notes=notes,
        tmux_titles={"acc-codex-saved": TITLE} if live else {},
        tmux_models={"acc-codex-saved": ObservedAgentModel("codex", "gpt-test", "gpt-test")} if live else {},
    )


@pytest.mark.parametrize("live", [True, False])
def test_original_titled_note_can_attach_or_restore_without_store_edits(live):
    notes, registry = recovery_inputs()
    before = deepcopy(registry)
    synced = []
    runner = AgentMonitorRunner(logger=MagicMock(), sync_note_task=lambda *args: synced.append(args))
    refresh(runner, notes, registry, live=live)
    assert runner.get_attachable_session_id("original") == "saved-session"
    assert runner.get_attachable_session_id("duplicate") == "saved-session"
    assert runner.get_live_tmux_session("original") == ("acc-codex-saved" if live else None)
    assert registry == before
    # Reopening aliases must not copy titles onto the duplicate or rewrite notes.
    assert synced == []
    # Fresh app processes must recover the same link, without an in-memory cache.
    restarted = AgentMonitorRunner(logger=MagicMock())
    refresh(restarted, notes, registry, live=live)
    assert restarted.get_attachable_session_id("original") == "saved-session"


@pytest.mark.parametrize("mismatch", ["project", "prompt", "summary", "owner_prompt", "owner_project", "owner_title", "notes_file", "embedded_prompt"])
def test_recovery_never_borrows_an_unrelated_session(mismatch):
    notes, registry = recovery_inputs()
    row = registry[0]
    if mismatch == "project":
        row["project_path"] = "/elsewhere"
    elif mismatch == "prompt":
        row["launch_command"] = ["codex", "/goal different task"]
    elif mismatch == "summary":
        row["summary"] = "Different task"
    elif mismatch == "owner_prompt":
        notes[1] = replace(notes[1], text="Different task")
    elif mismatch == "owner_project":
        notes[1] = replace(notes[1], project_path="/elsewhere")
    elif mismatch == "owner_title":
        notes[1] = replace(notes[1], agent_task="Other task - project_fix-other")
    elif mismatch == "notes_file":
        row["launch_env"]["PHRASE_AUTOMATION_NOTES_FILE"] = "/other-notes.json"
    elif mismatch == "embedded_prompt":
        row["launch_command"] = ["codex", "Discuss this old request: " + PROMPT]
    runner = AgentMonitorRunner(logger=MagicMock())
    refresh(runner, notes, registry)
    assert runner.get_attachable_session_id("original") is None
    assert runner.get_attachable_session_id("duplicate") == "saved-session"


@pytest.mark.parametrize("duplicate", ["note", "session"])
def test_recovery_refuses_ambiguous_titles(duplicate):
    notes, registry = recovery_inputs()
    if duplicate == "note":
        notes.append(replace(notes[0], note_id="other-original"))
    else:
        registry.append({**registry[0], "id": "other-session", "tmux_name": "acc-codex-other"})
    runner = AgentMonitorRunner(logger=MagicMock())
    refresh(runner, notes, registry)
    assert runner.get_attachable_session_id("original") is None


def test_saved_identity_beats_an_unrelated_live_project_fallback():
    notes, registry = recovery_inputs()
    # A sole unrelated agent must not win merely by sharing a repository.
    registry.append({"id": "wrong-session", "kind": "codex", "tmux_name": "acc-codex-other", "launch_env": {"CODEX_AGENT_FEATURE_KEY": "other"}})
    agents = [{"kind": "codex", "feature_key": "other", "cwd": "/project", "active_turn": True}]
    runner = AgentMonitorRunner(logger=MagicMock())
    refresh(runner, notes, registry, agents=agents)
    assert runner.get_attachable_session_id("original") == "saved-session"


def test_handoff_reader_preserves_persisted_title_without_writing(tmp_path):
    from src.notes.notes_store import NotesStore
    store = NotesStore(path=tmp_path / "notes.json", collection="in_progress_notes")
    store.add(PROMPT)
    entry = store.read_entries_sorted()[0]
    store.update_agent_task_by_id(entry.id, TITLE)
    before = store.path.read_bytes()
    notes = handoff_notes_from_stores(store, store)
    assert notes[0].agent_task == TITLE
    assert store.path.read_bytes() == before


@pytest.mark.parametrize("unlinked", [True, False])
def test_alias_survives_archived_duplicate_without_synchronizing_metadata(unlinked):
    notes, registry = recovery_inputs()
    notes = notes[:1]
    if unlinked:
        registry[0]["launch_env"] = {}
    runner = AgentMonitorRunner(logger=MagicMock(), sync_note_task=MagicMock(), sync_note_model=MagicMock())
    refresh(runner, notes, registry)
    assert runner.get_attachable_session_id("original") == "saved-session"
    runner._sync_note_task.assert_not_called()
    runner._sync_note_model.assert_not_called()


def test_recovered_link_diagnostics_only_log_changes():
    notes, registry = recovery_inputs()
    logger = MagicMock()
    runner = AgentMonitorRunner(logger=logger)
    refresh(runner, notes, registry)
    refresh(runner, notes, registry)
    events = [call for call in logger.info.call_args_list if call.args[0].endswith(":session_aliases_recovered")]
    assert len(events) == 1
    assert events[0].kwargs["aliases"] == {"original": "saved-session"}
    assert not any(
        call.args[0].endswith(":shared_session_titles_skipped")
        for call in logger.warn.call_args_list
    )


def test_unresolved_saved_title_cannot_fall_back_to_a_foreign_project_agent():
    notes, registry = recovery_inputs()
    registry[0]["summary"] = "Different title"
    registry.append({"id": "wrong-session", "kind": "codex", "tmux_name": "acc-codex-other", "launch_env": {"CODEX_AGENT_FEATURE_KEY": "other"}})
    agents = [{"kind": "codex", "feature_key": "other", "cwd": "/project", "active_turn": True}]
    runner = AgentMonitorRunner(logger=MagicMock())
    refresh(runner, notes[:1], registry, agents=agents)
    assert runner.get_attachable_session_id("original") is None



def test_monitor_imports_in_a_fresh_interpreter():
    """Pytest fixture imports must not mask a cycle in installed entrypoints."""
    import subprocess
    import sys
    result = subprocess.run(
        [sys.executable, "-c", "from src.agent_monitor.runner import AgentMonitorRunner"],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
