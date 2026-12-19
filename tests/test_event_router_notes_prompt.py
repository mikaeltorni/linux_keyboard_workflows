"""Tests for test_event_router_notes: prompt scenarios (moved from tests/test_event_router_notes.py)."""

from tests.test_event_router_notes_support import *  # noqa: F401,F403
from tests.test_event_router_notes_support import _RecordingOverlay, _button_event, _event, _format_history_timestamp, _router, _router_with_chars, _tag_note_with_repo_project, _wheel_event  # noqa: F401



def test_prompt_history_uses_centered_buttonless_overlay_and_esc_closes(tmp_path):
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    router._focused_prompt_history_launcher = lambda: None
    assert router.route(_event(ecodes.KEY_F8, 1)) == (False, None, None)
    router._show_focused_prompt_history(
        "Prompt history — Demo", ["/goal first", "continue"], None, (200, 300))
    assert ("set_center_at", 200, 300) in overlay.calls
    assert ("show", "", True) in overlay.calls
    assert "/goal first" in overlay.last_update()
    assert "continue" in overlay.last_update()
    assert "Cancel" not in overlay.last_update()
    assert router.route(_event(ecodes.KEY_ESC, 1)) == (False, None, None)
    assert ("hide",) in overlay.calls
    assert router._prompt_history_active is False




def test_prompt_history_renders_ordered_user_and_agent_turns(tmp_path):
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    router._prompt_history_pending = True
    router._show_focused_prompt_history(
        "History", [{"role": "user", "text": "hello"},
                    {"role": "work", "text": "Agent worked for 3 minutes with 2 messages"},
                    {"role": "agent", "text": "hi there"}], None, None,
    )
    body = overlay.last_update()
    assert body.index("\thello") < body.index("Agent worked for 3 minutes with 2 messages") < body.index("hi there")
    assert "\n\ue032\thello" in body
    assert "\nhi there" in body
    assert "\ue032hi there" not in body
    assert "User:" not in body
    assert "Agent:" not in body
    assert "Lines 1" not in body




def test_prompt_history_worker_shows_one_compact_model_label_per_turn(tmp_path):
    """Each finish description carries its turn settings without duplicate labels."""
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    router._prompt_history_pending = True
    turns = []
    for number, model, effort in [
        (1, "gpt-6-luna", "xhigh"), (2, "gpt-6.1-sol", "high"),
    ]:
        settings = {"model": model, "effort": effort}
        turns.extend([
            {"role": "user", "text": f"prompt {number}", **settings},
            {"role": "work", "text": "Agent finished after 2 messages",
             "at": f"2026-09-30T08:0{number}:00Z", **settings},
            {"role": "agent", "text": f"reply {number}", **settings},
        ])
    launcher = FocusedPromptHistoryLauncher(
        title_provider=lambda: "ACC — model changes",
        history_ready=router._show_focused_prompt_history,
        process_runner=lambda argv, **kwargs: subprocess.CompletedProcess(
            argv, 0, json.dumps({"title": "History", "prompts": ["prompt 1", "prompt 2"],
                                 "turns": turns}),
        ),
    )

    launcher._launch_worker()

    formatted = format_notes_overlay_text(overlay.last_update(), 120)
    plain, markup = notes_overlay_markup(formatted)
    visible = " ".join(plain.split())
    for model, label, effort in [
        ("gpt-6-luna", "GPT-6 Luna", "xhigh"),
        ("gpt-6.1-sol", "GPT-6.1 Sol", "high"),
    ]:
        description = f"Agent finished after 2 messages | {label} {effort}"
        assert description in visible
        assert plain.count(label) == 1
        assert model not in plain
        assert "Model:" not in plain
        assert "Reasoning effort:" not in plain
    assert (
        plain.index("prompt 1") < plain.index("GPT-6 Luna xhigh")
        < plain.index("reply 1")
    )
    assert (
        plain.index("reply 1") < plain.index("prompt 2")
        < plain.index("GPT-6.1 Sol high")
    )
    finish_rows = [row for row in router._prompt_history_lines
                   if row.startswith(HISTORY_FINISH_ROW_MARKER)]
    assert [row.split(HISTORY_TIMESTAMP_FG_MARKER, 1)[0] for row in finish_rows] == [
        HISTORY_FINISH_ROW_MARKER + "Agent finished after 2 messages | GPT-6 Luna xhigh",
        HISTORY_FINISH_ROW_MARKER + "Agent finished after 2 messages | GPT-6.1 Sol high",
    ]
    user_rows = [row for row in router._prompt_history_lines
                 if row.startswith(HISTORY_USER_ROW_MARKER)]
    assert all(
        model not in row
        for model in ("GPT-6 Luna", "GPT-6.1 Sol")
        for row in user_rows
    )
    assert markup.count(f'<span foreground="{HISTORY_TIMESTAMP_TEXT_COLOR}">') == 2




