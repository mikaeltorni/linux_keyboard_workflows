"""Questions about shortcuts, answered by the native library."""
from collections.abc import Iterable
from dataclasses import asdict
from pathlib import Path
import sys

from . import native
from .hotkey_binding import HotkeyBinding


def suggest_sequence(name: str, reserved: Iterable[str]) -> str | None:
    """Choose short free keys for a folder.

    Parameters: name - folder name; reserved - keys in use.
    Returns: the keys, or None when none are free.
    """
    print(f"name={name} reserved={reserved}", file=sys.stderr)
    result = native.call("suggest_sequence", name=name, reserved=list(reserved))
    print(result, file=sys.stderr)
    return result


def sequence_conflicts(sequence: str, reserved: Iterable[str]) -> bool:
    """Report whether typing one sequence would trigger or block another.

    Parameters: sequence - new keys; reserved - keys in use.
    Returns: True when either one starts with the other.
    """
    print(f"sequence={sequence} reserved={reserved}", file=sys.stderr)
    result = native.call("sequence_conflicts", sequence=sequence, reserved=list(reserved))
    print(result, file=sys.stderr)
    return result


def format_command_list(bindings: list[HotkeyBinding]) -> str:
    """Lay out shortcuts under their groups.

    Parameters: bindings - shortcuts to list.
    Returns: the text.
    """
    print(f"bindings={len(bindings)}", file=sys.stderr)
    result = native.call("list_shortcuts", bindings=[asdict(binding) for binding in bindings])
    print(result, file=sys.stderr)
    return result


def bind_directory(
    sequence: str, path: str, config_path: str | Path, *, replace: bool = False, restart: bool = True,
    commit: bool = True,
) -> int:
    """Add a folder shortcut to a configuration file.

    Parameters: sequence - keys; path - folder; config_path - file to change; replace - overwrite an
        existing shortcut; restart - restart the service; commit - commit the file.
    Returns: 0 when saved, 1 when the shortcut is refused, 2 when the file is unusable.
    """
    print(
        f"sequence={sequence} path={path} config_path={config_path} replace={replace} restart={restart} "
        f"commit={commit}", file=sys.stderr,
    )
    outcome = native.call(
        "bind_folder", sequence=sequence.strip().lower(), path=path, config=str(config_path), replace=replace,
        keep_service=not restart, keep_uncommitted=not commit,
    )
    if outcome["message"]:
        print(outcome["message"], file=sys.stderr)
    result = outcome["code"]
    print(result, file=sys.stderr)
    return result
