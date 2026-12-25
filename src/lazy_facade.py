"""Lazy access to the facade module that a split sibling module belongs to."""

from __future__ import annotations

import importlib
import sys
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
    full_name = f"{package}.{name}"
    modules = sys.modules

    def load() -> ModuleType:
        """Return the facade module, importing it when it is not loaded yet.

        Parameters: none.
        Returns: the facade module.
        """
        # No trace here: hot loops call this thousands of times a second.
        module = modules.get(full_name)
        if module is None or getattr(getattr(module, "__spec__", None), "_initializing", False):
            # The import system waits for another thread's unfinished import.
            return importlib.import_module(full_name)
        return module

    return load