def test_prompt_history_colors_finish_and_keeps_recorded_times_close(tmp_path):
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    router._prompt_history_pending = True
    router._show_focused_prompt_history(
        "History", [
            {"role": "user", "text": "hello", "at": "2026-09-23T08:00:00+00:00"},
            {"role": "work", "text": "Agent finished in 3 minutes", "at": "2026-09-23T08:03:00+00:00"},
            {"role": "agent", "text": "hi there", "at": "2026-09-23T08:03:00+00:00"},
        ], None, None,
    )
    rows = overlay.last_update().splitlines()
    dated = [row for row in rows if HISTORY_TIMESTAMP_FG_MARKER in row]
    assert len(dated) == 3
    assert all(row.endswith(HISTORY_TIMESTAMP_FG_END) for row in dated)
    assert any(row.startswith(HISTORY_FINISH_ROW_MARKER + "Agent finished") for row in dated)
    local_time = datetime.fromisoformat("2026-09-23T08:03:00+00:00").astimezone()
    assert local_time.strftime("%H:%M") in dated[1]
    formatted = format_notes_overlay_text(overlay.last_update(), 120)
    dated_rows = [split_history_timestamp_suffix(row) for row in formatted.splitlines()]
    dated_rows = [(body, stamp) for body, stamp in dated_rows if stamp]
    assert len(dated_rows) == 3
    assert all(body.endswith("  ") and not body.endswith("   ") for body, _ in dated_rows)
    plain, markup = notes_overlay_markup(formatted)
    assert HISTORY_TIMESTAMP_FG_MARKER not in plain
    assert f'<span foreground="{HISTORY_FINISH_TEXT_COLOR}">' in markup
    assert markup.count(f'<span foreground="{HISTORY_TIMESTAMP_TEXT_COLOR}">') == 3




def test_prompt_history_omits_repeated_age_on_agent_reply(tmp_path, monkeypatch):
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    router._prompt_history_pending = True

    def format_timestamp(stamp, now, local_tz=None, *, include_relative_age=True):
        return "12:45 · 2 hours ago" if include_relative_age else "12:45"

    monkeypatch.setattr(event_router, "_format_history_timestamp", format_timestamp)
    router._show_focused_prompt_history(
        "History", [
            {"role": "work", "text": "Agent finished in 3 minutes", "at": "2026-09-24T09:45:00Z"},
            {"role": "agent", "text": "final answer", "at": "2026-09-24T09:45:00Z"},
        ], None, None,
    )
    rows = overlay.last_update().splitlines()
    finish = next(row for row in rows if "Agent finished" in row)
    reply = next(row for row in rows if "final answer" in row)
    assert "12:45 · 2 hours ago" in finish
    assert "12:45" in reply
    assert "ago" not in reply




def test_prompt_history_finish_and_summary_share_one_navigation_block(tmp_path):
    """Each finish header stays adjacent to its reply and owns one Ctrl stop."""
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    router._prompt_history_pending = True
    router._show_focused_prompt_history(
        "History", ["first\ncontinued",
                    {"role": "work", "text": "Agent finished first"},
                    {"role": "agent", "text": "First summary\nMore detail"},
                    "next request",
                    {"role": "work", "text": "Agent finished second"},
                    {"role": "agent", "text": "Second summary"}], None, None)
    body = overlay.last_update()
    assert "Agent finished first\nFirst summary\nMore detail" in body
    assert "Agent finished second\nSecond summary" in body
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    assert "Agent finished first" in overlay.last_update().splitlines()[3]
    assert "First summary" == overlay.last_update().splitlines()[4]
    router.route(_event(ecodes.KEY_DOWN, 2))
    assert "next request" in overlay.last_update().splitlines()[3]
    router.route(_event(ecodes.KEY_DOWN, 2))
    assert "Agent finished second" in overlay.last_update().splitlines()[3]
    last_offset = router._prompt_history_offset
    router.route(_event(ecodes.KEY_DOWN, 2))
    assert router._prompt_history_offset == last_offset
    router.route(_event(ecodes.KEY_UP, 1))
    assert "next request" in overlay.last_update().splitlines()[3]
    router.route(_event(ecodes.KEY_UP, 2))
    assert "Agent finished first" in overlay.last_update().splitlines()[3]




