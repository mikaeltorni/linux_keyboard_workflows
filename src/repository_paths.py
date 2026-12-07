"""Compatibility paths for existing checkouts of renamed MT Stack owners."""

from pathlib import Path
import sys

ACC_OWNER = "linux_agent_command_center"
FORMER_CHECKOUTS = {
    ACC_OWNER: "agent_command_center",
    "linux_coding_agents_status_bar": "claude_code_status_bar",
}


def checkout_candidates(path: Path) -> tuple[Path, ...]:
    """Return canonical and recognized former directories under one parent.

    Parameters: path - canonical checkout path.
    Returns: ordered checkout paths, canonical first.
    """
    print(f"path={path}", file=sys.stderr)
    former = FORMER_CHECKOUTS.get(path.name)
    result = (path, path.with_name(former)) if former else (path,)
    print(result, file=sys.stderr)
    return result
