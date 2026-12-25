"""A stand-in for the ``gh`` program, so that tests never contact GitHub."""

import os
import sys
from pathlib import Path

# Folder patterns and their visibility, such as "pub*=PUBLIC *=PRIVATE".
VISIBILITY = "GH_STUB_VISIBILITY"
# JSON answer of the repository API.
API = "GH_STUB_API"
# File that records the folder and operands of every call.
LOG = "GH_STUB_LOG"

PROGRAM = """#!/bin/sh
set -f
folder=${PWD##*/}
[ -z "$GH_STUB_LOG" ] || echo "$folder $*" >> "$GH_STUB_LOG"
case "$1" in
    api) [ -n "$GH_STUB_API" ] && printf '%s' "$GH_STUB_API" && exit 0 ;;
    repo)
        for rule in $GH_STUB_VISIBILITY; do
            case "$folder" in ${rule%%=*}) echo "${rule#*=}"; exit 0 ;; esac
        done ;;
esac
echo "offline" >&2
exit 1
"""


def install(folder: Path) -> str:
    """Write the stand-in program.

    Parameters: folder - new folder for the program.
    Returns: a PATH that finds it first.
    """
    print(f"folder={folder}", file=sys.stderr)
    folder.mkdir(parents=True, exist_ok=True)
    program = folder / "gh"
    program.write_text(PROGRAM, encoding="utf-8")
    program.chmod(0o755)
    result = f"{folder}{os.pathsep}{os.environ['PATH']}"
    print(result, file=sys.stderr)
    return result


def set_visibility(rules: str) -> None:
    """Choose what GitHub reports until the test ends.

    Parameters: rules - folder patterns with their visibility; an empty text makes gh fail.
    Returns: None.
    """
    print(f"rules={rules}", file=sys.stderr)
    os.environ[VISIBILITY] = rules
    print(None, file=sys.stderr)
