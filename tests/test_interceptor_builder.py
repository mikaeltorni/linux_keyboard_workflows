"""Tests for src/interceptor_builder.py — HotkeyInterceptorBuilder."""

from pathlib import Path
import threading
from unittest.mock import MagicMock, patch

import pytest


@pytest.fixture
def stop_built_workers(monkeypatch):
    """Stop the background workers a full build starts, which otherwise print into later tests.

    Parameters: monkeypatch - patch fixture.
    Returns: None through a generator; the workers have ended when it finishes.
    """
    print(f"monkeypatch={monkeypatch}")
    before = set(threading.enumerate())
    stops = []

    def register(stop, *args, **kwargs):
        """Keep a shutdown step for this test instead of for interpreter exit.

        Parameters: stop - callable; args and kwargs - its arguments.
        Returns: the callable, as atexit does.
        """
        print(f"stop={stop} args={args} kwargs={kwargs}")
        stops.append(lambda: stop(*args, **kwargs))
        print(stop)
        return stop

    monkeypatch.setattr("atexit.register", register)
    yield
    for stop in reversed(stops):
        stop()
    # The review overlay thread has no stop: it sleeps until a drawing is queued, so it prints nothing.
    started = {worker for worker in set(threading.enumerate()) - before
               if worker.name != "phrase-automation-review-overlay"}
    for worker in started:
        worker.join(timeout=5)
    assert [worker.name for worker in started if worker.is_alive()] == []
    print(None)


