"""Lazy access to the facade module that a split sibling module belongs to."""

from __future__ import annotations

import functools
import importlib
from types import ModuleType
from typing import Callable


def facade_loader(package: str, name: str) -> Callable[[], ModuleType]:
    """Return a callable that imports a facade module when it is called.

    Importing on call avoids an import cycle, and looking names up on the
    facade keeps monkeypatching the facade module effective in its siblings.

    Parameters: package - ``__package__`` of the calling module; name - facade
        module name inside that package.
    Returns: a zero-argument callable returning the facade module.
    """
    # No trace here: this runs at import time in every split module.
    return functools.partial(importlib.import_module, f"{package}.{name}")
