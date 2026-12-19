"""Checked handoff from a model location to the existing editor flow."""

from unittest.mock import MagicMock

import pytest

from src.code_review.location import Location, open_location
from tests.test_code_review_controller import _controller


def test_open_location(tmp_path, monkeypatch):
    """Open only the exact current checkout line and preserve review progress.
    Parameters: tmp_path - checkout, monkeypatch - editor process substitutions.
    Returns: None.
    """
    print(f"{tmp_path=} {monkeypatch=}")
    (tmp_path / ".git").mkdir()
    file = tmp_path / "layout.css"
    file.write_text("body {\n  display: flex;\n}\n")
    link = tmp_path / "link"
    link.symlink_to(file)
    launch = MagicMock()
    monkeypatch.setattr("src.code_review.cursor.shutil.which", lambda name: "/bin/" + name)
    monkeypatch.setattr("src.code_review.cursor.subprocess.Popen", launch)
    for name, line, quote in [
        ("layout.css", 0, "}"), ("layout.css", True, "body {"), ("layout.css", 4, "x"),
        ("layout.css", 2, "wrong"), ("layout.css", 2, ""), (str(file), 2, "display: flex;"),
        ("../layout.css", 2, "display: flex;"), ("link", 2, "display: flex;"),
    ]:
        with pytest.raises(ValueError):
            open_location(Location(tmp_path, name, line, quote))
    launch.assert_not_called()
    hit = Location(tmp_path, "layout.css", 2, "display: flex;")
    open_location(hit)
    assert launch.call_args.args[0] == ["/bin/grok-build", "--classic", str(tmp_path),
                                        "--goto", f"{file}:2:1"]
    controller, _, state, _, calls, _ = _controller(tmp_path)
    controller.open()
    controller.accepting = True
    with pytest.raises(ValueError):
        open_location(hit, controller)
    assert controller.active and not calls
    controller.accepting = False
    open_location(hit, controller)
    assert not controller.active
    assert calls == [(file, 2)]
    assert state.saved[-1].file_path == "src/a.py"
    file.write_text("body {\n  display: grid;\n}\n")
    with pytest.raises(ValueError):
        open_location(hit)
    launch.assert_called_once()
    print(None)
