"""Remembered target folder for sending an uncategorized (untagged) note.

Sending a note that carries no project normally detours through the project
picker. The send prompt also offers a direct "send anyway" route (Alt+Enter in
:class:`src.hotkey.notes_mode.NotesModeController`), which needs one working
directory to launch the agent in. This module owns that folder:

* :func:`default_uncategorized_folder` — ``~/projects`` when it actually holds
  a git working copy, so the common setup needs no configuration at all.
* :func:`read_uncategorized_folder` / :func:`write_uncategorized_folder` — the
  remembered override, in one small JSON file next to the other
  phrase-automation settings (``$PHRASE_AUTOMATION_CONFIG_DIR`` aware through
  :func:`src.notes.dupecheck_settings.config_dir`).
* :func:`resolve_uncategorized_folder` — remembered folder first, then the
  ``~/projects`` default, then ``None`` meaning "ask the user".
* :func:`choose_folder_dialog` / :func:`pick_and_remember_folder` — a real
  desktop folder-chooser window (zenity, yad, or kdialog) for the "ask the
  user" case and for the Alt+R "change folder" key.

Every read path is failure-tolerant: a missing, unreadable, or malformed
settings file, or a desktop without any dialog binary, degrades to "nothing
remembered" instead of raising into the hotkey controller.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from src.notes.dupecheck_settings import config_dir

# Folder used when the user never chose one and it holds at least one repo.
DEFAULT_PROJECTS_ROOT = "~/projects"

# File name under the phrase-automation config directory.
_SETTINGS_FILE_NAME = "uncategorized_send.json"

# JSON key holding the folder inside the settings document.
_FOLDER_KEY = "folder"

# How deep below a candidate folder a git checkout still counts as "this
# folder holds repositories". One level covers the usual
# ``~/projects/<repo>`` layout without walking a whole home directory.
_REPO_SCAN_DEPTH = 1

# Upper bound for the blocking folder-chooser window. The dialog waits for a
# human, so the limit is generous; it exists only so a wedged dialog cannot
# hang the hotkey thread forever.
_DIALOG_TIMEOUT_SECONDS = 300.0

# Window title of the folder chooser, shown by every supported dialog binary.
_DIALOG_TITLE = "Send uncategorized note to which folder?"


def uncategorized_send_settings_path(path: str | Path | None = None) -> Path:
    """Return the JSON file holding the remembered send folder.

    Args:
        path: Optional explicit file path (tests, alternate profiles).

    Returns:
        The settings file path.
    """
    if path is not None:
        return Path(path)
    return config_dir() / _SETTINGS_FILE_NAME


def normalize_folder(folder: str) -> str:
    """Return ``folder`` expanded (``~``) and made absolute.

    Args:
        folder: Raw folder string from the settings file or a dialog.

    Returns:
        The absolute path, without resolving symlinks (the user's chosen
        spelling of the path is preserved as far as possible).
    """
    return os.path.abspath(os.path.expanduser(folder))


def read_uncategorized_folder(
    path: str | Path | None = None, *, logger: Any = None
) -> str | None:
    """Return the remembered send folder, or ``None`` when none is stored.

    Args:
        path: Optional explicit settings file path.
        logger: Optional debug logger for a best-effort diagnostic on fallback.

    Returns:
        The absolute remembered folder, or ``None`` for a missing/malformed
        settings file — a broken config never blocks a send.
    """
    settings_path = uncategorized_send_settings_path(path)
    try:
        raw = settings_path.read_text(encoding="utf-8")
        value = json.loads(raw)[_FOLDER_KEY]
    except (OSError, ValueError, TypeError, KeyError) as error:
        if logger is not None:
            logger.file_log(
                "info",
                "uncategorized_send.py:folder_unset",
                path=str(settings_path),
                reason=type(error).__name__,
            )
        return None
    if not isinstance(value, str) or not value.strip():
        return None
    return normalize_folder(value)


def write_uncategorized_folder(
    folder: str, path: str | Path | None = None, *, logger: Any = None
) -> str:
    """Persist the send folder and return the stored (absolute) value.

    Args:
        folder: Folder chosen by the user; expanded and made absolute first.
        path: Optional explicit settings file path.
        logger: Optional debug logger for a best-effort write diagnostic.

    Returns:
        The absolute folder actually written to disk.

    Raises:
        OSError: When the settings file cannot be created or written.
    """
    stored = normalize_folder(folder)
    settings_path = uncategorized_send_settings_path(path)
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings_path.write_text(
        json.dumps({_FOLDER_KEY: stored}, indent=2) + "\n", encoding="utf-8"
    )
    if logger is not None:
        logger.file_log(
            "info",
            "uncategorized_send.py:folder_written",
            path=str(settings_path),
            folder=stored,
        )
    return stored


def folder_contains_repo(folder: str) -> bool:
    """Return True when ``folder`` is, or directly contains, a git checkout.

    Args:
        folder: Candidate folder (``~`` allowed).

    Returns:
        True when the folder itself has a ``.git`` entry or any non-hidden
        child folder (down to :data:`_REPO_SCAN_DEPTH`) has one. A missing or
        unreadable folder is False.
    """
    base = Path(normalize_folder(folder))
    if not base.is_dir():
        return False
    if (base / ".git").exists():
        return True
    try:
        children = [child for child in base.iterdir() if child.is_dir()]
    except OSError:
        return False
    for child in children:
        if child.name.startswith("."):
            continue
        if (child / ".git").exists():
            return True
    return False


def default_uncategorized_folder(*, logger: Any = None) -> str | None:
    """Return ``~/projects`` when it holds repositories, else ``None``.

    Args:
        logger: Optional debug logger for a best-effort diagnostic.

    Returns:
        The absolute projects root, or ``None`` when it does not exist or has
        no repository in it (the caller then asks the user for a folder).
    """
    root = normalize_folder(DEFAULT_PROJECTS_ROOT)
    if folder_contains_repo(root):
        return root
    if logger is not None:
        logger.file_log(
            "info", "uncategorized_send.py:default_root_unusable", path=root
        )
    return None


def resolve_uncategorized_folder(
    path: str | Path | None = None, *, logger: Any = None
) -> str | None:
    """Return the folder an uncategorized send should launch in.

    Preference order: the remembered folder (when it still exists), then the
    ``~/projects`` default when it holds repositories, then ``None`` — meaning
    the caller must open the folder picker.

    Args:
        path: Optional explicit settings file path.
        logger: Optional debug logger for a best-effort diagnostic.

    Returns:
        An absolute folder path, or ``None`` when nothing usable is known.
    """
    remembered = read_uncategorized_folder(path, logger=logger)
    if remembered is not None:
        if os.path.isdir(remembered):
            return remembered
        if logger is not None:
            logger.file_log(
                "info", "uncategorized_send.py:remembered_folder_missing",
                folder=remembered,
            )
    return default_uncategorized_folder(logger=logger)


def _dialog_command(binary: str, path: str, start: str | None) -> list[str]:
    """Return the argv running ``binary`` as a directory chooser.

    Args:
        binary: Base name of the dialog program (``zenity``/``yad``/``kdialog``).
        path: Absolute path of that program.
        start: Folder the chooser opens in, or ``None`` for the tool default.

    Returns:
        The argument list to execute.
    """
    if binary == "kdialog":
        return [path, "--title", _DIALOG_TITLE, "--getexistingdirectory",
                start or os.path.expanduser("~")]
    command = [path, "--title", _DIALOG_TITLE, "--directory"]
    command.append("--file" if binary == "yad" else "--file-selection")
    if start:
        # A trailing separator makes zenity/yad open *inside* the folder
        # instead of preselecting it in the parent listing.
        command.append(f"--filename={os.path.join(start, '')}")
    return command


def choose_folder_dialog(
    *, start: str | None = None, logger: Any = None
) -> str | None:
    """Open a desktop folder-chooser window and return the chosen folder.

    Tries zenity, then yad, then kdialog, and blocks until the user answers
    (bounded by :data:`_DIALOG_TIMEOUT_SECONDS`).

    Args:
        start: Folder the chooser should open in, when known.
        logger: Optional debug logger for a best-effort diagnostic.

    Returns:
        The absolute selected folder, or ``None`` when the user cancelled, no
        dialog binary is installed, or the selection is not a directory.
    """
    for binary in ("zenity", "yad", "kdialog"):
        path = shutil.which(binary)
        if not path:
            continue
        command = _dialog_command(binary, path, start)
        if logger is not None:
            logger.file_log(
                "info", "uncategorized_send.py:folder_dialog_open", tool=binary
            )
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=_DIALOG_TIMEOUT_SECONDS,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as error:
            if logger is not None:
                logger.file_log(
                    "warning",
                    "uncategorized_send.py:folder_dialog_failed",
                    tool=binary,
                    reason=type(error).__name__,
                )
            return None
        if completed.returncode != 0:
            if logger is not None:
                logger.file_log(
                    "info",
                    "uncategorized_send.py:folder_dialog_cancelled",
                    tool=binary,
                )
            return None
        selection = (completed.stdout or "").strip().splitlines()
        chosen = normalize_folder(selection[0]) if selection else ""
        if not chosen or not os.path.isdir(chosen):
            if logger is not None:
                logger.file_log(
                    "warning",
                    "uncategorized_send.py:folder_dialog_invalid",
                    tool=binary,
                    selection=chosen,
                )
            return None
        if logger is not None:
            logger.file_log(
                "info",
                "uncategorized_send.py:folder_dialog_chosen",
                tool=binary,
                folder=chosen,
            )
        return chosen
    if logger is not None:
        logger.file_log("warning", "uncategorized_send.py:no_folder_dialog_tool")
    return None


def pick_and_remember_folder(
    path: str | Path | None = None, *, start: str | None = None, logger: Any = None
) -> str | None:
    """Ask the user for a folder and remember it for the next send.

    Args:
        path: Optional explicit settings file path.
        start: Folder the chooser opens in; defaults to the currently resolved
            folder so "change folder" starts where the last send would go.
        logger: Optional debug logger.

    Returns:
        The chosen absolute folder, or ``None`` when the user cancelled (the
        previously remembered folder is then left untouched).
    """
    opening = start or resolve_uncategorized_folder(path, logger=logger)
    chosen = choose_folder_dialog(start=opening, logger=logger)
    if chosen is None:
        return None
    try:
        return write_uncategorized_folder(chosen, path, logger=logger)
    except OSError as error:
        # The send itself can still proceed with the chosen folder; only the
        # "remembered" part failed, so report it and keep going.
        if logger is not None:
            logger.file_log(
                "warning",
                "uncategorized_send.py:folder_not_persisted",
                folder=chosen,
                reason=type(error).__name__,
            )
        return chosen
