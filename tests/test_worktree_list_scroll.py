"""Ctrl+wheel scrolling of the review overlay's worktree list."""

from dataclasses import replace

from evdev import ecodes
import pytest

from src.code_review.controller_constants import REVIEW_MAP_COLUMN_CHARS
from src.code_review.worktree_scroll import scroll_bar
from src.overlay.notes_display import notes_overlay_markup, text_display_width
from tests.test_code_review_controller_support import _controller, _workspace
from tests.test_event_router_notes_support import _event, _router, _wheel_event


def _open_review(tmp_path, count):
    """Open a routed review with one checkout per path.
    Parameters: tmp_path - isolated notes and checkouts; count - number of checkouts.
    Returns: the router, review controller and recording overlay.
    """
    print(f"tmp_path={tmp_path} count={count}")
    review, overlay, _, repo, *_ = _controller(tmp_path)
    paths = [tmp_path / f"repo-{index:03}" for index in range(count)]
    session = replace(review.session_provider()[0], tmux_name="acc-many",
                      review_worktrees=tuple(map(str, paths)))
    review.session_provider = lambda: [session]
    repo.completion_workspaces = {path: _workspace(path) for path in paths}
    review.open_for_title("acc-many", tmux_name="acc-many")
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review
    result = router, review, overlay
    print(result)
    return result


def _wheel(router, value, modifier=ecodes.KEY_LEFTCTRL):
    """Turn the wheel once with a modifier held.
    Parameters: router - event router; value - evdev wheel value; modifier - held key code.
    Returns: the route decision for the wheel event.
    """
    print(f"router={object.__repr__(router)} value={value} modifier={modifier}")
    router._modifiers.observe(_event(modifier, 1))
    result = router.route(_wheel_event(value))
    router._modifiers.observe(_event(modifier, 0))
    print(result)
    return result


def _list_cells(overlay):
    """Read the painted worktree column.
    Parameters: overlay - recording overlay.
    Returns: the plain list cells, heading first.
    """
    print(f"overlay={object.__repr__(overlay)}")
    plain = overlay.last_text()
    cells = [row.rsplit(" │ ", 1)[1] for row in plain.splitlines() if " │ " in row]
    start = next(index for index, cell in enumerate(cells) if "WORKTREES" in cell)
    result = cells[start:]
    print(result)
    return result


def test_ctrl_wheel_reaches_both_ends_of_the_list(tmp_path):
    """Scroll through every checkout without moving the diff or the selection.
    Parameters: tmp_path - isolated checkouts.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    router, review, overlay = _open_review(tmp_path, 60)
    assert "repo-000" in "\n".join(_list_cells(overlay))
    assert "repo-059" not in overlay.last_text()
    before = (review.line_index, review.file_index, review.workspace.root)
    height = len(_list_cells(overlay))
    text = "\n".join(_list_cells(overlay))
    seen = {index for index in range(60) if f"repo-{index:03}" in text}
    for _ in range(80):
        assert _wheel(router, -1) == (False, None, None)
        text = "\n".join(_list_cells(overlay))
        seen.update(index for index in range(60) if f"repo-{index:03}" in text)
        assert len(_list_cells(overlay)) == height
    assert seen == set(range(60))
    assert "repo-059" in text and "repo-000" not in text
    assert (review.line_index, review.file_index, review.workspace.root) == before
    # Notches past the end are not stored: one step back moves at once.
    at_end = _list_cells(overlay)
    _wheel(router, 1)
    assert _list_cells(overlay) != at_end
    for _ in range(80):
        _wheel(router, 1)
    assert "repo-000" in _list_cells(overlay)[1]
    print(None)


@pytest.mark.parametrize("code", [ecodes.KEY_DOWN, ecodes.KEY_RIGHT])
def test_selection_change_brings_the_list_back(tmp_path, code):
    """Follow the selected checkout or file again after scrolling away.
    Parameters: tmp_path - isolated checkouts; code - Ctrl+Down for a checkout, Right for a file.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} code={code}")
    router, review, overlay = _open_review(tmp_path, 60)
    for _ in range(80):
        _wheel(router, -1)
    assert "▶" not in "\n".join(_list_cells(overlay))
    review.handle_key(code, ctrl_down=code == ecodes.KEY_DOWN)
    assert "▶ repo-00" in "\n".join(_list_cells(overlay))
    print(None)


