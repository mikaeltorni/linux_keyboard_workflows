"""Read cached X11 output geometry without triggering display detection.

Use ``--current --query``: monitor enumeration (``--listmonitors`` and
``--listactivemonitors``) still probes NVIDIA outputs even with ``--current``.
All in-session query callers share this argv builder and geometry parser.
"""

from __future__ import annotations

import re


_CONNECTED_GEOMETRY = re.compile(
    r"^\S+ connected (?P<primary>primary )?"
    r"(?P<width>\d+)x(?P<height>\d+)(?P<x>[+-]\d+)(?P<y>[+-]\d+)"
)


def xrandr_current_argv(*args: str) -> list[str]:
    """Return cached RandR query argv, optionally followed by query flags.

    Args:
        args: Query flags such as ``--query``. Monitor-enumeration flags do
            not honor the no-hardware-probe guarantee and must not be used.
    """
    return ["xrandr", "--current", *args]


def cached_monitor_geometry(
    output: str, *, fallback: bool = False,
) -> tuple[int, int, int, int] | None:
    """Parse cached query output into primary (x, y, width, height).

    Args:
        output: Captured ``xrandr --current --query`` stdout.
        fallback: Use the first active output if no primary is marked.

    Disconnected and disabled outputs, mode rows and the root bounding box
    are ignored. Geometry already reflects rotation and may have signed offsets.
    """
    first = None
    for line in output.splitlines():
        match = _CONNECTED_GEOMETRY.match(line)
        if match is None:
            continue
        geometry = (
            int(match.group("x")), int(match.group("y")),
            int(match.group("width")), int(match.group("height")),
        )
        if match.group("primary"):
            return geometry
        if first is None:
            first = geometry
    return first if fallback else None
