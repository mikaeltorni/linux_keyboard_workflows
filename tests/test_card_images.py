"""Focused coverage for card-image persistence and safe local media handling."""

from src.notes.card_images import CardImageManager, screenshots_directory
from src.notes.notes_store import NotesStore


PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
)


def test_note_images_are_updated_by_stable_id(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    assert store.add("card")
    entry = store.read_entries_sorted()[0]
    image_name = "a" * 32 + ".png"

    assert store.add_image_by_id(entry.id, image_name) is not None
    assert store.read_entries_sorted()[0].images == [image_name]
    assert store.remove_image_by_id(entry.id, image_name) is not None
    assert store.read_entries_sorted()[0].images == []


def test_image_manager_copies_picker_file_and_removes_only_attachment(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    assert store.add("card")
    note_id = store.read_entries_sorted()[0].id
    source = tmp_path / "shot.png"
    source.write_bytes(PNG_BYTES)
    manager = CardImageManager(notes_path=path)

    names = manager.attach_files(store, note_id, [source])

    assert len(names) == 1
    attachment = manager.path_for(names[0])
    assert attachment.read_bytes() == PNG_BYTES
    assert store.read_entries_sorted()[0].images == names
    assert manager.remove_attachment(store, note_id, names[0]) is True
    assert not attachment.exists()
    assert source.exists()


def test_image_manager_imports_clipboard_payload_without_shelling_in_test(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    assert store.add("card")
    note_id = store.read_entries_sorted()[0].id
    manager = CardImageManager(
        notes_path=path,
        clipboard_reader=lambda: (PNG_BYTES, "image/png"),
    )

    names = manager.attach_clipboard(store, note_id)

    assert len(names) == 1
    assert manager.path_for(names[0]).suffix == ".png"
    assert store.read_entries_sorted()[0].images == names


def test_image_manager_rejects_non_image_selected_file(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    assert store.add("card")
    source = tmp_path / "not-an-image.png"
    source.write_text("not image data", encoding="utf-8")

    names = CardImageManager(notes_path=path).attach_files(
        store, store.read_entries_sorted()[0].id, [source]
    )

    assert names == []
    assert store.read_entries_sorted()[0].images == []


def test_screenshots_directory_prefers_existing_xdg_screenshots_path(tmp_path, monkeypatch):
    pictures = tmp_path / "Pictures"
    screenshots = pictures / "Screenshots"
    screenshots.mkdir(parents=True)
    monkeypatch.setenv("XDG_PICTURES_DIR", str(pictures))

    assert screenshots_directory() == screenshots
