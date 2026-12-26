"""Public paging checks for reviews whose long lines wrap across pages."""

import os
from dataclasses import replace

import pytest
from evdev import ecodes

from src.code_review.resume import ReviewStateStore
from tests.test_code_review_controller import _controller, _paged_workspace


def _open_wrapped(tmp_path, words):
    """Open a review whose last first-page line wraps onto later pages.

    Parameters: tmp_path - isolated checkout; words - extra words on the wrapped line.
    Returns: the open controller, its overlay and the first file's page count.
    """
    print(f"tmp_path={tmp_path} words={words}")
    controller, overlay, _, repo, *_ = _controller(tmp_path)
    workspace = _paged_workspace(tmp_path, line_count=200)
    first, *others = workspace.files
    lines = list(first.lines)
    boundary = controller._visible_diff_rows() - 1
    lines[boundary] = lines[boundary]._replace(text="start" + " word" * words)
    first = replace(first, lines=tuple(lines))
    repo.workspace = replace(workspace, files=(first, *others))
    controller.open()
    result = controller, overlay, controller._page_count(first)
    print(f"pages={result[2]}")
    return result


@pytest.mark.parametrize("words", [60, 12000], ids=["crosses-boundary", "fills-pages"])
@pytest.mark.parametrize("key", [ecodes.KEY_RIGHT, ecodes.KEY_PAGEDOWN], ids=["right", "pagedown"])
def test_forward_key_shows_every_wrapped_page(tmp_path, words, key):
    """Advance one displayed page per key press, then check the file with Right.

    Parameters: tmp_path - isolated checkout; words - wrapped line length; key - paging key.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} words={words} key={key}")
    controller, overlay, pages = _open_wrapped(tmp_path, words)
    assert pages > (2 if words > 60 else 1)
    assert f"page 1/{pages}" in overlay.last_text()
    for page in range(2, pages + 1):
        controller.handle_key(key)
        assert f"page {page}/{pages}" in overlay.last_text()
        assert not controller.reviewed_files
    assert "Visit every page" not in overlay.last_text()
    controller.handle_key(ecodes.KEY_RIGHT)
    assert controller.reviewed_files == {"src/long_a.py"}
    assert controller.file_index == 1
    print(None)


def test_page_keys_return_through_wrapped_pages(tmp_path):
    """Page Up retraces the pages and Down still leaves a page-filling line.

    Parameters: tmp_path - isolated checkout.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, pages = _open_wrapped(tmp_path, 12000)
    for _ in range(pages - 1):
        controller.handle_key(ecodes.KEY_PAGEDOWN)
    for page in range(pages - 1, 0, -1):
        controller.handle_key(ecodes.KEY_PAGEUP)
        assert f"page {page}/{pages}" in overlay.last_text()
    controller.handle_key(ecodes.KEY_PAGEDOWN)
    selected = controller.line_index
    controller.handle_key(ecodes.KEY_DOWN)
    assert controller.line_index == selected + 1
    print(None)


def test_reopened_review_restores_progress_for_undecodable_name(tmp_path):
    """Closing frees the page layout, yet reopening keeps the read pages and place.

    Parameters: tmp_path - isolated checkout.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _, repo, *_ = _controller(tmp_path)
    controller.state_store = ReviewStateStore(tmp_path / "state.json")
    workspace = _paged_workspace(tmp_path, line_count=200)
    first, *others = workspace.files
    name = os.fsdecode(b"src/\xff.py")
    repo.workspace = replace(workspace, files=(replace(first, path=name), *others))
    controller.open()
    controller.handle_key(ecodes.KEY_PAGEDOWN)
    line = controller.line_index
    assert controller.visited_pages[name] == {0, 1}
    controller.close()
    controller.open()
    assert (controller.file_index, controller.line_index) == (0, line)
    assert controller.visited_pages[name] == {0, 1}
    assert "page 2/" in overlay.last_text()
    print(None)
