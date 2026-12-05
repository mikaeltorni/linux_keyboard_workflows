"""Clone one URL from the desktop clipboard in a new Kitty terminal."""

import re
import subprocess
import sys
from pathlib import Path

from .output.clipboard_commands import ClipboardCommandExecutor
from .output.read_strategies import wayland, x11

# Git supports both scheme URLs and SCP-style SSH URLs. An SCP path may not
# begin with a colon because Git interprets the double colon as a helper.
REPOSITORY_URL = re.compile(
    r"(?:https?|ssh|git|ftps?)://[^/]+/.+"
    r"|file://(?:localhost)?/.+"
    r"|(?:[\w.+-]+@)?(?:[\w.-]+|\[[\da-f:]+\]):[^:].*",
    re.IGNORECASE,
)


def read_clipboard_url() -> str:
    """Read and normalize the desktop clipboard selection.

    Parameters: none.
    Returns: clipboard text with surrounding whitespace removed, or an empty string.
    """
    print("parameters=none")
    reader = ClipboardCommandExecutor().read_command
    for strategy in wayland.build_strategies(reader) + x11.build_strategies(reader):
        if strategy.name.endswith("-primary"):
            continue
        text = strategy.reader()
        if text is not None:
            # Clone URLs can include credentials. Keep the selection out of traces.
            print("clipboard URL read")
            return text
    print("clipboard unavailable")
    return ""


def require_repository_url(url: str) -> None:
    """Require a single Git clone URL in a supported transport syntax.

    Parameters: url - normalized clipboard text, which may include credentials.
    Returns: None. Raises ValueError when the clipboard does not contain a URL.
    """
    print("url=<clipboard text>")
    if (
        url.startswith("-")
        or any(character.isspace() or ord(character) < 32 or ord(character) == 127 for character in url)
        or not REPOSITORY_URL.fullmatch(url)
    ):
        raise ValueError("Copy a Git repository URL to the clipboard, then press §gcl again.")
    print(None)


def clone_repository(url: str) -> int:
    """Run an interactive clone into the user's projects directory.

    Parameters: url - normalized repository URL from the clipboard.
    Returns: the exit status from Git.
    """
    print("url=<clipboard text>")
    require_repository_url(url)
    projects = Path.home() / "projects"
    projects.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(["git", "clone", "--", url], cwd=projects, check=False)
    print(result.returncode)
    return result.returncode


def main() -> int:
    """Read the clipboard and show clone progress or an error in the terminal.

    Parameters: none.
    Returns: Git's exit code, 2 for invalid clipboard text, or 1 for OS errors.
    """
    print("parameters=none")
    try:
        status = clone_repository(read_clipboard_url())
    except ValueError as error:
        print(error, file=sys.stderr)
        status = 2
    except OSError as error:
        print(f"Git clone could not start: {error}", file=sys.stderr)
        status = 1
    print(status)
    return status


if __name__ == "__main__":
    sys.exit(main())
