"""Read cached X11 output geometry without triggering display detection.

Use ``--current --query``: monitor enumeration (``--listmonitors`` and
``--listactivemonitors``) still probes NVIDIA outputs even with ``--current``.
All in-session query callers share this argv builder and geometry parser.
"""

from __future__ import annotations

import re
from typing import NamedTuple


_CONNECTED_GEOMETRY = re.compile(
    r"^\S+ connected (?P<primary>primary )?"
    r"(?P<width>\d+)x(?P<height>\d+)(?P<x>[+-]\d+)(?P<y>[+-]\d+)"
)

# Same line shape plus the connector name, for callers that enumerate every
# active output instead of only the primary one.
_CONNECTED_OUTPUT = re.compile(
    r"^(?P<name>\S+) connected (?P<primary>primary )?"
    r"(?P<width>\d+)x(?P<height>\d+)(?P<x>[+-]\d+)(?P<y>[+-]\d+)"
)


class ConnectedOutput(NamedTuple):
    """One active connected output from cached RandR state.

    Fields: name - connector name (e.g. ``DP-3``); primary - True when the
    output is marked primary; x, y - global screen position; width, height -
    active geometry in pixels, already reflecting rotation.
    """

    name: str
    primary: bool
    x: int
    y: int
    width: int
    height: int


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


def cached_connected_outputs(output: str) -> list[ConnectedOutput]:
    """Parse cached query output into every active connected output.

    Parameters: output - captured ``xrandr --current --query`` stdout.
    Returns: ConnectedOutput entries in output order; empty when none match.
    """
    print(f"output={output}")
    outputs = []
    for line in output.splitlines():
        match = _CONNECTED_OUTPUT.match(line)
        if match is None:
            continue
        outputs.append(
            ConnectedOutput(
                name=match.group("name"),
                primary=bool(match.group("primary")),
                x=int(match.group("x")),
                y=int(match.group("y")),
                width=int(match.group("width")),
                height=int(match.group("height")),
            )
        )
    print(outputs)
    return outputs
