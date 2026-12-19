"""Tests for lossless JSON notes persistence and legacy migration.

This module is a thin facade over the SRP split of tests/test_notes_store.py: tests live in tests/test_notes_store_<area>.py and shared helpers in tests/test_notes_store_support*.py. Every original top-level name is re-exported below; __test__ = False keeps pytest from collecting the re-exports twice."""

__test__ = False  # tests live in the sibling modules re-exported below

from tests.test_notes_store_support import *  # noqa: F401,F403
from tests.test_notes_store_support import _local, _seed_active, _store, _stored_note  # noqa: F401
from tests.test_notes_store_move import *  # noqa: F401,F403
from tests.test_notes_store_update import *  # noqa: F401,F403
from tests.test_notes_store_add import *  # noqa: F401,F403
from tests.test_notes_store_newer import *  # noqa: F401,F403
from tests.test_notes_store_workspace import *  # noqa: F401,F403
from tests.test_notes_store_toggle import *  # noqa: F401,F403
from tests.test_notes_store_pin import *  # noqa: F401,F403
from tests.test_notes_store_done import *  # noqa: F401,F403
from tests.test_notes_store_version import *  # noqa: F401,F403
from tests.test_notes_store_project import *  # noqa: F401,F403
from tests.test_notes_store_unknown import *  # noqa: F401,F403
from tests.test_notes_store_set import *  # noqa: F401,F403
from tests.test_notes_store_priority import *  # noqa: F401,F403
from tests.test_notes_store_remove import *  # noqa: F401,F403
from tests.test_notes_store_merge import *  # noqa: F401,F403
from tests.test_notes_store_tag import *  # noqa: F401,F403
from tests.test_notes_store_duplicate import *  # noqa: F401,F403
from tests.test_notes_store_group import *  # noqa: F401,F403
from tests.test_notes_store_chain import *  # noqa: F401,F403
from tests.test_notes_store_browse import *  # noqa: F401,F403
from tests.test_notes_store_sort import *  # noqa: F401,F403
from tests.test_notes_store_misc1 import *  # noqa: F401,F403
from tests.test_notes_store_misc2 import *  # noqa: F401,F403
