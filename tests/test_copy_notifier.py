"""Tests for the clipboard-copy corner notifier."""

import time

from src.notes.copy_notifier import (
    CENTER,
    CORNER,
    COPY_RGB,
    EXPORT_RGB,
    FAIL_RGB,
    NotesCopyNotifier,
    estimate_export_tokens,
    format_copy_notification_body,
    format_project_export_body,
    format_similar_notes_body,
    format_status_breakdown,
    wrap_copy_notification_text,
)


class CopyRecordingOverlay:
    """Overlay double recording corner-toast calls in order."""

    def __init__(self):
        self.calls = []

    def show(self, initial_text="", centered=False):
        self.calls.append(("show", initial_text, centered))

    def update(self, text):
        self.calls.append(("update", text))

    def hide(self):
        self.calls.append(("hide",))

    def set_color(self, color):
        self.calls.append(("set_color", color))

    def set_position(self, position):
        self.calls.append(("set_position", position))

    def present_corner_toast(self, text, *, corner="top-right", color=None):
        if color:
            self.calls.append(("set_color", color))
        self.set_position(corner)
        self.calls.append(("toast", text))

    def shutdown(self):
        self.calls.append(("shutdown",))


def _notifier():
    return NotesCopyNotifier(CopyRecordingOverlay(), hide_seconds=0.2)


def test_wrap_long_text_breaks_into_lines():
    text = "a " * 60
    wrapped = wrap_copy_notification_text(text, max_line_chars=10)
    assert all(len(line) <= 10 for line in wrapped.splitlines())
    assert " ".join(wrapped.splitlines()) == text.strip()


def test_format_body_success_header():
    body = format_copy_notification_body("ship it")
    assert "Copied to clipboard" in body
    assert "ship it" in body


def test_format_body_failure_header():
    body = format_copy_notification_body("ship it", success=False)
    assert "Copy failed" in body


def test_show_copy_renders_blue_toast():
    notifier = _notifier()
    notifier.show_copy("release notes")
    notifier.wait_for_dismiss()
    toast = next(c for c in notifier.overlay.calls if c[0] == "toast")
    assert "release notes" in toast[1]
    color = next(c[1] for c in notifier.overlay.calls if c[0] == "set_color")
    assert color == f"rgba({COPY_RGB[0]}, {COPY_RGB[1]}, {COPY_RGB[2]}, 0.94)"


def test_show_copy_failure_renders_red_toast():
    notifier = _notifier()
    notifier.show_copy("no clipboard", success=False)
    notifier.wait_for_dismiss()
    color = next(c[1] for c in notifier.overlay.calls if c[0] == "set_color")
    assert color == f"rgba({FAIL_RGB[0]}, {FAIL_RGB[1]}, {FAIL_RGB[2]}, 0.94)"


def test_format_project_export_body_success():
    body = format_project_export_body("Rocket", 3)
    assert "Project history copied to clipboard" in body
    assert "Rocket" in body
    assert "3 notes" in body


def test_format_project_export_body_singular_and_failure():
    assert "1 note" in format_project_export_body("Solo", 1)
    assert "Export failed" in format_project_export_body("Solo", 1, success=False)


def test_format_project_export_body_compressed_with_token_size():
    body = format_project_export_body(
        "Rocket",
        10,
        compressed=True,
        character_count=400,
        status_counts=[("Done", 8), ("Todo", 2)],
    )
    assert "Features list copied to clipboard" in body
    assert "10 notes" in body
    assert "8 Done · 2 Todo" in body
    assert "400 characters · ~100 tokens" in body
    assert estimate_export_tokens(400) == 100
    assert estimate_export_tokens(0) == 0
    assert estimate_export_tokens(1) == 1



def test_format_project_export_body_compressed_with_token_size():
    body = format_project_export_body(
        "Rocket",
        10,
        compressed=True,
        character_count=400,
        status_counts=[("Done", 8), ("Todo", 2)],
    )
    assert "Features list copied to clipboard" in body
    assert "10 notes" in body
    assert "8 Done · 2 Todo" in body
    assert "400 characters · ~100 tokens" in body
    assert estimate_export_tokens(400) == 100
    assert estimate_export_tokens(0) == 0
    assert estimate_export_tokens(1) == 1


def test_format_status_breakdown_joins_nonzero_labels():
    assert format_status_breakdown([("Todo", 5), ("Done", 3)]) == "5 Todo · 3 Done"
    assert format_status_breakdown([("Todo", 2), ("Done", 0)]) == "2 Todo"
    assert format_status_breakdown([]) == ""
    assert format_status_breakdown(None) == ""


