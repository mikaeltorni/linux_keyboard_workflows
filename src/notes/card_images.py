"""Safe, local image attachments for note cards.

The manager copies rather than moves user-selected files into a private
``images`` directory beside ``notes.json``. Its public operations are intended
for background workers: clipboard commands and the graphical file chooser must
never run on the grabbed evdev thread.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import uuid
from collections.abc import Callable, Iterable
from pathlib import Path

from ..base_component import BaseComponent
from .notes_store import NotesStore


MAX_IMAGE_BYTES = 30 * 1024 * 1024
_IMAGE_SUFFIXES = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/bmp": ".bmp",
}
ClipboardReader = Callable[[], tuple[bytes, str] | None]
Picker = Callable[[Path], list[Path]]


def screenshots_directory() -> Path:
    """Return the user's screenshots folder, falling back to Pictures."""
    pictures = Path(os.environ.get("XDG_PICTURES_DIR", "~/Pictures")).expanduser()
    screenshots = pictures / "Screenshots"
    return screenshots if screenshots.is_dir() else pictures


def choose_image_files(initial_directory: Path) -> list[Path]:
    """Open the desktop file chooser rooted at ``initial_directory``.

    This function must be called from a worker, never the grabbed hotkey
    thread. Zenity delegates to the installed desktop's native chooser.
    """
    try:
        result = subprocess.run(
            [
                "zenity",
                "--file-selection",
                "--multiple",
                "--separator=\n",
                "--filename",
                f"{initial_directory}/",
                "--file-filter=Images | *.png *.jpg *.jpeg *.gif *.webp *.bmp",
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=300,
        )
    except (FileNotFoundError, OSError, subprocess.SubprocessError):
        return []
    if result.returncode != 0:
        return []
    return [Path(value) for value in result.stdout.splitlines() if value]


def read_clipboard_image() -> tuple[bytes, str] | None:
    """Read one image payload from Wayland or X11 clipboard utilities."""
    commands = (
        ("image/png", ["wl-paste", "--no-newline", "--type", "image/png"]),
        ("image/jpeg", ["wl-paste", "--no-newline", "--type", "image/jpeg"]),
        ("image/png", ["xclip", "-selection", "clipboard", "-t", "image/png", "-o"]),
        ("image/jpeg", ["xclip", "-selection", "clipboard", "-t", "image/jpeg", "-o"]),
    )
    for mime_type, command in commands:
        try:
            result = subprocess.run(
                command,
                check=False,
                capture_output=True,
                timeout=2,
            )
        except (FileNotFoundError, OSError, subprocess.SubprocessError):
            continue
        if result.returncode == 0 and result.stdout:
            return result.stdout, mime_type
    return None


def image_mime_from_header(data: bytes) -> str | None:
    """Identify supported raster image data from its non-user-controlled header."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"BM"):
        return "image/bmp"
    return None


class CardImageManager(BaseComponent):
    """Copy, attach, and remove image files stored beside the notes document."""

    def __init__(
        self,
        *,
        notes_path: Path,
        clipboard_reader: ClipboardReader | None = None,
        picker: Picker | None = None,
        logger=None,
    ):
        """Configure storage and injectable desktop boundaries."""
        super().__init__(logger)
        self.directory = notes_path.parent / "images"
        self._clipboard_reader = clipboard_reader or read_clipboard_image
        self._picker = picker or choose_image_files

    def pick_files(self) -> list[Path]:
        """Ask the user to select images from the screenshots directory."""
        self.log_entry("card_images.py_pick_files", directory=str(screenshots_directory()))
        return self._picker(screenshots_directory())

    def attach_files(
        self, store: NotesStore, note_id: str, paths: Iterable[Path]
    ) -> list[str]:
        """Copy selected paths and attach their safe filenames to a card."""
        names: list[str] = []
        for path in paths:
            try:
                name = self._copy_file(Path(path))
            except (OSError, ValueError) as error:
                self.logger.warn("card_images.py:copy_failed", path=str(path), error=str(error))
                continue
            if store.add_image_by_id(note_id, name) is None:
                self._unlink(name)
                continue
            names.append(name)
        self.logger.info("card_images.py:files_attached", note_id=note_id, count=len(names))
        return names

    def attach_clipboard(self, store: NotesStore, note_id: str) -> list[str]:
        """Read, persist, and attach one clipboard image to ``note_id``."""
        payload = self._clipboard_reader()
        if payload is None:
            self.logger.warn("card_images.py:clipboard_missing")
            return []
        try:
            name = self._write_payload(*payload)
        except (OSError, ValueError) as error:
            self.logger.warn("card_images.py:clipboard_copy_failed", error=str(error))
            return []
        if store.add_image_by_id(note_id, name) is None:
            self._unlink(name)
            return []
        self.logger.info("card_images.py:clipboard_attached", note_id=note_id)
        return [name]

    def import_files(self, paths: Iterable[Path]) -> list[str]:
        """Copy image files for an unsaved compose draft and return filenames."""
        names: list[str] = []
        for path in paths:
            try:
                names.append(self._copy_file(Path(path)))
            except (OSError, ValueError) as error:
                self.logger.warn("card_images.py:draft_copy_failed", path=str(path), error=str(error))
        return names

    def import_clipboard(self) -> list[str]:
        """Copy one clipboard image for an unsaved compose draft."""
        payload = self._clipboard_reader()
        if payload is None:
            return []
        try:
            return [self._write_payload(*payload)]
        except (OSError, ValueError) as error:
            self.logger.warn("card_images.py:draft_clipboard_failed", error=str(error))
            return []

    def remove_attachment(self, store: NotesStore, note_id: str, name: str) -> bool:
        """Detach ``name`` from a card then remove its copied file."""
        if store.remove_image_by_id(note_id, name) is None:
            return False
        self._unlink(name)
        self.logger.info("card_images.py:attachment_removed", note_id=note_id, name=name)
        return True

    def discard_draft_images(self, names: Iterable[str]) -> None:
        """Remove copied images that were never attached to a saved note."""
        for name in names:
            self._unlink(name)

    def path_for(self, name: str) -> Path:
        """Return a validated attachment path below the private images directory."""
        if not _valid_image_name(name):
            raise ValueError("invalid image attachment name")
        return self.directory / name

    def _copy_file(self, source: Path) -> str:
        if not source.is_file():
            raise ValueError("selected path is not a file")
        if source.stat().st_size > MAX_IMAGE_BYTES:
            raise ValueError("image is larger than 30 MiB")
        with source.open("rb") as handle:
            mime_type = image_mime_from_header(handle.read(16))
        if mime_type is None:
            raise ValueError("selected file is not a supported image")
        suffix = self._suffix_for(source.name, mime_type)
        self.directory.mkdir(parents=True, exist_ok=True)
        name = f"{uuid.uuid4().hex}{suffix}"
        target = self.path_for(name)
        shutil.copyfile(source, target)
        return name

    def _write_payload(self, data: bytes, mime_type: str) -> str:
        if not data or len(data) > MAX_IMAGE_BYTES:
            raise ValueError("clipboard image is empty or larger than 30 MiB")
        detected = image_mime_from_header(data)
        if detected is None:
            raise ValueError("clipboard payload is not a supported image")
        if mime_type != detected:
            self.logger.info(
                "card_images.py:clipboard_mime_normalized",
                advertised_mime=mime_type,
                detected_mime=detected,
            )
        suffix = self._suffix_for("clipboard", detected)
        self.directory.mkdir(parents=True, exist_ok=True)
        name = f"{uuid.uuid4().hex}{suffix}"
        target = self.path_for(name)
        temporary = target.with_suffix(f"{target.suffix}.tmp")
        temporary.write_bytes(data)
        temporary.replace(target)
        return name

    @staticmethod
    def _suffix_for(filename: str, mime_type: str | None) -> str:
        suffix = Path(filename).suffix.lower()
        if suffix in _IMAGE_SUFFIXES.values():
            return suffix
        if mime_type in _IMAGE_SUFFIXES:
            return _IMAGE_SUFFIXES[mime_type]
        raise ValueError("unsupported image format")

    def _unlink(self, name: str) -> None:
        try:
            self.path_for(name).unlink(missing_ok=True)
        except OSError as error:
            self.logger.warn("card_images.py:remove_file_failed", name=name, error=str(error))


def _valid_image_name(name: str) -> bool:
    """Accept only UUID-style private attachment filenames, never arbitrary paths."""
    return (
        bool(name)
        and Path(name).name == name
        and Path(name).suffix.lower() in _IMAGE_SUFFIXES.values()
        and len(Path(name).stem) == 32
    )