def test_prompt_history_unpaired_finish_and_reply_keep_separate_blocks(tmp_path):
    """A user prompt breaks pairing; a lone finish remains navigable."""
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    router._prompt_history_pending = True
    router._show_focused_prompt_history(
        "History", [{"role": "work", "text": "Agent finished without summary"},
                    "new request", {"role": "agent", "text": "Standalone reply"}],
        None, None)
    router.route(_event(ecodes.KEY_RIGHTCTRL, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    assert "new request" in overlay.last_update().splitlines()[3]
    router.route(_event(ecodes.KEY_DOWN, 1))
    assert "Standalone reply" == overlay.last_update().splitlines()[3]




def test_prompt_history_ctrl_arrows_jump_messages_and_repeat_at_boundaries(tmp_path):
    """Held Ctrl jumps complete turns, including the short final reply."""
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    router._prompt_history_pending = True
    router._show_focused_prompt_history(
        "History", ["\n".join(f"first {n}" for n in range(40)),
                    {"role": "agent", "text": "second\ncontinued"},
                    {"role": "user", "text": "final"}], None, None)

    assert router.route(_event(ecodes.KEY_DOWN, 1)) == (False, None, None)
    assert router._prompt_history_offset == 1
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    assert router.route(_event(ecodes.KEY_DOWN, 1)) == (False, None, None)
    assert router._prompt_history_offset == 41
    assert overlay.last_update().splitlines()[3] == "second"
    router.route(_event(ecodes.KEY_DOWN, 2))
    assert router._prompt_history_offset == 44
    assert "final" in overlay.last_update().splitlines()[3]
    router.route(_event(ecodes.KEY_DOWN, 2))
    assert router._prompt_history_offset == 44
    router.route(_event(ecodes.KEY_UP, 1))
    assert router._prompt_history_offset == 41
    router.route(_event(ecodes.KEY_UP, 2))
    assert router._prompt_history_offset == 0
    router.route(_event(ecodes.KEY_UP, 2))
    assert router._prompt_history_offset == 0
    router.route(_event(ecodes.KEY_LEFTCTRL, 0))
    router.route(_event(ecodes.KEY_DOWN, 1))
    assert router._prompt_history_offset == 1




def test_prompt_history_right_ctrl_handles_wrapped_messages_and_short_history(tmp_path):
    """Wrapping creates rows, while navigation still follows message boundaries."""
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    # This modifier press reached the desktop before the history opened.
    assert router.route(_event(ecodes.KEY_RIGHTCTRL, 1))[0] is True
    router._prompt_history_pending = True
    router._show_focused_prompt_history(
        "History", ["word " * 40, "next"], None, None)
    router.route(_event(ecodes.KEY_DOWN, 1))
    assert "next" in overlay.last_update().splitlines()[3]
    assert router.route(_event(ecodes.KEY_RIGHTCTRL, 0))[0] is True
    assert router._modifiers.ctrl_pressed is False
    router.route(_event(ecodes.KEY_ESC, 1))
    router._prompt_history_pending = True
    router._show_focused_prompt_history("Empty", [], None, None)
    router.route(_event(ecodes.KEY_RIGHTCTRL, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    assert router._prompt_history_offset == 0




def test_prompt_history_captures_mouse_wheel_until_closed_and_forwards_pointer(tmp_path):
    """Wheel input scrolls history while movement and clicks reach the desktop."""
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    assert router.wheel_capture_active is False
    router._focused_prompt_history_launcher = lambda: None
    router.route(_event(ecodes.KEY_F8, 1))
    # The asynchronous lookup does not own wheel input yet.
    assert router.wheel_capture_active is False
    router._show_focused_prompt_history(
        "History", ["\n".join(f"line {n}" for n in range(60)), "last"], None, None)
    # The interceptor reads this property to attach the physical wheel device.
    assert router.wheel_capture_active is True
    assert router.route(_wheel_event(-1)) == (False, None, None)
    assert router._prompt_history_offset == 3
    assert "line 3" in overlay.last_update().splitlines()[3]
    assert router.route(_wheel_event(1)) == (False, None, None)
    assert router._prompt_history_offset == 0
    router.route(_wheel_event(1))
    assert router._prompt_history_offset == 0

    motion = MagicMock(type=ecodes.EV_REL, code=ecodes.REL_X, value=7)
    assert router.route(motion) == (True, None, None)
    assert router.route(_button_event(ecodes.BTN_LEFT, 1)) == (True, None, None)
    assert router.route(_button_event(ecodes.BTN_LEFT, 0)) == (True, None, None)
    router.route(_event(ecodes.KEY_END, 1))
    assert router._prompt_history_offset == 61
    router.route(_wheel_event(-1))
    assert router._prompt_history_offset == 61
    router.route(_wheel_event(1))
    assert router._prompt_history_offset == 58
    router.route(_event(ecodes.KEY_ESC, 1))
    assert router.wheel_capture_active is False
    assert router.route(_wheel_event(-1)) == (True, None, None)




def test_prompt_history_pages_through_all_lines_and_escape_cancels_pending(tmp_path):
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    router._focused_prompt_history_launcher = lambda: None
    router.route(_event(ecodes.KEY_F8, 1))
    router._show_focused_prompt_history(
        "Prompt history", ["\n".join(f"line {n}" for n in range(60))], None, None)
    assert "─" * 120 in overlay.last_update()
    assert "line 25" in overlay.last_update()
    assert "line 30" not in overlay.last_update()
    assert "line 59" not in overlay.last_update()
    router.route(_event(ecodes.KEY_END, 1))
    assert "line 59" in overlay.last_update()
    router.route(_event(ecodes.KEY_HOME, 1))
    assert "line 0" in overlay.last_update()
    router.route(_event(ecodes.KEY_ESC, 1))
    router.route(_event(ecodes.KEY_F8, 1))
    assert router.route(_event(ecodes.KEY_ESC, 1)) == (False, None, None)
    router._show_focused_prompt_history("Late", ["stale"], None, None)
    assert "stale" not in overlay.last_update()




def test_prompt_history_line_counters_follow_keyboard_and_wheel_scroll(tmp_path):
    """The §+H view shows exact hidden row counts at both page boundaries."""
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    router._prompt_history_pending = True
    router._show_focused_prompt_history(
        "History", ["\n".join(f"line {n}" for n in range(60))], None, None,
    )

    def check_page(above, below, first, last):
        """Check the visible rows, counters, and unchanged overlay row budget."""
        rows = overlay.last_update().splitlines()
        above_unit = "line" if above == 1 else "lines"
        below_unit = "line" if below == 1 else "lines"
        first_visible = 2
        if above:
            assert rows[2] == (
                f"{PROMPT_HISTORY_COUNTER_ROW_MARKER}… {above} "
                f"{above_unit} available above"
            )
            first_visible += 1
        else:
            assert "available above" not in overlay.last_update()
        if below:
            assert rows[first_visible + 28] == (
                f"{PROMPT_HISTORY_COUNTER_ROW_MARKER}… {below} {below_unit} below"
            )
        else:
            assert "lines below" not in overlay.last_update()
        assert len(rows) == 34 - int(above == 0) - int(below == 0)
        assert rows[first_visible] == HISTORY_USER_ROW_MARKER + f"\tline {first}"
        assert rows[first_visible + 27] == HISTORY_USER_ROW_MARKER + f"\tline {last}"
        displayed = format_notes_overlay_text(overlay.last_update(), 120)
        plain, markup = notes_overlay_markup(displayed)
        assert "available above" not in plain or above > 0
        assert "lines below" not in plain or below > 0
        if above or below:
            assert "#a5b0bd" in markup
        assert PROMPT_HISTORY_COUNTER_ROW_MARKER not in plain
        assert PROMPT_HISTORY_COUNTER_ROW_MARKER not in markup

    check_page(0, 32, 0, 27)
    assert router.route(_wheel_event(-1)) == (False, None, None)
    check_page(3, 29, 3, 30)
    assert router.route(_event(ecodes.KEY_PAGEDOWN, 1)) == (False, None, None)
    check_page(31, 1, 31, 58)
    assert router.route(_event(ecodes.KEY_END, 1)) == (False, None, None)
    check_page(32, 0, 32, 59)
    assert router.route(_event(ecodes.KEY_HOME, 1)) == (False, None, None)
    check_page(0, 32, 0, 27)




def test_prompt_history_counters_include_wrapped_rows_and_empty_history(tmp_path):
    """Counters count wrapped page rows and remain visible for short histories."""
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    router._prompt_history_pending = True
    router._show_focused_prompt_history("History", ["x" * (119 * 29)], None, None)
    rows = overlay.last_update().splitlines()
    assert "available above" not in overlay.last_update()
    assert rows[-3] == f"{PROMPT_HISTORY_COUNTER_ROW_MARKER}… 1 line below"
    router.route(_event(ecodes.KEY_DOWN, 1))
    rows = overlay.last_update().splitlines()
    assert rows[2] == f"{PROMPT_HISTORY_COUNTER_ROW_MARKER}… 1 line available above"
    assert "lines below" not in overlay.last_update()
    router._prompt_history_pending = True
    router._show_focused_prompt_history("History", [], None, None)
    assert "No user prompts were found for this session." in overlay.last_update()
    assert "available above" not in overlay.last_update()
    assert "lines below" not in overlay.last_update()




def test_prompt_history_pages_are_accepted_by_real_pango(tmp_path):
    """Parse real history payloads with the helper's Pango, without opening a GUI."""
    import pytest
    from src.overlay.overlay_controller import _find_gi_interpreter

    interpreter = _find_gi_interpreter()
    if interpreter is None:
        pytest.skip("The overlay's PyGObject interpreter is unavailable")
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    router._prompt_history_pending = True
    router._show_focused_prompt_history(
        "History <&>", ["\n".join(f"line {n} <&>" for n in range(60))], None, None,
    )
    frames = []
    for code in (None, ecodes.KEY_DOWN, ecodes.KEY_END, ecodes.KEY_HOME):
        if code is not None:
            router.route(_event(code, 1))
        plain, markup = notes_overlay_markup(
            format_notes_overlay_text(overlay.last_update(), 120)
        )
        frames.append({"plain": plain, "markup": markup})
    router._prompt_history_pending = True
    router._show_focused_prompt_history("History", [], None, None)
    plain, markup = notes_overlay_markup(
        format_notes_overlay_text(overlay.last_update(), 120)
    )
    frames.append({"plain": plain, "markup": markup})
    result = subprocess.run(
        [interpreter, "-c", """
import json
import sys
import gi
gi.require_version('Pango', '1.0')
from gi.repository import Pango
for frame in json.load(sys.stdin):
    accepted, attributes, text, _ = Pango.parse_markup(frame['markup'], -1, '\\0')
    assert accepted and text == frame['plain']
    scales = [attr.as_float().value for attr in attributes.get_attributes()
              if attr.klass.type == Pango.AttrType.SCALE]
    expected = sum('… ' in row for row in text.splitlines())
    assert scales == [0.67] * expected, scales
"""],
        input=json.dumps(frames), capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 0, result.stderr




def test_prompt_history_hotkey_uses_focused_window_dimensions(tmp_path):
    """Carry focused geometry from the history worker into a scoped viewport.

    Parameters: tmp_path - isolated notes fixture directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    overlay = _RecordingOverlay()
    overlay.set_center_at = MagicMock()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    launcher = FocusedPromptHistoryLauncher(
        title_provider=lambda: "ACC Demo",
        center_provider=lambda: (700, 400, 1000, 600),
        history_ready=router._show_focused_prompt_history,
        process_runner=lambda argv, **kwargs: subprocess.CompletedProcess(
            argv, 0, json.dumps({"prompts": ["line\n" * 90]})),
    )
    router._focused_prompt_history_launcher = launcher._launch_worker
    router.route(_event(ecodes.KEY_F8, 1))
    overlay.set_center_at.assert_called_once_with(700, 400, 900, 540)
    assert router._prompt_history_page_rows == 13
    assert router._prompt_history_width == 73
    router.route(_event(ecodes.KEY_PAGEDOWN, 1))
    assert router._prompt_history_offset == 13
    router.route(_event(ecodes.KEY_ESC, 1))
    assert router._prompt_history_active is False
    print(None)
