"""Revalidate a code match before leaving review or opening a file."""

from dataclasses import dataclass, field
from pathlib import Path

from .cursor import launch_cursor


@dataclass(frozen=True)
class Location:
    """A numbered line witnessed in the displayed source."""

    root: Path
    path: str
    line: int
    quote: str = field(repr=False)


def require_file(root, name):
    """Reject absolute paths, traversal, links and non-files.
    Parameters: root - canonical checkout, name - relative inventory path.
    Returns: the existing physical file.
    """
    print(f"{root=} {name=}")
    path = root / name
    if (not name or Path(name).is_absolute() or ".." in Path(name).parts
            or path.resolve() != path or not path.is_file()):
        raise ValueError("Invalid source file")
    print(path)
    return path


def require_location(hit):
    """Require the same nonempty line in the same file.
    Parameters: hit - proposed source match.
    Returns: verified file path.
    """
    print(f"{hit=}")
    path = require_file(hit.root, hit.path)
    lines = path.read_text(encoding="utf-8").splitlines()
    if (type(hit.line) is not int or not 1 <= hit.line <= len(lines)
            or not hit.quote.strip() or lines[hit.line - 1].strip() != hit.quote.strip()):
        raise ValueError("Source line no longer matches")
    print(path)
    return path


def open_location(hit, review=None):
    """Use the review suspension flow when a review is still open.
    Parameters: hit - verified match to revisit, review - optional review controller.
    Returns: None.
    """
    print(f"{hit=} {review=}")
    path = require_location(hit)
    if review is None or not review.open_located_line(path, hit.line):
        launch_cursor(path, hit.line)
    print(None)
