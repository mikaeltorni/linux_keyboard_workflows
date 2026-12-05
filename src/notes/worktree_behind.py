"""Compatibility imports for ACC-owned worktree lag calculation and caching.

Notes keeps its existing prime/peek/put API and badge rendering. Git probes and
cache maintenance live in Agent Command Center, which must be installed first.
The loader prefers its installed module and supports a source checkout through
AGENT_COMMAND_CENTER_DIR (default: ~/projects/agent_command_center).
"""

from __future__ import annotations

import importlib.util
import os
import sys
from collections.abc import Iterable
from pathlib import Path
from types import ModuleType

from ..debug_logger import get_logger, log_call

logger = get_logger(__name__, "phrase_automation.log")


def _acc_module_paths() -> tuple[Path, ...]:
    """Return installed and explicitly configured/default ACC source paths."""
    source = Path(os.environ.get("AGENT_COMMAND_CENTER_DIR") or
                  Path.home() / "projects" / "agent_command_center").expanduser()
    return (Path.home() / ".local/bin/worktree_behind.py",
            source / "scripts/worktree_behind.py")


@log_call(logger)
def _load_acc_module(paths: Iterable[Path]) -> ModuleType:
    """Load ACC's module with its sibling imports, without retaining sys.path edits.

    Args:
        paths: Candidate module files, in preference order. Tests provide a
            temporary installation instead of relying on the user's home.

    Raises:
        ImportError: ACC is absent or does not provide its public lag API.
    """
    for path in paths:
        if not path.is_file():
            continue
        name = "_phrase_automation_acc_worktree_behind"
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is None or spec.loader is None:
            continue
        module = importlib.util.module_from_spec(spec)
        # ACC is installed as sibling Python modules beside the dispatcher.
        # Only import-time dependency resolution needs this search directory.
        sys.path.insert(0, str(path.parent))
        sys.modules[name] = module
        try:
            spec.loader.exec_module(module)
            if not all(hasattr(module, attr) for attr in
                       ("compute_behind_count", "WorktreeBehindCache")):
                raise ImportError("ACC module lacks its worktree lag API")
        except (ImportError, OSError) as error:
            sys.modules.pop(name, None)
            logger.warning("ACC worktree module unavailable path=%s error=%s", path, error)
            continue
        finally:
            sys.path.pop(0)
        logger.info("Using ACC worktree lag module path=%s", path)
        return module
    raise ImportError("Install Agent Command Center before Phrase Automation "
                      "(or set AGENT_COMMAND_CENTER_DIR to its checkout).")


_acc = _load_acc_module(_acc_module_paths())
compute_behind_count = _acc.compute_behind_count
WorktreeBehindCache = _acc.WorktreeBehindCache
__all__ = ["compute_behind_count", "WorktreeBehindCache"]
