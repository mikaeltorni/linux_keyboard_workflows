"""Append a change_directory binding to the active hotkey config.

CLI entry point for §+Page Up bind-directory overlay submits. Validates prefix
conflicts against the merged binding set (configured plus auto-generated project
bindings) before appending to the JSON file and optionally restarting the user
service.

Usage:
    uv run python scripts/bind_directory.py --sequence loqw --path /tmp/example \\
        --config /path/to/default.json --no-restart
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.debug_logger import get_logger, log_call
from src.feature_flags import FeatureFlags
from src.hotkey.config_loader import HotkeyConfigLoader
from src.sequence_generator import SequenceGenerator

SERVICE_NAME = "phrase-automation-tmux.service"
logger = get_logger("bind_directory", "bind_directory.log")


@log_call(logger)
def bind_directory(
    sequence: str,
    path: str,
    config_path: str | Path,
    *,
    no_restart: bool = False,
    replace: bool = False,
    auto_commit: bool = False,
    feature_flags: FeatureFlags | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> int:
    """Append a ``change_directory`` binding and optionally restart the service.

    Args:
        sequence: Shorthand typed after the § prefix (for example ``loqw``).
        path: Directory path to bind (must exist).
        config_path: JSON config file to mutate.
        no_restart: When True, skip the systemd user-service restart (for tests).
        replace: When True, overwrite an existing binding with the same sequence
            or path in the config file instead of rejecting it as a duplicate.
            Prefix conflicts against other sequences are still rejected.
        auto_commit: When True, stage only the mutated config file and commit it
            to the owning git repository after a successful write. The change is
            never pushed. Failures are logged and non-fatal.
        feature_flags: Optional feature flags forwarded to the config loader.
        runner: Subprocess runner used for git interaction (injectable for tests).

    Returns:
        ``0`` on success, ``1`` on validation failure, ``2`` on I/O failure.
    """
    normalized_sequence = (sequence or "").strip().lower()
    if not normalized_sequence:
        logger.error("bind_directory rejected empty sequence")
        return 1

    expanded_path = os.path.expanduser(os.path.expandvars(path))
    if not os.path.isdir(expanded_path):
        logger.error("bind_directory rejected missing directory: %s", expanded_path)
        return 1

    resolved_config = Path(config_path)
    if not resolved_config.is_absolute():
        resolved_config = PROJECT_ROOT / resolved_config

    loader = HotkeyConfigLoader(feature_flags=feature_flags, logger=None)
    merged_config = loader.load(str(resolved_config))
    reserved_sequences = {binding.sequence for binding in merged_config.bindings}
    generator = SequenceGenerator(logger=None)

    is_duplicate_sequence = normalized_sequence in reserved_sequences
    if is_duplicate_sequence and not replace:
        logger.error(
            "bind_directory rejected duplicate sequence: %s",
            normalized_sequence,
        )
        return 1

    try:
        data = _read_config_file(resolved_config)
    except OSError as error:
        logger.error("bind_directory failed to read config %s: %s", resolved_config, error)
        return 2

    bindings = data.get("bindings")
    if not isinstance(bindings, list):
        bindings = []
        data["bindings"] = bindings

    # Detect existing file entries that conflict with the new binding: either the
    # same sequence or the same path. Both create duplicate entries we must not
    # allow unless the caller explicitly requested a replace.
    same_sequence_indices = {
        index
        for index, entry in enumerate(bindings)
        if isinstance(entry, dict) and entry.get("sequence") == normalized_sequence
    }
    same_path_indices = {
        index
        for index, entry in enumerate(bindings)
        if isinstance(entry, dict) and entry.get("path") == expanded_path
    }
    conflicting_indices = same_sequence_indices | same_path_indices

    if conflicting_indices and not replace:
        logger.error(
            "bind_directory rejected duplicate binding (sequence=%s path=%s) in %s",
            normalized_sequence,
            expanded_path,
            resolved_config,
        )
        return 1

    # Sequences removed by the replace so they no longer count toward prefix
    # conflict validation for the new sequence.
    removed_sequences = {
        bindings[index].get("sequence")
        for index in conflicting_indices
        if isinstance(bindings[index], dict)
    }

    # When replacing, ignore the entries being overwritten when checking prefix
    # conflicts against the remaining reserved sequences.
    conflict_set = reserved_sequences - removed_sequences if conflicting_indices else reserved_sequences
    if generator.has_prefix_conflict(normalized_sequence, conflict_set):
        logger.error(
            "bind_directory rejected prefix conflict for sequence: %s",
            normalized_sequence,
        )
        return 1

    if conflicting_indices:
        bindings = [
            entry
            for index, entry in enumerate(bindings)
            if index not in conflicting_indices
        ]
        data["bindings"] = bindings
        logger.info(
            "bind_directory replaced %d conflicting binding(s) for sequence=%s path=%s in %s",
            len(conflicting_indices),
            normalized_sequence,
            expanded_path,
            resolved_config,
        )

    new_binding: dict[str, Any] = {
        "sequence": normalized_sequence,
        "description": _default_description(expanded_path),
        "action": "change_directory",
        "path": expanded_path,
    }
    bindings.append(new_binding)

    try:
        resolved_config.write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    except OSError as error:
        logger.error("bind_directory failed to write config %s: %s", resolved_config, error)
        return 2

    logger.info(
        "bind_directory saved sequence=%s path=%s config=%s",
        normalized_sequence,
        expanded_path,
        resolved_config,
    )

    if auto_commit:
        replaced_count = len(conflicting_indices)
        _commit_config_change(
            resolved_config,
            _commit_message(normalized_sequence, expanded_path, replaced_count),
            runner=runner,
        )

    if not no_restart:
        restart_service()
    return 0


def _commit_message(sequence: str, path: str, replaced_count: int) -> str:
    """Return a conventional commit message describing the binding change."""
    action = "rebind" if replaced_count else "bind"
    suffix = f" (replaced {replaced_count})" if replaced_count else ""
    return f"chore(bind-directory): {action} {sequence} -> {path}{suffix}"


def _commit_config_change(
    config_path: Path,
    message: str,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> bool:
    """Stage only the config file and commit it. Never push. Non-fatal.

    Args:
        config_path: Config file that was mutated by the bind operation.
        message: Commit message describing the binding change.
        runner: Subprocess runner (injectable for tests).

    Returns:
        True when a commit was created (or nothing needed committing), False
        when a git step failed. Failures are logged and never propagate so a
        git problem cannot undo a successful config write.
    """
    cwd = config_path.parent
    add = runner(
        ["git", "add", "--", str(config_path)],
        cwd=cwd,
        text=True,
        capture_output=True,
        check=False,
    )
    if add.returncode != 0:
        logger.warning(
            "bind_directory git add failed for %s: %s",
            config_path,
            (add.stderr or "").strip(),
        )
        return False

    staged = runner(
        ["git", "diff", "--cached", "--quiet"],
        cwd=cwd,
        text=True,
        capture_output=True,
        check=False,
    )
    if staged.returncode == 0:
        return True

    commit = runner(
        ["git", "commit", "-m", message],
        cwd=cwd,
        text=True,
        capture_output=True,
        check=False,
    )
    if commit.returncode != 0:
        logger.warning(
            "bind_directory git commit failed for %s: %s",
            config_path,
            (commit.stderr or "").strip(),
        )
        return False

    logger.info("bind_directory committed %s: %s", config_path, message)
    return True


def _default_description(expanded_path: str) -> str:
    """Return a human-readable description derived from the bound directory."""
    name = Path(expanded_path).name.replace("_", " ").replace("-", " ").strip()
    return f"Open {name} directory" if name else "Open bound directory"


def _read_config_file(path: Path) -> dict[str, Any]:
    """Read the on-disk JSON config, falling back to loader defaults when missing."""
    try:
        with path.open("r", encoding="utf-8") as config_file:
            data = json.load(config_file)
            if isinstance(data, dict):
                return data
    except (OSError, json.JSONDecodeError) as error:
        logger.warning(
            "bind_directory could not read %s (%s); starting from defaults",
            path,
            error,
        )
    loader = HotkeyConfigLoader(logger=None)
    return loader._default_data()


def restart_service() -> None:
    """Restart the phrase-automation user service so new bindings load immediately."""
    try:
        result = subprocess.run(
            ["systemctl", "--user", "restart", SERVICE_NAME],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as error:
        logger.warning("bind_directory service restart failed: %s", error)
        return
    if result.returncode != 0:
        logger.warning(
            "bind_directory service restart exited %d: %s",
            result.returncode,
            (result.stderr or result.stdout or "").strip(),
        )
        return
    logger.info("bind_directory restarted %s", SERVICE_NAME)


def main(argv: list[str] | None = None) -> int:
    """Parse CLI arguments and run :func:`bind_directory`."""
    parser = argparse.ArgumentParser(
        description="Append a change_directory binding to the hotkey config.",
    )
    parser.add_argument("--sequence", required=True, help="Shorthand after § (e.g. loqw)")
    parser.add_argument("--path", required=True, help="Directory path to bind")
    parser.add_argument(
        "--config",
        required=True,
        help="JSON config file used by the running phrase-automation service",
    )
    parser.add_argument(
        "--no-restart",
        action="store_true",
        help="Skip systemctl restart (for tests)",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Overwrite an existing binding with the same sequence or path instead of rejecting it",
    )
    parser.add_argument(
        "--no-auto-commit",
        action="store_true",
        help="Skip staging and committing the config file change to git (default: commit, no push)",
    )
    args = parser.parse_args(argv)
    return bind_directory(
        sequence=args.sequence,
        path=args.path,
        config_path=args.config,
        no_restart=args.no_restart,
        replace=args.replace,
        auto_commit=not args.no_auto_commit,
    )


if __name__ == "__main__":
    raise SystemExit(main())