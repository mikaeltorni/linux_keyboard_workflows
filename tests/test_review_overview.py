"""Public overlay checks for single and batch reviews."""

import pytest
from evdev import ecodes

from src.notes.project_unpushed import UnpushedPushCandidate
from src.overlay.notes_display import notes_overlay_markup
from tests.test_code_review_controller import _controller


@pytest.mark.parametrize("position", [None, (1, 34)])
def test_review_context(tmp_path, position):
    """Keep the review scope and destination together above the selected file.

    Parameters: tmp_path - isolated checkout; position - optional batch progress.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} position={position}")
    controller, overlay, _, repo, *_ = _controller(tmp_path)
    repo.load_unpushed_workspace = lambda *args, **kwargs: repo.workspace
    candidate = UnpushedPushCandidate(
        str(tmp_path), "Demo", "owner/demo", 3, "private", (),
        branch_name="feature/review", push_remote="origin", push_ref="refs/heads/main",
    )
    controller.open_for_unpushed_project(
        candidate, batch_position=position, on_push=lambda item: None,
        on_reviewed=lambda item: None, on_close=lambda: None,
    )
    plain, _ = notes_overlay_markup(overlay.last_text())
    title = "Queued review 1/34" if position else "Single review"
    assert f"{title} · Demo" in plain.splitlines()[0]
    assert "feature/review → origin:main" in plain.splitlines()[0]
    assert "owner/demo" in plain and str(tmp_path) in plain
    assert "src/a.py" in plain
    print(None)
