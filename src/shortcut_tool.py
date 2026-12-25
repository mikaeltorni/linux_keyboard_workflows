"""Questions about shortcuts for the native ``kbw-shortcuts`` program."""

from collections.abc import Iterable
from dataclasses import asdict
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

from .hotkey_binding import HotkeyBinding

PROGRAM = Path(__file__).resolve().parents[1] / "dist" / "kbw-shortcuts"
_TIMEOUT_SECONDS = 15


def ask(op: str, **fields: Any) -> Any:
    """Send one question to the native program.

    Parameters: op - operation name; fields - its values.
    Returns: the decoded answer; raises ValueError with the program's message when it refuses
        and OSError when it is not built.
    """
    print(f"op={op} fields={sorted(fields)}", file=sys.stderr)
    done = subprocess.run(
        [str(PROGRAM)], input=json.dumps({"op": op, **fields}), capture_output=True,
        encoding="utf-8", timeout=_TIMEOUT_SECONDS, check=False,
    )
    if done.returncode:
        raise ValueError(done.stderr.strip())
    result = json.loads(done.stdout)
    print(f"result=<{len(done.stdout)} characters>", file=sys.stderr)
    return result


def suggest_sequence(name: str, reserved: Iterable[str]) -> str | None:
    """Choose short free keys for a folder.

    Parameters: name - folder name; reserved - keys in use.
    Returns: the keys, or None when none are free.
    """
    print(f"name={name} reserved={reserved}", file=sys.stderr)
    result = ask("suggest", name=name, reserved=list(reserved))
    print(result, file=sys.stderr)
    return result


def sequence_conflicts(sequence: str, reserved: Iterable[str]) -> bool:
    """Report whether typing one sequence would trigger or block another.

    Parameters: sequence - new keys; reserved - keys in use.
    Returns: True when either one starts with the other.
    """
    print(f"sequence={sequence} reserved={reserved}", file=sys.stderr)
    result = ask("conflicts", sequence=sequence, reserved=list(reserved))
    print(result, file=sys.stderr)
    return result


def format_command_list(bindings: list[HotkeyBinding]) -> str:
    """Lay out shortcuts under their groups.

    Parameters: bindings - shortcuts to list.
    Returns: the text.
    """
    print(f"bindings={len(bindings)}", file=sys.stderr)
    result = ask("list", bindings=[asdict(binding) for binding in bindings])
    print(result, file=sys.stderr)
    return result


def bind_directory(sequence: str, path: str, config_path: str | Path, *options: str) -> int:
    """Add a folder shortcut to a configuration file.

    Parameters: sequence - keys; path - folder; config_path - file to change;
        options - ``--replace``, ``--no-restart`` or ``--no-auto-commit``.
    Returns: 0 when saved, 1 when the shortcut is refused, 2 when the file is unusable.
    """
    print(f"sequence={sequence} path={path} config_path={config_path} options={options}", file=sys.stderr)
    result = subprocess.run(
        [str(PROGRAM), "bind", "--sequence", sequence, "--path", path, "--config", str(config_path), *options],
        timeout=60, check=False,
    ).returncode
    print(result, file=sys.stderr)
    return result
