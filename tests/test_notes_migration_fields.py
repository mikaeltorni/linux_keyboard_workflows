"""Upgrading an old notes document keeps the fields this version does not know."""

import json

import pytest

from src.notes.notes_store import NotesStore
from tests.notes_documents import CURRENT_VERSION, UNKNOWN_NOTE, UNKNOWN_ROOT, document_for


@pytest.mark.parametrize("version", range(1, CURRENT_VERSION))
def test_migration_keeps_unknown_fields(tmp_path, monkeypatch, version):
    """Read each old version once and inspect the upgraded file.

    Parameters: tmp_path - isolated folder; monkeypatch - environment override;
        version - schema version of the stored document.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} version={version}")
    monkeypatch.setenv("ACC_PROJECTS_BACKEND", str(tmp_path / "absent.py"))
    path = tmp_path / "notes.json"
    path.write_text(json.dumps(document_for(version)), encoding="utf-8")

    entries = NotesStore(path=path, collection="current_notes").read_entries_sorted()

    upgraded = json.loads(path.read_text(encoding="utf-8"))
    assert len(entries) == 2
    assert upgraded["version"] == CURRENT_VERSION
    assert {key: upgraded.get(key) for key in UNKNOWN_ROOT} == UNKNOWN_ROOT
    if version > 1:
        assert upgraded["current_notes"][0]["future_note"] == UNKNOWN_NOTE["future_note"]
    print(None)
