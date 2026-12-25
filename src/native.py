"""Call the native library inside this process.

``scripts/build_rust_tools.sh`` builds it from ``rust/``. A call needs no new
process and releases the interpreter lock while Rust works.
"""
from __future__ import annotations

import ctypes
import json
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

LIBRARY = Path(__file__).resolve().parents[1] / "dist" / "libkeyboard_workflows.so"


@lru_cache(maxsize=1)
def _load(path: Path) -> ctypes.CDLL:
    """Load the library once.

    Parameters: path - library file.
    Returns: the library with its functions declared; raises OSError when it is missing.
    """
    print(f"path={path}", file=sys.stderr)
    result = ctypes.CDLL(str(path))
    result.kbw_call.argtypes = [ctypes.c_char_p]
    # A plain pointer, because c_char_p would lose the address to release.
    result.kbw_call.restype = ctypes.c_void_p
    result.kbw_free.argtypes = [ctypes.c_void_p]
    result.kbw_free.restype = None
    print(result, file=sys.stderr)
    return result


def call(op: str, **arguments: Any) -> Any:
    """Run one native operation.

    Parameters: op - operation name; arguments - its JSON values.
    Returns: the decoded result; raises ValueError when the operation refuses
        and OSError when the library is not built.
    """
    print(f"op={op} arguments={sorted(arguments)}", file=sys.stderr)
    library = _load(LIBRARY)
    reply = library.kbw_call(json.dumps({"op": op, "arguments": arguments}).encode("ascii"))
    try:
        answer = json.loads(ctypes.string_at(reply))
    finally:
        library.kbw_free(reply)
    if "error" in answer:
        raise ValueError(answer["error"])
    result = answer["result"]
    print(f"result={type(result).__name__}", file=sys.stderr)
    return result