class TestHotkeyInterceptorBuilder:
    """Test suite for HotkeyInterceptorBuilder."""

    def test_review_receives_shared_completion_job_coordinator(self):
        """The runtime reviewer uses the existing jobs panel, not a private queue."""
        from src.interceptor_builder import HotkeyInterceptorBuilder

        builder = HotkeyInterceptorBuilder(logger=MagicMock())
        jobs = MagicMock()
        with patch.object(builder.feature_flags, 'is_enabled', return_value=True), patch(
            'src.interceptor_builder.CodeReviewController'
        ) as review:
            builder._build_code_review_controller(
                overlay=MagicMock(), notes_store=MagicMock(),
                notes_in_progress_store=MagicMock(), notes_done_store=MagicMock(),
                workflow_notifier=None, job_coordinator=jobs,
            )
        assert review.call_args.kwargs['job_coordinator'] is jobs

    def test_init_with_logger(self):
        """__init__ should accept a logger parameter."""
        from src.interceptor_builder import HotkeyInterceptorBuilder

        mock_logger = MagicMock()
        builder = HotkeyInterceptorBuilder(logger=mock_logger)
        assert builder.logger is not None

    def test_build_returns_interceptor(self, stop_built_workers):
        """build() should return a HotkeyInterceptor instance."""
        from src.interceptor_builder import HotkeyInterceptorBuilder

        builder = HotkeyInterceptorBuilder()

        with patch.object(builder, '_build_settings') as mock_settings:
            mock_settings.get_section_chars.return_value = ["§"]
            with patch.object(builder, '_build_device_scorer') as mock_scorer:
                with patch.object(builder, '_build_keyboard_finder') as mock_finder:
                    with patch.object(builder, '_build_system_keymap', return_value=None) as mock_keymap:
                        with patch.object(builder, '_build_translator') as mock_translator:
                            with patch.object(builder, '_build_keystroke_emitter') as mock_emitter:
                                with patch.object(builder, '_build_clipboard_manager') as mock_clipboard:
                                    with patch.object(builder, '_build_name_transformer') as mock_transformer:
                                        with patch.object(builder, '_build_action_executor') as mock_executor:
                                            with patch.object(builder, '_build_hotkey_handler') as mock_handler:
                                                with patch.object(builder, '_build_section_keycode_resolver') as mock_resolver:
                                                    with patch.object(builder, '_build_sequence_tracker') as mock_tracker:
                                                        with patch.object(builder, '_build_deadline_notifier', return_value=None):
                                                            with patch.object(builder, '_build_interceptor') as mock_build:
                                                                result = builder.build()

        # Verify all build methods were called
        assert mock_settings.called
        assert mock_scorer.called
        assert mock_finder.called
        assert mock_keymap.called
        assert mock_translator.called
        assert mock_emitter.called
        assert mock_clipboard.called
        assert mock_transformer.called
        assert mock_executor.called
        assert mock_handler.called
        assert mock_resolver.called
        assert 'settings' in mock_resolver.call_args[1]
        assert mock_tracker.called
        assert mock_build.called

    def test_build_settings_returns_hotkeysettings(self):
        """_build_settings() should return a HotkeySettings instance."""
        from src.interceptor_builder import HotkeyInterceptorBuilder

        builder = HotkeyInterceptorBuilder()
        result = builder._build_settings()
        
        assert hasattr(result, 'get_section_keycodes')
        assert hasattr(result, 'get_bindings')

    def test_build_device_scorer_returns_scoring_helper(self):
        """_build_device_scorer() should return a DeviceScorer instance."""
        from src.interceptor_builder import HotkeyInterceptorBuilder

        builder = HotkeyInterceptorBuilder()
        result = builder._build_device_scorer()
        
        assert hasattr(result, 'score')

    def test_build_keyboard_finder_returns_finder(self):
        """_build_keyboard_finder() should return a KeyboardFinder instance."""
        from src.interceptor_builder import HotkeyInterceptorBuilder

        mock_scorer = MagicMock()
        builder = HotkeyInterceptorBuilder()
        result = builder._build_keyboard_finder(mock_scorer)
        
        assert hasattr(result, 'find_keyboards')

    def test_build_pointer_finder_returns_finder(self):
        """_build_pointer_finder() should return a PointerFinder instance."""
        from src.interceptor_builder import HotkeyInterceptorBuilder

        builder = HotkeyInterceptorBuilder()
        result = builder._build_pointer_finder()

        assert hasattr(result, "find_pointers")

    def test_build_system_keymap_calls_resolver(self):
        """_build_system_keymap() should call SystemKeymapResolver.resolve()."""
        from src.interceptor_builder import HotkeyInterceptorBuilder

        builder = HotkeyInterceptorBuilder()
        
        with patch('src.interceptor_builder.SystemKeymapResolver') as mock_resolver_cls:
            mock_instance = MagicMock()
            mock_resolver_cls.return_value = mock_instance
            mock_instance.resolve.return_value = None
            
            result = builder._build_system_keymap()
            
            assert mock_resolver_cls.called
            assert mock_instance.resolve.called

    def test_build_translator_with_keymap(self):
        """_build_translator() should pass resolved keymap to KeyTranslator."""
        from src.interceptor_builder import HotkeyInterceptorBuilder

        builder = HotkeyInterceptorBuilder()
        
        mock_keymap = MagicMock()
        result = builder._build_translator(mock_keymap)
        
        assert hasattr(result, 'char_to_keycode')

    def test_build_keystroke_emitter_returns_emitter(self):
        """_build_keystroke_emitter() should return a KeystrokeEmitter instance."""
        from src.interceptor_builder import HotkeyInterceptorBuilder

        mock_translator = MagicMock()
        builder = HotkeyInterceptorBuilder()
        result = builder._build_keystroke_emitter(mock_translator)
        
        assert hasattr(result, 'type_text')
        assert hasattr(result, 'emit_keycodes')

    def test_build_clipboard_manager_returns_helper(self):
        """_build_clipboard_manager() should return a ClipboardManager instance."""
        from src.interceptor_builder import HotkeyInterceptorBuilder

        builder = HotkeyInterceptorBuilder()
        result = builder._build_clipboard_manager()
        
        assert hasattr(result, 'read_text')
        assert hasattr(result, 'write_text')

    def test_build_name_transformer_returns_transformer(self):
        """_build_name_transformer() should return a ClipboardNameTransformer instance."""
        from src.interceptor_builder import HotkeyInterceptorBuilder

        builder = HotkeyInterceptorBuilder()
        result = builder._build_name_transformer()
        
        assert hasattr(result, 'transform')

    def test_build_action_executor_returns_executor(self):
        """_build_action_executor() should return a HotkeyActionExecutor instance."""
        from src.interceptor_builder import HotkeyInterceptorBuilder

        mock_emitter = MagicMock()
        mock_clipboard = MagicMock()
        mock_transformer = MagicMock()
        
        builder = HotkeyInterceptorBuilder()
        result = builder._build_action_executor(mock_emitter, mock_clipboard, mock_transformer)
        
        assert hasattr(result, 'execute')

    def test_build_hotkey_handler_returns_handler(self):
        """_build_hotkey_handler() should return a HotkeyHandler instance."""
        from src.interceptor_builder import HotkeyInterceptorBuilder

        mock_executor = MagicMock()
        builder = HotkeyInterceptorBuilder()
        result = builder._build_hotkey_handler(mock_executor)
        
        assert hasattr(result, 'handle')

    def test_build_section_keycode_resolver_returns_resolver(self):
        """_build_section_keycode_resolver() should return a SectionKeycodeResolver instance."""
        from src.interceptor_builder import HotkeyInterceptorBuilder

        builder = HotkeyInterceptorBuilder()
        result = builder._build_section_keycode_resolver()
        
        assert hasattr(result, 'resolve_for_device')
        assert '`' in result.section_chars

    def test_build_section_keycode_resolver_uses_settings_chars(self):
        """_build_section_keycode_resolver() should use custom configured chars."""
        from src.interceptor_builder import HotkeyInterceptorBuilder

        mock_settings = MagicMock()
        mock_settings.get_section_chars.return_value = ["§"]

        builder = HotkeyInterceptorBuilder()
        result = builder._build_section_keycode_resolver(settings=mock_settings)

        assert result.section_chars == ["§"]

    def test_build_sequence_tracker_configured_with_settings(self):
        """_build_sequence_tracker() should configure tracker with settings data."""
        from src.interceptor_builder import HotkeyInterceptorBuilder

        mock_settings = MagicMock()
        mock_settings.get_section_keycodes.return_value = [96]
        mock_settings.get_section_chars.return_value = ["`"]
        mock_settings.get_bindings.return_value = []
        
        mock_translator = MagicMock()
        
        builder = HotkeyInterceptorBuilder()
        result = builder._build_sequence_tracker(mock_settings, mock_translator)
        
        assert hasattr(result, 'handle_event')

    def test_build_interceptor_returns_hotkeyinterceptor(self):
        """_build_interceptor() should return a HotkeyInterceptor instance."""
        from src.interceptor_builder import HotkeyInterceptorBuilder

        builder = HotkeyInterceptorBuilder()
        
        mock_components = {
            'keyboard_finder': MagicMock(),
            'pointer_finder': MagicMock(),
            'hotkey_handler': MagicMock(),
            'settings': MagicMock(),
            'keystroke_emitter': MagicMock(),
            'sequence_tracker': MagicMock(),
            'section_keycode_resolver': MagicMock(),
            'translator': MagicMock(),
        }
        
        result = builder._build_interceptor(**mock_components)
        
        assert hasattr(result, 'run')

    def test_overlay_builds_when_command_overlays_need_ui(self):
        """Kitty overlays should get a visible overlay without sequence popups."""
        from src.feature_flags import FeatureFlags, KITTY_OVERLAYS
        from src.interceptor_builder import HotkeyInterceptorBuilder

        builder = HotkeyInterceptorBuilder(feature_flags=FeatureFlags({KITTY_OVERLAYS}))

        with patch("src.interceptor_builder.build_overlay_controller") as factory:
            factory.return_value = MagicMock()
            result = builder._build_overlay()

        assert result is factory.return_value

    def test_overlay_is_null_when_no_overlay_backed_feature_is_enabled(self):
        """No selected overlay-backed feature should build a real overlay."""
        from src.feature_flags import FeatureFlags, SOUND_EFFECTS
        from src.interceptor_builder import HotkeyInterceptorBuilder
        from src.overlay.overlay_protocol import NullOverlayController

        builder = HotkeyInterceptorBuilder(feature_flags=FeatureFlags({SOUND_EFFECTS}))

        with patch("src.interceptor_builder.build_overlay_controller") as factory:
            result = builder._build_overlay()

        factory.assert_not_called()
        assert isinstance(result, NullOverlayController)

    def test_notes_stores_share_one_git_sync(self):
        """current/used/done stores must share one NotesGitSync instance.

        The notes overlay opens a session-wide commit batch on the active
        store's sync; because that batch is per-NotesGitSync, only a shared
        instance lets mutations against the used/done collections (recovering a
        done task, deleting a used note) defer into the batch and flush in the
        background on close instead of committing+pushing synchronously on the
        hotkey thread. A separate sync per store reintroduces that lag.
        """
        from pathlib import Path

        from src.feature_flags import FeatureFlags, NOTES_OVERLAY
        from src.interceptor_builder import HotkeyInterceptorBuilder
        from src.notes.git_sync import NotesGitConfig

        builder = HotkeyInterceptorBuilder(feature_flags=FeatureFlags({NOTES_OVERLAY}))
        git_config = NotesGitConfig(
            mode="git",
            repo_dir=Path("/tmp/does-not-need-to-exist"),
            repo_slug="owner/repo",
            auto_commit=False,
        )
        with patch("src.interceptor_builder.NotesGitConfig.load", return_value=git_config):
            with patch.dict("os.environ", {}, clear=False) as _:
                import os

                os.environ.pop("KBW_NOTES_FILE", None)
                active = builder._build_notes_store()
                history = builder._build_notes_history_store()
                done = builder._build_notes_done_store()

        assert active.sync is not None
        assert active.sync is history.sync
        assert active.sync is done.sync

    def test_sound_player_enabled_only_by_sound_effects(self):
        """Binding sounds depend solely on the sound_effects component; the
        deadline notifier no longer plays any notification sound."""
        from src.feature_flags import DEADLINE_NOTIFICATIONS, SOUND_EFFECTS, FeatureFlags
        from src.interceptor_builder import HotkeyInterceptorBuilder

        no_sound = HotkeyInterceptorBuilder(
            feature_flags=FeatureFlags({DEADLINE_NOTIFICATIONS})
        )
        assert no_sound._build_sound_player().enabled is False

        with_sound = HotkeyInterceptorBuilder(
            feature_flags=FeatureFlags({SOUND_EFFECTS})
        )
        assert with_sound._build_sound_player().enabled is True


