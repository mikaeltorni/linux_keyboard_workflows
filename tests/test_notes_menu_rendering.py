"""Public rendering boundaries for the remaining overlay menus."""
import io
import threading
from types import SimpleNamespace

from src.hotkey.notes_mode_rendering import NotesRenderingMixin


def test_background_menu_rendering(monkeypatch):
    """Keep tag and preset redraws off the buffered diagnostic stream.
    Parameters: monkeypatch - temporary stream substitution.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    controller = SimpleNamespace(_tags=[], _agent_presets=[])
    entry = SimpleNamespace(tags=["deleted"], system_tags=[])
    screens = []
    worker = threading.Thread(
        target=lambda: screens.extend((
            NotesRenderingMixin._render_tag_markers_for_entry(controller, entry),
            NotesRenderingMixin._render_agent_presets(controller, picking=True),
        )),
        daemon=True,
    )
    output = io.StringIO()
    with monkeypatch.context() as patch:
        patch.setattr("sys.stderr", output)
        worker.start()
        worker.join(timeout=5)
    assert screens == [
        "",
        "🤖 apply agent preset\n   no presets yet\n↑↓-move · →/enter-apply · 1-9,0-pick · esc-back",
    ]
    assert output.getvalue() == ""
    print(None)
