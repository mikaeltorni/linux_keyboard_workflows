"""Timestamped private backup tests for user-requested note mutations."""

from __future__ import annotations

from src.notes.backup import create_notes_backup


def test_create_notes_backup_is_private_and_byte_exact(tmp_path):
    source = tmp_path / "notes.json"
    source.write_text('{"future": true}\n', encoding="utf-8")

    backup = create_notes_backup(source, backup_dir=tmp_path / "backups")

    assert backup.read_bytes() == source.read_bytes()
    assert backup.stat().st_mode & 0o777 == 0o600
    assert backup.parent.stat().st_mode & 0o777 == 0o700