def test_background_push_uses_taskbar_helper(monkeypatch):
    """Route running and completed pushes to the taskbar process.

    Parameters: monkeypatch - isolates desktop environment and helper launch.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    import subprocess
    from types import SimpleNamespace

    from src.interceptor_builder import HotkeyInterceptorBuilder
    from src.notes.job_queue import KIND_REPO_PUSH

    monkeypatch.setenv("DISPLAY", ":99")
    monkeypatch.delenv("KBW_DISABLE_OVERLAY", raising=False)
    builder = HotkeyInterceptorBuilder(logger=MagicMock())
    process = MagicMock()
    process.poll.return_value = None
    spawn = MagicMock(return_value=process)
    renderer_subprocess = SimpleNamespace(
        Popen=spawn, PIPE=subprocess.PIPE, DEVNULL=subprocess.DEVNULL,
    )
    with (
        patch.object(builder.feature_flags, "is_enabled", return_value=True),
        patch("src.overlay.overlay_controller._find_gi_interpreter", return_value="/usr/bin/python3"),
        patch("src.overlay.overlay_controller.subprocess", renderer_subprocess),
    ):
        coordinator = builder._build_job_coordinator()
        try:
            job = coordinator.queue.enqueue(kind=KIND_REPO_PUSH, label="Example")
            coordinator.queue.mark_running(job.id, message="Pushing")
            coordinator.panel.refresh()
            coordinator.panel.overlay.flush()
            coordinator.queue.finish(job.id, success=True, message="Pushed")
            coordinator.panel.refresh()
            coordinator.panel.overlay.flush()

            assert [Path(part).name for part in spawn.call_args.args[0]] == ["kbw-job-indicator"]
            frames = "".join(call.args[0].decode() for call in process.stdin.write.call_args_list)
            assert "1 running" in frames and "Git push: Example" in frames
            assert "1 done" in frames and "Pushed" in frames
            assert "POSITION" not in frames and "SHOW" not in frames
        finally:
            coordinator.panel.stop()
    print(None)
