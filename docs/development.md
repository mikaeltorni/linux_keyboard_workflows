# Architecture and project structure

[Back to the README](../README.md)

How the code is organized, for contributors.

## Architecture

```mermaid
flowchart TD
    Main[main.py] --> Builder[src/interceptor_builder.py]
    Builder --> Interceptor[src/interceptor.py]
    Builder --> Finder[src/keyboard/finder.py]
    Builder --> Tracker[src/hotkey/sequence_tracker.py]
    Builder --> Handler[src/hotkey/handler.py]
    Builder --> Notes[src/notes/notes_store.py]
    Builder --> Clipboard[src/output/clipboard_manager.py]
    Finder --> Interceptor
    Interceptor --> Tracker
    Tracker --> Router[src/hotkey/event_router.py]
    Handler --> Executor[src/hotkey/action_executor.py]
    Executor --> Clipboard
    NotesMode[src/hotkey/notes_mode.py] --> Notes
    NotesMode --> Clipboard
    Native[src/native.py] --> Rust[rust/ native workspace]
```

- `main.py` delegates dependency wiring to `HotkeyInterceptorBuilder` in `src/interceptor_builder.py` so construction stays centralized and testable.
- Every detected keyboard-capable device is intercepted concurrently; scores only control diagnostic order and never disable a keyboard model. Input topology is checked every 100 ms, so hot-added or replugged keyboards join automatically, while the service stays alive when none are connected.
- Large reviews keep patch text in the overlay. The review loader reports file counts and the snapshot ID, so opening a review or pressing **Esc** does not print the entire diff to tmux.
- A watchdog releases physical keyboard and menu pointer grabs if input forwarding makes no progress for five seconds. It logs the stalled thread's function stack as `interceptor.py_input_stall_grabs_released` in `.log/phrase_automation.log`; the app exits so the tmux runner can start a clean session.
- **§+0** (main-row or keypad 0), **§+Right**, and reviews opened from a Notes task resolve their targets in the background. Typing and scrolling still reach the desktop while the review is being prepared. Press **Esc** to cancel a pending review or **§** to start a new shortcut.
- Notes views use the latest repository permission result while a worker refreshes it. A project with no result yet is treated as having vibe mode off for that view. Automatic pushes still check the destination and its authorization before pushing.
- Clipboard operations are grouped into platform-specific strategies (Wayland, X11, PowerShell, Gtk/Tk) and attempted in priority order.
- Project bindings are generated via small, focused helpers to keep the root scan and sequence generation logic easy to follow.

## Project structure

- `rust/` — Rust workspace owning the native command, title, launcher, notes, overlay, and settings implementations.
- `dist/` — generated native artifacts; create them with `bash scripts/build_rust_tools.sh` before running from a fresh checkout.

```
src/
├── __init__.py              # Package root
├── base_component.py        # Base class for all components (debug logging)
├── cli.py                   # CLI argument parser
├── debug_logger.py          # Debug logger utility
├── hotkey_binding.py        # Hotkey binding dataclass (shared across packages)
├── interceptor.py           # Main keyboard event interceptor
├── interceptor_builder.py   # Dependency wiring / factory
├── keystroke_emitter.py     # uinput keystroke emission
├── native.py                # Calls the native library in this process
├── shortcut_tool.py         # Shortcut questions for the native library
├── clipboard_name_transformer.py  # Transform clipboard text to identifiers
├── hotkey/                  # Hotkey interception domain
│   ├── __init__.py          # Re-exports: all hotkey components
│   ├── handler.py           # Reacts to detected hotkey presses
│   ├── action_executor.py   # Executes actions from bindings (clipboard, commands)
│   ├── command_mode.py      # Collects free-form command-overlay input
│   ├── notes_mode.py        # § notes overlay: browse/compose/paste stashed notes
│   ├── line_editor.py       # Reusable single-line editor (command + notes compose)
│   ├── modifier_tracker.py  # Tracks held & forwarded modifiers (Ctrl/Alt/Shift)
│   ├── sequence_tracker.py  # Tracks prefix-triggered sequences (delegates to EventRouter)
│   ├── event_router.py      # Routes events through capture pipeline
│   ├── config_loader.py     # Loads configuration from JSON
│   └── settings.py          # Stores key code and binding configuration
├── keyboard/                # Keyboard discovery & translation domain
│   ├── __init__.py          # Re-exports: all keyboard components
│   ├── constants.py         # KEYSYM_SYMBOL_MAP, IGNORED_KEYSYMS
│   ├── finder.py            # Locates suitable keyboard input devices
│   ├── translator.py        # Converts between characters and key codes
│   ├── section_keycode_resolver.py  # Resolves section/backtick key codes per device
│   ├── scorer.py            # Scores candidate keyboard devices
│   └── keymap_resolver.py   # Builds keycode mappings from system layout
├── notes/                   # Persistent § notes/prompt stash
│   ├── __init__.py          # Re-exports: NotesStore
│   ├── notes_store.py       # JSON notes storage and lossless text migration
│   ├── backup.py            # Private timestamped backups before note rewrites
│   ├── goal_refinement.py   # Qwen clarification and concise Goal refinement
│   └── project_system_prompt.py  # Qwen-backed prompt + exact-path Git commit
└── output/                  # Clipboard output strategies
    ├── __init__.py          # Re-exports: all clipboard components
    ├── clipboard_manager.py # Orchestrates read/write strategies
    ├── clipboard_read.py    # Read strategies (Wayland, X11, PowerShell)
    ├── clipboard_write.py   # Write strategies (wl-copy, xclip, Gtk/Tk)
    └── clipboard_commands.py# Command executor for clipboard operations

tests/
├── __init__.py
├── test_base_component.py
├── test_clipboard_manager.py
├── test_debug_logger.py
├── test_hotkey_binding.py
├── test_hotkey_config_loader.py
├── test_hotkey_handler.py
├── test_hotkey_settings.py
├── test_interceptor.py
├── test_interceptor_lifecycle.py
├── test_keyboard_finder.py
├── test_keystroke_emitter.py
├── test_shortcut_discovery.py
├── test_section_keycode_resolver.py
├── test_system_keymap_resolver.py
├── test_cli.py
├── test_clipboard_name_transformer.py
├── test_hotkey_action_executor.py
└── test_interceptor_builder.py
```

## Todo

- Add text output for specific prompt files.