def test_format_project_export_body_includes_status_breakdown():
    body = format_project_export_body(
        "Rocket",
        10,
        status_counts=[("Todo", 5), ("In Progress", 2), ("Done", 3)],
    )
    lines = body.splitlines()
    assert "10 notes" in lines[1]
    assert lines[-1] == "5 Todo · 2 In Progress · 3 Done"


def test_format_project_export_body_omits_breakdown_line_when_absent():
    assert len(format_project_export_body("Rocket", 3).splitlines()) == 2


def test_format_project_export_body_failure_ignores_status_counts():
    body = format_project_export_body(
        "Rocket", 3, success=False, status_counts=[("Todo", 3)]
    )
    assert "Export failed" in body
    assert "3 Todo" not in body


def test_show_project_export_renders_teal_toast_at_center():
    notifier = _notifier()
    notifier.show_project_export(
        "Rocket",
        2,
        status_counts=[("Todo", 2)],
        character_count=80,
        compressed=True,
    )
    notifier.wait_for_dismiss()
    toast = next(c for c in notifier.overlay.calls if c[0] == "toast")
    assert "Rocket" in toast[1]
    assert "2 Todo" in toast[1]
    assert "Features list copied" in toast[1]
    assert "80 characters" in toast[1]
    assert "tokens" in toast[1]
    color = next(c[1] for c in notifier.overlay.calls if c[0] == "set_color")
    assert color == f"rgba({EXPORT_RGB[0]}, {EXPORT_RGB[1]}, {EXPORT_RGB[2]}, 0.94)"
    position = next(c[1] for c in notifier.overlay.calls if c[0] == "set_position")
    assert position == CENTER


def test_show_copy_stays_at_corner():
    notifier = _notifier()
    notifier.show_copy("release notes")
    notifier.wait_for_dismiss()
    position = next(c[1] for c in notifier.overlay.calls if c[0] == "set_position")
    assert position == CORNER


def test_show_project_export_failure_renders_red_toast():
    notifier = _notifier()
    notifier.show_project_export("Rocket", 0, success=False)
    notifier.wait_for_dismiss()
    color = next(c[1] for c in notifier.overlay.calls if c[0] == "set_color")
    assert color == f"rgba({FAIL_RGB[0]}, {FAIL_RGB[1]}, {FAIL_RGB[2]}, 0.94)"


def test_show_copy_auto_hides():
    notifier = _notifier()
    notifier.show_copy("hide me")
    deadline = time.time() + 2.0
    while time.time() < deadline and any(
        c[0] == "hide" for c in notifier.overlay.calls
    ) is False:
        time.sleep(0.02)
    assert any(c[0] == "hide" for c in notifier.overlay.calls)


def test_stop_cancels_pending_timer():
    notifier = _notifier()
    notifier.show_copy("cancel me")
    notifier.stop()
    # No exception, and the timer was cleared.
    assert notifier._hide_timer is None


def test_present_via_set_color_fallback_when_no_present_method():
    class FallbackOverlay:
        def __init__(self):
            self.calls = []

        def set_color(self, color):
            self.calls.append(("set_color", color))

        def set_position(self, position):
            self.calls.append(("set_position", position))

        def update(self, text):
            self.calls.append(("update", text))

        def hide(self):
            self.calls.append(("hide",))

    notifier = NotesCopyNotifier(FallbackOverlay(), hide_seconds=0.1)
    notifier.show_copy("fallback")
    notifier.wait_for_dismiss()
    assert any(c[0] == "update" for c in notifier.overlay.calls)


# --- Always-on similarity toast -------------------------------------------


class _FakeNote:
    """Minimal NoteEntry stand-in exposing the text the toast renders."""

    def __init__(self, text):
        self.text = text


class _FakeMatch:
    """NoteDuplicate stand-in: note/collection/score is all the toast reads."""

    def __init__(self, text, collection, score):
        self.note = _FakeNote(text)
        self.collection = collection
        self.score = score


def test_format_similar_notes_body_lists_every_match_with_score():
    body = format_similar_notes_body(
        [
            _FakeMatch("Add", "notes", 1.0),
            _FakeMatch("Add milk", "in_progress", 0.47),
        ]
    )
    assert "1.00" in body
    assert "0.47" in body
    assert "Add" in body
    assert "Add milk" in body


def test_format_similar_notes_body_flags_exact_match_header():
    body = format_similar_notes_body([_FakeMatch("Add", "notes", 1.0)])
    assert "1.00" in body
    # A perfect match must read as a duplicate warning, not a neutral list.
    assert "duplicate" in body.lower()


def test_format_similar_notes_body_without_matches_is_empty():
    assert format_similar_notes_body([]) == ""


def test_notifier_has_no_similar_notes_toast():
    """The similarity list lives in the live compose preview, not in a toast."""
    assert not hasattr(_notifier(), "show_similar_notes")