@pytest.mark.parametrize("count, modifier", [
    (60, ecodes.KEY_LEFTSHIFT),  # Shift keeps its old meaning
    (1, ecodes.KEY_LEFTCTRL),  # no worktree list to scroll
])
def test_other_wheel_steps_still_reach_the_diff(tmp_path, monkeypatch, count, modifier):
    """Leave every other wheel gesture on the diff's own key route.
    Parameters: tmp_path - isolated checkouts; monkeypatch - records review keys;
        count - number of checkouts; modifier - held key code.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} count={count} modifier={modifier}")
    router, review, _ = _open_review(tmp_path, count)
    keys = []
    monkeypatch.setattr(review, "handle_key", lambda code, **held: keys.append((code, held)))
    _wheel(router, -1, modifier)
    ctrl = modifier == ecodes.KEY_LEFTCTRL
    assert keys == [(ecodes.KEY_DOWN, {"shift_down": not ctrl, "ctrl_down": ctrl, "alt_down": False})]
    print(None)


@pytest.mark.parametrize("total, height", [(11, 10), (241, 77), (5000, 40)])
def test_scroll_bar_tracks_the_visible_part(total, height):
    """Keep the thumb proportional, whole and at an end only when the list is.
    Parameters: total - all list rows; height - visible rows.
    Returns: None.
    """
    print(f"total={total} height={height}")
    starts = []
    for offset in range(total - height + 1):
        bar = "".join(scroll_bar(offset, total, height))
        assert len(bar) == height
        assert bar.strip("│") == "█" * max(1, height * height // total)
        starts.append(bar.index("█"))
    assert starts == sorted(starts)
    assert starts[0] == 0 and bar.endswith("█")
    print(None)


def test_scroll_bar_is_aligned_at_the_right_edge(tmp_path):
    """Paint the bar in one column of the list and move it with the wheel.
    Parameters: tmp_path - isolated checkouts.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    router, _, overlay = _open_review(tmp_path, 60)

    def bar():
        """Read the bar column of the painted list.
        Parameters: none.
        Returns: the bar from top to bottom.
        """
        print("parameters=none")
        cells = [notes_overlay_markup(cell)[0] for cell in _list_cells(overlay)[1:]]
        assert {text_display_width(cell) for cell in cells} == {REVIEW_MAP_COLUMN_CHARS}
        result = "".join(cell[-1] for cell in cells)
        print(result)
        return result

    top = bar()
    assert top.startswith("█") and top.endswith("│")
    for _ in range(80):
        _wheel(router, -1)
    bottom = bar()
    assert bottom.startswith("│") and bottom.endswith("█")
    print(None)


def test_short_list_has_no_scroll_bar(tmp_path):
    """Leave a list that fits without a bar or a scroll hint.
    Parameters: tmp_path - isolated checkouts.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    router, _, overlay = _open_review(tmp_path, 2)
    before = overlay.last_text()
    assert "█" not in before and "Ctrl+wheel" not in "\n".join(_list_cells(overlay))
    _wheel(router, -1)
    assert overlay.last_text() == before
    print(None)


@pytest.mark.parametrize("count", [1, 3])
def test_ctrl_right_skips_only_the_current_worktree(tmp_path, count):
    """Route Ctrl+Right without checking more files or losing partial progress.
    Parameters: tmp_path - isolated reviews; count - number of checkouts in the overlay.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} count={count}")
    router, review, overlay = _open_review(tmp_path, count)
    review.handle_key(ecodes.KEY_RIGHT)
    assert review.reviewed_files == {"src/a.py"}
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    for index in range(1, count + 1):
        assert router.route(_event(ecodes.KEY_RIGHT, 1)) == (False, None, None)
        router.route(_event(ecodes.KEY_RIGHT, 2))
        router.route(_event(ecodes.KEY_RIGHT, 0))
        assert review.workspace.root == tmp_path / f"repo-{index % count:03}"
        assert not review.confirm_accept and not review.pending_completion
        if index < count:
            assert not review.reviewed_files and review.file_index == 0
            assert "Ctrl+→" in overlay.last_text()
    router.route(_event(ecodes.KEY_LEFTCTRL, 0))
    assert review.reviewed_files == {"src/a.py"} and review.file_index == 1
    print(None)


def test_right_continues_forward_before_returning_to_skipped_work(tmp_path):
    """Check each remaining file once, including a partially skipped checkout.
    Parameters: tmp_path - isolated review session.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    _, review, _ = _open_review(tmp_path, 3)
    review.repository.load_workspace = lambda path: replace(_workspace(path), files=())
    review.handle_key(ecodes.KEY_RIGHT)
    review.handle_key(ecodes.KEY_RIGHT, ctrl_down=True)
    for index in (1, 2):
        assert review.workspace.root == tmp_path / f"repo-{index:03}"
        for _ in range(2):
            review.handle_key(ecodes.KEY_RIGHT)
    assert review.workspace.root == tmp_path / "repo-000"
    assert review.file_index == 1 and review.reviewed_files == {"src/a.py"}
    review.handle_key(ecodes.KEY_RIGHT)
    assert review.confirm_accept and not review.pending_completion
    assert not review.repository.commits
    print(None)
