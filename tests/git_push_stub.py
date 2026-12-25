"""A stand-in for ``git push`` that records pushes; other Git commands are real."""

import json
import os
import shutil
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

PROGRAM = """#!/usr/bin/env python3
import json, os, sys
if sys.argv[1:2] != ["push"]:
    os.execv({git!r}, ["git", *sys.argv[1:]])
with open({log!r}, "a", encoding="utf-8") as log:
    log.write(json.dumps({{"cwd": os.getcwd(), "command": ["git", *sys.argv[1:]]}}) + "\\n")
error = {error!r}
if error:
    print(error, file=sys.stderr)
sys.exit(1 if error else 0)
"""


class RecordedPushes(Sequence):
    """Pushes seen so far, each with its ``cwd`` and ``command``."""

    def __init__(self, error: str = "") -> None:
        """Put the stand-in first on PATH; the test setup restores PATH afterwards.

        Parameters: self - record; error - message of a failing push, empty to succeed.
        Returns: None.
        """
        print(f"error={error}", file=sys.stderr)
        folder = Path(tempfile.mkdtemp(prefix="git-push-stub-"))
        self._log = folder / "pushes"
        program = folder / "git"
        program.write_text(
            PROGRAM.format(git=shutil.which("git"), log=str(self._log), error=error), encoding="utf-8"
        )
        program.chmod(0o755)
        os.environ["PATH"] = f"{folder}{os.pathsep}{os.environ['PATH']}"
        print(None, file=sys.stderr)

    def _read(self) -> list[dict]:
        """Read the record.

        Parameters: self - record.
        Returns: the pushes in order.
        """
        print("self=pushes", file=sys.stderr)
        lines = self._log.read_text(encoding="utf-8").splitlines() if self._log.exists() else []
        result = [json.loads(line) for line in lines]
        print(f"pushes={len(result)}", file=sys.stderr)
        return result

    def __len__(self) -> int:
        """Count the pushes.

        Parameters: self - record.
        Returns: their number.
        """
        print("self=pushes", file=sys.stderr)
        result = len(self._read())
        print(result, file=sys.stderr)
        return result

    def __getitem__(self, index):
        """Get a push.

        Parameters: self - record; index - its position or a slice.
        Returns: the push or pushes.
        """
        print(f"index={index}", file=sys.stderr)
        result = self._read()[index]
        print(result, file=sys.stderr)
        return result

    def __eq__(self, other) -> bool:
        """Compare with a list of pushes.

        Parameters: self - record; other - expected pushes.
        Returns: whether both hold the same pushes.
        """
        print(f"other={other}", file=sys.stderr)
        result = self._read() == list(other)
        print(result, file=sys.stderr)
        return result
