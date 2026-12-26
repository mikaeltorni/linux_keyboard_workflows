"""Check the saved review format, atomic writes and locking."""

import json
import os
from threading import Thread

import pytest

from src.code_review.models import ReviewPosition
from src.code_review.resume import ReviewStateStore

# Written by the earlier Python store for the two positions in `_positions`.
SAVED = (
    '[{"session_token": "t\\"\\\\", "worktree_path": "/r/caf\\udce9", "file_path": "\\u65e5\\ud83d\\ude00\\u007f\\u0001\\n", '
    '"line_index": 8, "reviewed_files": ["a", "\\\\udce9"], "visited_pages": [["a", [0, 1]], ["b", []]], "mode": "push", '
    '"branch": "main", "snapshot": "s", "review_base": "b", "page_size": 4, "session_path": "/s", "remaining_additions": 5, '
    '"remaining_deletions": 6}, {"session_token": "", "worktree_path": "/r/two", "file_path": "", "line_index": 0, '
    '"reviewed_files": [], "visited_pages": [], "mode": "", "branch": "", "snapshot": "", "review_base": "", "page_size": 0, '
    '"session_path": "", "remaining_additions": 0, "remaining_deletions": 0}]'
)


def _positions():
    """Build one unusual and one plain position.

    Parameters: none.
    Returns: positions, newest first.
    """
    print("parameters=none")
    result = (
        ReviewPosition('t"\\', os.fsdecode(b"/r/caf\xe9"), "日😀\x7f\x01\n", 8, ("a", "\\udce9"), (("a", (0, 1)), ("b", ())),
                       "push", "main", "s", "b", 4, "/s", 5, 6),
        ReviewPosition("", "/r/two", "", 0),
    )
    print(ascii(result))
    return result


def test_file_bytes_match_the_earlier_store(tmp_path):
    """Write and read the exact earlier format, and leave no other files.

    Parameters: tmp_path - private folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    store = ReviewStateStore(tmp_path / "new" / "state" / "review.json")
    for position in reversed(_positions()):
        store.save(position)
    assert json.dumps(json.loads(SAVED)) == SAVED
    assert store.path.read_text(encoding="utf-8") == SAVED
    assert store.positions() == _positions()
    assert store.path.stat().st_mode & 0o777 == 0o600
    assert store.path.parent.stat().st_mode & 0o777 == 0o700
    assert list(store.path.parent.iterdir()) == [store.path]
    for position in _positions():
        store.discard(position)
    assert not store.path.exists()
    print(None)


@pytest.mark.parametrize("extra, expected", [
    ({"line_index": "7"}, {"line_index": 7}),
    ({"line_index": -3, "page_size": 2.9}, {"page_size": 2}),
    ({"line_index": True, "mode": None}, {"line_index": 1}),
    ({"reviewed_files": [1, None, True]}, {"reviewed_files": ("1", "None", "True")}),
    ({"visited_pages": ["bad", ["a"], ["a", 3], ["b", ["2", -1]]]}, {"visited_pages": (("b", (2, 0)),)}),
    ({"line_index": "x"}, None),
    ({"line_index": [1]}, None),
    ({"visited_pages": [["a", [None]]]}, None),
    ({"reviewed_files": None}, None),
    ({"worktree_path": ""}, None),
    ({"worktree_path": "/a\0b"}, None),
    ({"worktree_path": 3}, None),
])
def test_damaged_records_do_not_hide_others(tmp_path, extra, expected):
    """Repair or skip one record while keeping the next.

    Parameters: tmp_path - private folder; extra - changed fields; expected - fields read, or None when skipped.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} extra={extra} expected={expected}")
    path = tmp_path / "review.json"
    path.write_text(json.dumps([{"worktree_path": "/a", **extra}, 4, {"worktree_path": "/b"}]))
    result = ReviewStateStore(path).positions()
    first = () if expected is None else (ReviewPosition(**{
        "session_token": "", "worktree_path": "/a", "file_path": "", "line_index": 0, **expected}),)
    assert result == (*first, ReviewPosition("", "/b", "", 0))
    print(None)


@pytest.mark.parametrize("content", [b"", b"{", b"\xff", b"null", b"3"])
def test_unreadable_files_are_empty_and_replaceable(tmp_path, content):
    """Treat a damaged file as empty and save over it.

    Parameters: tmp_path - private folder; content - file bytes.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} content={content}")
    store = ReviewStateStore(tmp_path / "review.json")
    store.path.write_bytes(content)
    assert store.positions() == () and store.load() is None
    store.save(_positions()[1])
    assert store.positions() == _positions()[1:]
    print(None)


def test_concurrent_saves_lose_nothing_and_readers_see_whole_files(tmp_path):
    """Save from several stores at once while reading.

    Parameters: tmp_path - private folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    path = tmp_path / "review.json"
    done, sizes, broken = [], [], []

    def write(worker):
        """Save and flush 20 positions.

        Parameters: worker - writer number.
        Returns: None.
        """
        print(f"worker={worker}")
        store = ReviewStateStore(path)
        for number in range(20):
            position = ReviewPosition("", f"/{worker}/{number}", "f" * 500, number)
            store.stage(position) if number % 2 else store.save(position)
            store.flush()
        done.append(worker)
        print(None)

    def read():
        """Parse the raw file until every writer ends.

        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        while len(done) < 6:
            try:
                sizes.append(len(json.loads(path.read_text())))
            except FileNotFoundError:
                continue
            except ValueError as error:
                broken.append(error)
        print(None)

    threads = [Thread(target=read), *(Thread(target=write, args=(worker,)) for worker in range(6))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    saved = {item.worktree_path for item in ReviewStateStore(path).positions()}
    assert saved == {f"/{worker}/{number}" for worker in range(6) for number in range(20)}
    assert not broken and sizes == sorted(sizes)
    assert list(tmp_path.iterdir()) == [path]
    print(None)


def test_failed_save_keeps_the_queue_and_file(tmp_path):
    """Keep a queued position until the folder is usable.

    Parameters: tmp_path - private folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    blocked = tmp_path / "state"
    blocked.write_text("a file")
    store = ReviewStateStore(blocked / "review.json")
    with pytest.raises(OSError):
        store.save(_positions()[1])
    store.stage(_positions()[1])
    store.flush()
    blocked.unlink()
    store.flush()
    assert store.positions() == _positions()[1:]
    print(None)
