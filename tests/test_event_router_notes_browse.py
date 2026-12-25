"""Tests for test_event_router_notes: browse scenarios (moved from tests/test_event_router_notes.py)."""

from tests.fake_devices import FAKE_FD
from tests.test_event_router_notes_support import *  # noqa: F401,F403
from tests.test_event_router_notes_support import _RecordingOverlay, _button_event, _event, _format_history_timestamp, _router, _router_with_chars, _tag_note_with_repo_project, _wheel_event  # noqa: F401



@pytest.mark.parametrize("direction", [ecodes.KEY_DOWN, ecodes.KEY_UP])
def test_browse_arrow_release_discards_queued_repeats(tmp_path, monkeypatch, direction):
    """Exercise a held arrow through evdev dispatch with a queued release.

    Parameters: tmp_path - temporary notes directory; monkeypatch - test patches;
        direction - the held vertical arrow.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} direction={direction}")
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    passthrough_flag = tmp_path / "keyboard_passthrough"
    monkeypatch.setattr("src.keyboard_passthrough._PASSTHROUGH_FLAG", passthrough_flag)
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    for index in range(20):
        store.add(f"note {index}")
    overlay = _RecordingOverlay()
    tracker = HotkeySequenceTracker(
        [SECTION], [], [], MagicMock(), overlay=overlay, notes_store=store
    )
    interceptor = HotkeyInterceptor(
        MagicMock(), MagicMock(), MagicMock(), MagicMock(), tracker, MagicMock(), MagicMock()
    )
    # Open at the corresponding end of the list. A desktop Shift press must
    # still be released through the relay after the overlay has opened.
    for key, value in [
        (ecodes.KEY_LEFTSHIFT, 1), (SECTION, 1), (direction, 1), (direction, 0)
    ]:
        interceptor._handle_keyboard_event(MagicMock(), _event(key, value))
    initial = tracker._router._notes.cursor
    now = 1_800_000_000
    keyboard = MagicMock(fd=FAKE_FD)
    keyboard.read.side_effect = [
        [InputEvent(now, 0, ecodes.EV_KEY, ecodes.KEY_LEFTSHIFT, 0),
         InputEvent(now, 0, ecodes.EV_KEY, direction, 1)],
        [InputEvent(now, 0, ecodes.EV_KEY, direction, 2)],
        [InputEvent(now - 1, 0, ecodes.EV_KEY, direction, 2)] * 5,
        [InputEvent(now, 0, ecodes.EV_KEY, direction, 2)] * 4
        + [InputEvent(now, 0, ecodes.EV_KEY, direction, 0),
           InputEvent(now, 0, ecodes.EV_KEY, direction, 1),
           InputEvent(now, 0, ecodes.EV_KEY, direction, 0)],
    ]
    monkeypatch.setattr("src.interceptor.time.time", lambda: now)
    select_ready = MagicMock(side_effect=[([FAKE_FD], [], [])] * 4 + [([], [], [])])
    monkeypatch.setattr("src.interceptor.select.select", select_ready)
    relay = MagicMock()
    interceptor._event_loop([keyboard], relay)

    relay.write.assert_called_once_with(ecodes.EV_KEY, ecodes.KEY_LEFTSHIFT, 0)
    step = 1 if direction == ecodes.KEY_DOWN else -1
    assert tracker._router._notes.cursor == initial + 3 * step
    assert sum(call[0] == "update" for call in overlay.calls) == 4

    # An external dialog owns the same events while keyboard passthrough is set.
    passthrough_flag.touch()
    keyboard.read.side_effect = [[
        InputEvent(now - 2, 0, ecodes.EV_KEY, direction, 1),
        InputEvent(now - 1, 0, ecodes.EV_KEY, direction, 2),
        InputEvent(now, 0, ecodes.EV_KEY, direction, 0),
    ]]
    select_ready.side_effect = [([FAKE_FD], [], []), ([], [], [])]
    relay.reset_mock()
    interceptor._event_loop([keyboard], relay)
    assert [call.args for call in relay.write.call_args_list] == [
        (ecodes.EV_KEY, direction, 1),
        (ecodes.EV_KEY, direction, 2),
        (ecodes.EV_KEY, direction, 0),
    ]
    assert tracker._router._notes.cursor == initial + 3 * step
    print(None)




@pytest.mark.parametrize(("visibility", "allowed"), [("PUBLIC", False), ("PRIVATE", True)])
def test_browse_opens_and_releases_shift_during_slow_github_probe(
    tmp_path, monkeypatch, visibility, allowed
):
    """Keep evdev forwarding when browse loads a cold vibe project permission.

    Parameters: tmp_path - isolated runtime and project; monkeypatch - I/O doubles;
        visibility - classification from the slow probe; allowed - effective vibe flag.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} visibility={visibility} allowed={allowed}")
    from src.notes import vibe_auto_push

    router, store = _router(tmp_path, notes=["Check the keyboard"])
    project = store.add_project("Demo", (30, 60, 90))
    repo = str(tmp_path / "demo")
    store.set_project_path(project.id, repo)
    with monkeypatch.context() as setup:
        setup.setattr(vibe_auto_push, "public_vibe_blocked", lambda path: False)
        assert store.set_project_vibe(project.id, True).vibe
    probe_entered = threading.Event()
    probe_release = threading.Event()
    loop_returned = threading.Event()
    probe_threads = []

    def blocked_target(repo_path):
        """Hold the GitHub classification response until the test releases it.

        Parameters: repo_path - checkout whose remote is being checked.
        Returns: a GitHub destination and its visibility.
        """
        print(f"repo_path={repo_path}")
        probe_threads.append(threading.current_thread())
        probe_entered.set()
        assert probe_release.wait(5)
        result = ("acme/demo", visibility)
        print(result)
        return result

    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(vibe_auto_push, "read_repo_target", blocked_target)
    monkeypatch.setattr(vibe_auto_push, "read_public_consent_slug", lambda path: None)
    tracker = HotkeySequenceTracker([SECTION], [], [], MagicMock())
    tracker._router = router
    interceptor = HotkeyInterceptor(
        MagicMock(), MagicMock(), MagicMock(), MagicMock(), tracker, MagicMock(), MagicMock()
    )
    keyboard = MagicMock(fd=FAKE_FD)
    keyboard.read.return_value = [
        InputEvent(0, 0, ecodes.EV_KEY, code, value)
        for code, value in [
            (ecodes.KEY_LEFTSHIFT, 1), (SECTION, 1), (ecodes.KEY_DOWN, 1),
            (ecodes.KEY_LEFTSHIFT, 0),
        ]
    ]
    monkeypatch.setattr("src.interceptor.select.select", MagicMock(side_effect=[
        ([FAKE_FD], [], []), ([], [], []),
    ]))
    relay = MagicMock()

    def forward_batch():
        """Run the actual input loop with a mocked physical device and relay.

        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        interceptor._event_loop([keyboard], relay)
        loop_returned.set()
        print(None)

    loop = threading.Thread(target=forward_batch, daemon=True)
    loop.start()
    try:
        assert probe_entered.wait(2)
        assert loop_returned.wait(0.5), "browsing waited for GitHub on the input thread"
        assert router.in_notes_mode
        assert [call.args for call in relay.write.call_args_list] == [
            (ecodes.EV_KEY, ecodes.KEY_LEFTSHIFT, 1),
            (ecodes.EV_KEY, ecodes.KEY_LEFTSHIFT, 0),
        ]
    finally:
        probe_release.set()
        loop.join(timeout=2)
    assert len(probe_threads) == 1
    probe_threads[0].join(timeout=2)
    assert not probe_threads[0].is_alive()
    # Reopen through evdev to read the worker's result, without running a new probe.
    router.reset_after_input_loss(reason="next browse")
    keyboard.read.return_value = [
        InputEvent(0, 0, ecodes.EV_KEY, SECTION, 1),
        InputEvent(0, 0, ecodes.EV_KEY, ecodes.KEY_DOWN, 1),
    ]
    monkeypatch.setattr("src.interceptor.select.select", MagicMock(side_effect=[
        ([FAKE_FD], [], []), ([], [], []),
    ]))
    interceptor._event_loop([keyboard], relay)
    assert router._notes._projects[0].vibe is allowed
    assert len(probe_threads) == 1
    print(None)
