# Linux Keyboard Workflows — Linux hotkeys and Git worktree review

This repository is part of [Mt_stack](https://github.com/mikaeltorni/mt_stack), a collection of independent Linux setup projects.

[![Last commit](https://img.shields.io/github/last-commit/mikaeltorni/linux_keyboard_workflows)](https://github.com/mikaeltorni/linux_keyboard_workflows/commits/master)
[![Commit activity](https://img.shields.io/github/commit-activity/m/mikaeltorni/linux_keyboard_workflows)](https://github.com/mikaeltorni/linux_keyboard_workflows/graphs/commit-activity)
[![Issues](https://img.shields.io/github/issues/mikaeltorni/linux_keyboard_workflows)](https://github.com/mikaeltorni/linux_keyboard_workflows/issues)

Keyboard-first hotkeys, text expansion, saved commands, notes, and Git worktree review for Linux desktops.

[MT Stack](https://github.com/mikaeltorni/mt_stack) can prepare the required Linux Agent Command Center worktree-lag module before applying Linux Keyboard Workflows. The `pa` CLI and existing service and configuration identifiers remain compatible. Use `§cpa` to open this checkout.

The default `§ctws` directory sequence opens the local
`~/projects/linux_task_workspaces` Rust workspace-manager repository.

[Install](#install) · [Hotkeys](#hotkeys) · [Installer lifecycle](#installer-lifecycle) · [MIT License](LICENSE.md)

## Repository dependencies

Linux Keyboard Workflows runs from its own checkout and requires **Agent Command
Center (ACC)**. ACC provides the worktree lag API and the agent session
commands and status consumed by Notes.

- **Installer support:** the maintained MIT library is included in
  `.installer-support/`, with its license and verifiable source manifest.
  Framework discovery works offline without a private checkout or credentials.
- **Runtime (optional, review acceptance/editing):**
  [`linux_kitty_terminal_description`](https://github.com/mikaeltorni/linux_kitty_terminal_description)
  owns the shared OpenRouter/Qwen request and key loading used to generate a
  conventional commit subject, while Grok Build or Cursor provides the jump-to-line editor
  handoff. The desktop setup chain installs both before Linux Keyboard Workflows. A
  standalone install keeps review/browsing available and fails an unavailable
  action clearly without committing or losing review state.
- **Runtime (optional, notes reset-scheduling):**
  [`linux_taskbar_agentic_coding_cli_status_bar`](https://github.com/mikaeltorni/linux_taskbar_agentic_coding_cli_status_bar)
  (the `agentic-cli-status` taskbar poller) publishes every coding CLI's
  rate-limit windows — including each window's reset instant — to
  `$XDG_STATE_HOME/agentic-cli-status/status.json`. The notes overlay's **R**
  key reads that snapshot to arm a note for the next reset (see the Notes
  Overlay section). When the service is not installed the **R** affordance is
  hidden and every other feature is unaffected.

See the [MT Stack linked projects](https://github.com/mikaeltorni/mt_stack#linked-public-projects) for the other workstation components.

## Requirements

- **Tested on:** Ubuntu 24.04.5 LTS (x86_64) with GNOME Shell 46 on X11.
- Linux (uses `/dev/input/event*`)
- Python 3.13+
- Clipboard helpers: one of `wl-clipboard`, `xclip`, or `xsel` for clipboard-powered hotkeys (PyGObject/GTK or Tk are used as fallbacks when available).
- Optional feature modules install their own runtime packages. Overlay-backed
  modules install system PyGObject with the GTK 3 typelib (`python3-gi`,
  `python3-gi-cairo`, `gir1.2-gtk-3.0`) plus `x11-utils` /
  `x11-xserver-utils`; sound effects install `ffmpeg`; kitty overlays install `kitty`; clipboard name transforms
  install `wl-clipboard` and `xclip`.

## Install

Clone the repository and inspect its installer components and defaults:

```bash
git clone --depth 1 https://github.com/mikaeltorni/linux_keyboard_workflows.git
cd linux_keyboard_workflows
bash install.sh --list-components
```

Use the [MT Stack workstation profile](https://github.com/mikaeltorni/mt_stack#install-the-workstation-profile)
to select `linux_keyboard_workflows` and prepare its ACC prerequisite. Both
repositories can be cloned from GitHub without signing in.

For a direct installation, run `bash install.sh --default` in the
[Linux Agent Command Center checkout](https://github.com/mikaeltorni/linux_agent_command_center).
Then run these commands from the Linux Keyboard Workflows checkout.

```bash
bash install.sh --default
pa help
```

The installer requires ACC’s worktree lag API before changing installed state.
It looks first in `~/.local/bin` and then under `ACC_DIR/scripts`.
The default source checkout is `~/projects/linux_agent_command_center`. For local
development, run `uv sync` in this checkout.

## Run

```bash
uv run python main.py
```

The interceptor automatically scans available `/dev/input/event*` devices, prints the ranked keyboard candidates, and grabs the most suitable one. You may need `sudo` or udev rules to access `/dev/input/event*`.
It also inspects the chosen keyboard for section/backtick key codes (e.g., `KEY_GRAVE`, `KEY_102ND`, `KEY_BACKSLASH`) using your active keymap (characters like `` ` ``, `~`, and `§`). Layout-aware checks prevent ordinary layout keys such as Nordic `<`/`>` from being treated as section hotkeys.

## Architecture

- `main.py` delegates dependency wiring to `HotkeyInterceptorBuilder` in `src/interceptor_builder.py` so construction stays centralized and testable.
- Every detected keyboard-capable device is intercepted concurrently; scores only control diagnostic order and never disable a keyboard model. Input topology is checked every 100 ms, so hot-added or replugged keyboards join automatically, while the service stays alive when none are connected.
- Large reviews keep patch text in the overlay. The review loader reports file counts and the snapshot ID, so opening a review or pressing **Esc** does not print the entire diff to tmux.
- A watchdog releases physical keyboard and menu pointer grabs if input forwarding makes no progress for five seconds. It logs the stalled thread's function stack as `interceptor.py_input_stall_grabs_released` in `.log/phrase_automation.log`; the app exits so the tmux runner can start a clean session.
- **§+0** (main-row or keypad 0), **§+Right**, and reviews opened from a Notes task resolve their targets in the background. Typing and scrolling still reach the desktop while the review is being prepared. Press **Esc** to cancel a pending review or **§** to start a new shortcut.
- Notes views use the latest repository permission result while a worker refreshes it. A project with no result yet is treated as having vibe mode off for that view. Automatic pushes still check the destination and its authorization before pushing.
- Clipboard operations are grouped into platform-specific strategies (Wayland, X11, PowerShell, Gtk/Tk) and attempted in priority order.
- Project bindings are generated via small, focused helpers to keep the root scan and sequence generation logic easy to follow.

### Sequence Overlay

While the `§` key starts a sequence, the characters you type are suppressed by
the interceptor and never reach the focused window, so there was previously no
visual feedback. A small, semi-transparent text box now appears centred on the
configured primary monitor showing what you have typed so far. It opens empty
(the full command list is suppressed to avoid clutter) and, as soon as you type
the first character, lists the configured commands whose sequence starts with
what you have typed — e.g. typing `c` lists `ctwc` and every other `c…` binding —
so you can see the available completions. The box disappears as soon as the
sequence completes, flushes, or is cancelled. The overlay caps its width inside
that monitor and wraps long content onto additional lines instead of drifting
off-screen or across monitors.

Suggestions are ordered by recency: commands you have executed before float to
the top (most recent first) with a compact last-used age right-aligned in a
shared column a fixed gap past the longest description, e.g.
`cm — installation_scripts — Open installation scripts project        23h ago`.
Ages use `s/m/h/d/w/m/y` units that roll over at their natural maximums (59s →
1m, 59m → 1h, 23h → 1d, 6d → 1w, 4w → 1m, 11m → 1y). Never-used commands follow
in their configuration order without an age. Timestamps are stored in the
gitignored, runtime-generated `command_usage.json` at the repo root (override
with `KBW_COMMAND_USAGE_FILE`), deliberately outside the
committed configuration.

### Saved terminal commands (prototype)

`§scp` opens the normal command editor and saves the submitted command only for
the focused terminal's current directory; `§scg` saves it globally. The focused
cwd is resolved using the same active-terminal lookup as the Kitty launchers,
but on a background worker so the input interceptor never waits on X11 or
`/proc`. The commands are stored in gitignored `saved_commands.json` (override
with `KBW_SAVED_COMMANDS_FILE`) and remain completely separate
from notes and hotkey configuration.

Press `§e` to open the saved-command search overlay. Type a fragment after it,
for example `§enpx`, to filter project-local commands plus globals. Results are
ordered by last use, show a compact last-used timestamp (or `never used`), and
can be navigated with Up/Down or the mouse wheel. Right or Enter types the
selected command into the focused terminal without executing it. Project cwd
lookup begins on the initial `§` press and refreshes the open list immediately,
so the full list appears without requiring an extra key. Terminal emulators do
not provide a portable API for their unsubmitted input buffer, so this prototype
intentionally asks for the command in the overlay rather than scraping the text
already being edited at the shell prompt.

Because the interceptor runs inside an isolated `uv` environment that does not
contain PyGObject, the overlay is rendered by a separate GTK process
(`src/overlay/overlay_helper.py`) launched with the system Python interpreter
and driven over a tiny stdin command protocol (`SHOW` / `UPDATE <text>` /
`HIDE` / `QUIT`). The helper uses XWayland when `DISPLAY` is available because
GTK3 Wayland compositors do not honour absolute top-level window coordinates;
login-started processes recover Mutter's current user-owned Xauthority file
from `XDG_RUNTIME_DIR`. The runner exports the same recovered cookie before the
main process starts, keeping `xrandr`-derived notes sizing available after a
reboot. The overlay is always centred on the configured primary monitor rather
than monitor enumeration order — except the code-review overlay, which
prefers the tallest portrait display by default
(see [Worktree Code Review](#worktree-code-review--right)). When no display or
PyGObject interpreter is present the pipeline transparently uses a no-op
overlay, so nothing breaks headlessly.

Overlay module layout (`src/overlay/`):

```
overlay/
├── __init__.py            # Re-exports OverlayController / NullOverlayController
├── overlay_protocol.py    # Overlay interface + no-op NullOverlayController
├── caret_locator.py       # Configured primary monitor used for placement
├── overlay_window.py      # Translucent, auto-sizing GTK popup widget
├── overlay_helper.py      # System-python GTK process driven over stdin
├── text_protocol.py       # Escape/unescape so multi-line lists fit one line
└── overlay_controller.py  # SubprocessOverlayController + build factory
```

## Project Structure (Updated)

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
├── project_binding_generator.py  # Auto-generate bindings from project dirs
├── sequence_generator.py    # Unique prefix-safe hotkey sequences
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
│   ├── config_loader.py     # Loads configuration from JSON (moved from root)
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
├── test_hotkey_config_loader.py         # Updated import path
├── test_hotkey_handler.py               # NEW: HotkeyHandler tests
├── test_hotkey_settings.py              # Updated import path
├── test_interceptor.py                  # Split: unit method tests (506 lines)
├── test_interceptor_lifecycle.py        # NEW: lifecycle/integration tests (192 lines)
├── test_keyboard_finder.py              # NEW: KeyboardFinder tests
├── test_keystroke_emitter.py            # NEW: KeystrokeEmitter tests
├── test_project_binding_generator.py
├── test_section_keycode_resolver.py     # NEW: SectionKeycodeResolver tests
├── test_system_keymap_resolver.py
├── test_cli.py                          # NEW: CLIArgumentsParser tests (4)
├── test_clipboard_name_transformer.py   # NEW: ClipboardNameTransformer tests (11)
├── test_hotkey_action_executor.py       # NEW: HotkeyActionExecutor tests (9)
└── test_interceptor_builder.py          # NEW: HotkeyInterceptorBuilder tests (15)
```

## Hotkeys

Hold either **Super** key to use desktop shortcuts while review, Notes or
another keyboard overlay stays open. For example, **Shift+Super+S** opens
the GNOME screenshot tool on desktops with that binding. You can press
Shift or Super first. Release Super to resume navigating the overlay.

Two shortcuts use **Ctrl+Super** in specific contexts. **Ctrl+Super+J**
returns to a suspended review. **Ctrl+Super+1** through **Ctrl+Super+0**
apply agent presets in the editable Notes list, inline editor and composer.
Outside those contexts the chords pass to the desktop, so you can still
select numbered terminals while reviewing a diff.

Hold either Super key and press the key above Tab (`§` on Nordic layouts) to
use Agent Command Center's unread finished-task cycle. Hold Left Alt with that
same key to open the Agent Command Center status taskbar menu. Linux Keyboard Workflows
forwards both desktop chords, including the section-key press, repeat, and
release, without starting or restarting a prefix capture. Right Alt (AltGr)
retains its normal section-key behavior. The bare section key still opens its
usual sequence.

Press the section/backtick key (`§`/`\``) followed by a sequence to type commands into the focused window. The loader scans `~/projects` at startup and creates a `change_directory` binding for every folder it finds (sequence is derived from the folder initials). Current defaults:
- `§tn` — Format clipboard text as an identifier: transforms text like `[SOC Agent] Security Alert Analysis & SIEM Query Generator` into `SOC_AGENT_Security_Alert_Analysis_SIEM_Query_Generator`, types it, and updates the clipboard when possible.
- `§tw` — Show Agent Command Center linked worktrees for the focused Kitty window in the § overlay: each repository identity with its worktree name and path. `T` then `W` after `§` avoids a prefix clash with `§tn`.
- `§pam` — Attach to the Linux Keyboard Workflows tmux session.
- `§par` — Restart the Linux Keyboard Workflows service.
- `§cst` — Open the Mt_stack hub. The legacy installer keeps `§cm`.
- `§camp` — Open Active Monitor Placement.
- `§ctc` — Open the Codex token counter dependency.
- `§cpp` — Open Programming Prompts. The `§pp` alias still works.
- `§cseo` — Open Repository SEO Optimization. The `§seo` alias still works.
- `§cwh` and `§cdr` — Open Whisper Speech to Text and Discord Rich Presence.
- `§cdv`, `§cbmj` and `§cch` — Open the dummy Vibe, MENOJALKA and chess analysis projects. Their previous aliases still work.
- `§csm` — Open the system status monitor project.
- `§ccc` — Open the Linux Codex Claude Code setup project.
- `§clsb` — Open the Linux Coding Agents Status Bar project.
- `§ctwc` — Open the Linux Taskbar Window Count project.
- `§cx` — Open the local Codex source fork.
- `§gcl` — Clone the Git repository URL on the clipboard into `~/projects` in a new Kitty terminal on the current workspace.
- `§ki` — Open one kitty terminal running a command (see Kitty Command Overlays).
- `§km` — Open one kitty terminal per subfolder, each running the same command.
- `§d` — When the optional `devbuild` component is installed, show the commit
  currently loaded by Linux Keyboard Workflows plus its branch and worktree in a
  dark, bottom-centred overlay. The status stays visible until the next `§`
  command begins or the app reloads.
- `§cac` — Type a `cd` command for `~/projects/linux_agent_command_center` into
  the focused window without executing it. Directory shortcuts stay silent
  after typing their path.
- `§w*` — Open project directories under `~/projects`; generated descriptions use `Open <name> project`.
Avoid configuring overlapping sequences that are prefixes of one another; each sequence should be unique without needing Enter to disambiguate.

### Clone from the Clipboard

Copy a single Git clone URL, such as
`https://github.com/owner/repo.git` or `git@github.com:owner/repo.git`.
Press `§`, then `g`, `c`, and `l`. Kitty opens on the current workspace,
runs `git clone` in `~/projects`, and leaves a shell open when Git finishes.
The shortcut accepts HTTP(S), SSH, Git, FTP(S), and local `file://` URLs.
The installer’s **Kitty commands** component enables it, and `F1` help lists
it under **§ PREFIX COMBOS**.

### Sound Effects

Sound feedback is action-specific. Bindings can set a per-binding `"sound"` path in `default.json`, or use the top-level `"default_sound"` (`sounds/command.mp3`) when an action supports sound and has no binding-specific sound. `change_directory` actions ignore both settings, so path shortcuts such as `§cac` type `cd <path>` silently and leave it ready to review or run. Command-overlay sounds play when their overlay opens. Playback uses the first available backend (`ffplay`, `mpv`, `paplay`, `aplay`) in a detached process, so a missing player or file never affects interception. The bundled effects live in `sounds/` (`kitten.mp3`, `command.mp3`).

### Idle-Agent Auto-Shutdown (`Alt+S`)

Press **`Alt+S`** in the active notes list to arm a system shutdown that fires once **every** running agent tmux session (`acc-*`) has stopped printing output. Useful for overnight batch runs: arm it, walk away, and the host powers off after the last agent finishes.

While armed, a big countdown banner is pinned at the **very top of the notes menu**, above the next-24h event timeline:

```
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
⏻  AUTO-SHUTDOWN IN   ⏳  9:12
all 3 agents quiet — powering off   ·   Alt+S to cancel
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
```

The clock holds near the full window while agents are still printing and counts down once the fleet goes quiet. Press `Alt+S` again to cancel. Plain `S` is unchanged (it still opens the filter) — only `Alt+S` touches shutdown.

**It can never arm with zero agents running.** Pressing `Alt+S` with no live agent session shows `⚠ start an agent first — auto-shutdown needs a running agent to arm` and does nothing. If every agent session ends *while* armed, the countdown **auto-disarms** rather than powering off a desktop you came back to.

#### Cancelling

There are three independent ways out, so a pending poweroff is never a one-way door:

1. **`Alt+S`** in the active list — cancels at any point, including *after* the countdown reached zero (it runs `shutdown -c` to abort the pending shutdown, and the banner switches to `⏻ SHUTDOWN ISSUED — Alt+S to abort it now`).
2. **A red corner toast** at the 60-second mark (`warn_seconds`) — fires even with the notes overlay closed, so you are never surprised: `⏻ AUTO-SHUTDOWN IN 45s · §+↓ then Alt+S to cancel — or run: shutdown -c`.
3. **`shutdown -c` from any terminal** — works even if this app is unresponsive. This is why the default command is the *scheduled* `shutdown -h +1` rather than `systemctl poweroff`: the OS gives a one-minute grace period, broadcasts a wall warning to every terminal, and stays abortable. `systemctl poweroff` has no such escape hatch.

Cancelling clears the latch, so the shutdown can be armed again afterwards.

Detection reuses the same per-pane write fingerprinting the monitor already performs, so scrollback growth and CLI status chrome (elapsed-work counters, usage notices) do **not** count as output. Further safeguards: the countdown restarts from the moment you arm (already-quiet panes never trip an instant shutdown) and the command fires at most once per countdown.

Timing and the commands are optional overrides in `~/.config/Linux Keyboard Workflows/auto-shutdown.json` (path override: `KBW_AUTOSHUTDOWN_CONFIG`). No config file is needed — the hotkey works out of the box:

```json
{
  "idle_seconds": 600,
  "warn_seconds": 60,
  "command": ["shutdown", "-h", "+1"],
  "cancel_command": ["shutdown", "-c"],
  "arm_on_start": false
}
```

- `idle_seconds` — quiet window before shutting down (floored at 30s; default 600s).
- `warn_seconds` — remaining time at which the corner toast fires (default 60s).
- `command` — argv (or a single string) run to shut down; defaults to `shutdown -h +1`. If you override this with an immediate command such as `systemctl poweroff`, you give up the OS-level grace period and `cancel_command` will have nothing to abort.
- `cancel_command` — argv that aborts a pending shutdown; defaults to `shutdown -c`.
- `arm_on_start` — come up already armed; still subject to the live-agent rule. Defaults to `false` (the legacy `enabled` key is accepted as an alias).

The banner and hotkey ride on the notes/agent monitor, so they require the `notes_overlay` component.

### Kitty Command Overlays (`§ki` / `§km` / `§ks`)

Bindings with `"action": "command_overlay"` open a second, colored overlay after the sequence matches and the binding's sound plays (`kitten.mp3` for `§ki`, `§km`, and `§ks`). Type a free-form command into the colored overlay — keystrokes are swallowed, Backspace edits, Esc (or Enter on an empty buffer) cancels — and press Enter to submit. Shift works while typing, so layout-aware shifted symbols (`&`, `(`, `=`, `?`, uppercase letters, …) and chained commands like `cd projects && ls` are supported. The command is handed to the binding's `"script"`:

- `scripts/kitty_single_launcher.py` (`§ki`, warm orange `rgba(255, 111, 60, 0.88)`) opens one kitty terminal in the active window's working directory and runs the command, then drops into an interactive shell (`; exec bash`) so the output stays visible and the terminal — including § hotkeys — remains fully usable.
- `scripts/kitty_multi_launcher.py` (`§km`, turquoise `rgba(0, 184, 169, 0.88)`) opens one kitty terminal per non-hidden subfolder of the active window's working directory, running the command in each. Every mapped window is moved onto the X11 primary monitor before it is tiled, so GNOME's overflow placement cannot send later windows to another display. With `projects/project1..project4`, typing `ls` opens four terminals listing each project. For commands listed in the binding's user-editable `skip_clean_git_for_commands` array (the default commit aliases are `cac`, `ccc`, `clac`, and `qac`), repositories with no staged, unstaged, or untracked changes are removed before any Kitty windows open. Add ` -- project_name` or the compact form ` --project_name` to omit a folder; list several names with spaces. For example, `§cca --phrase_automation` expands `§cca` normally, runs that command in every other project, and does not pass the exclusion token to the shell. This works with every configured command variable, including `§ca`; regular command flags are preserved unless they exactly match a project folder. Without subfolders it falls back to a single terminal.
- `scripts/kitty_split_launcher.py` (`§ks`, purple `rgba(138, 75, 255, 0.9)`) uses the same `~/projects` default fan-out as `§km`, but prefixes the first sorted half of project commands with `cca` and the second half with `ca`. With `projects/project1..project4`, typing `-l -c scan the structure of the project` runs `cca -l -c scan the structure of the project` in `project1` and `project2`, then `ca -l -c scan the structure of the project` in `project3` and `project4`.

Overlay commands can embed other § sequences as variables: typing `§cat ls` expands `§cat` to that binding's payload (`cd ~/projects/linux_automatic_window_tiling`) and inserts `&&` before `ls` before the command is handed to the launcher, so you can hop into any project and run something there in one go. Explicit separators still work, so `§cat && ls` produces the same command. `change_directory` bindings expand to `cd <path>`, `type_command` bindings to their command; unknown or partial tokens are left as typed. The trigger prefix is configurable via the top-level `"command_variable_prefix"` key (default `§`).

A binding can pin its working directory with `"base_dir"` (the default config uses `$HOME/projects` for `§ki`, `§km`, and `§ks`, so the actual user home is resolved at runtime instead of being hardcoded); it is passed to the launcher as `--cwd`. Without `base_dir`, the target directory resolves in order: `--cwd` argument → `KBW_KITTY_CWD` env var → the focused X11 window's shell cwd (via `xprop` + `/proc`) → `$HOME`. Launchers log to `.log/kitty_single_launcher.log` / `.log/kitty_multi_launcher.log` / `.log/kitty_split_launcher.log`, the executor logs script output to `.log/command_overlay.log`, and the launcher scripts support `--dry-run` to print the launch plans as JSON:

```bash
python3 scripts/kitty_multi_launcher.py --command ls --cwd ~/projects --dry-run
```

### AI Command Generation (`§ac`)

Bindings with `"action": "api_command"` open a second, darkened-green overlay after the sequence matches and the binding's sound plays (`sounds/command.mp3`). Type a natural-language prompt into the overlay — keystrokes are swallowed, Backspace edits, Esc (or Enter on an empty buffer) cancels — and press Enter to submit. The prompt is sent to the OpenRouter `qwen/qwen3.7-flash` model, which returns shell command(s); those are pasted verbatim into the focused terminal (no Enter is appended, so you can review before running). A small corner toast reports progress (`§ac: generating…`, `§ac: pasted`, or an error such as `§ac: no OPENROUTER_API_KEY`).

The OpenRouter call runs on a background worker thread; the hotkey interceptor never blocks, so keyboard and pointer input stay live while the model responds. The result is applied on the interceptor loop, keeping all synthetic keystrokes input-safe.

This feature is an optional component (`api_commands`). It requires an `OPENROUTER_API_KEY`, read from the environment or the repository-root `.env` (the installer copies it from `linux_agent_command_center/.env`); the Notes project-system-prompt action reuses the same credential. Requests and results are cached for six hours keyed by prompt + model (set `OPENROUTER_API_COMMAND_CACHE_TTL=0` to disable). Model and timeout are tunable with `OPENROUTER_API_COMMAND_MODEL` and `OPENROUTER_API_COMMAND_TIMEOUT`. Generated commands are parsed from fenced `bash` blocks, raw lines, backslash continuations, and trailing comments; empty or unsafe responses produce no paste.

### Agent-callable note creation and editing

Coding agents can add one todo task without opening the overlay by calling
`pa note-add --text "Complete task wording"`. The command prints JSON containing
the stable note ID, exact notes document, timestamped backup, stored metadata,
and closest-note matches. Use `--project` with a configured project ID, display
name, or repository path; an unknown selector fails instead of silently creating
an untagged task. `--deadline` accepts ISO-8601 values or local calendar phrases
such as `today 18:00`, `tomorrow`, `monday`, and `next sunday`. `--priority`
accepts `high`, `medium`, or `low`, while repeated `--skill` options attach
agent dispatch skills in the initial write.

Use `pa note-update --id ID` with the same metadata options to change one stable
note. `--notify` enables the deadline notification bell in the same one-note
update; `--clear-notify` turns it off. Explicit `--clear-deadline`,
`--clear-project`, `--clear-priority`, and `--clear-skills` flags clear metadata
without deleting or moving the note. Each invocation uses the app's locked
shared-store and notes Git-sync path, so one command adds or updates and commits
one task. This surface intentionally provides no delete operation.

### Sync a missing In Progress console

`! SYNC` beside an In Progress task means the local ACC monitor has no
status, live pane or reopenable session for that task. The warning can
also appear before a task has ever launched. Notes sync carries the task
ID. To bring over its conversation, use `acc save` on the source computer
and `acc load` with the mounted USB stick here. The warning clears on
redraw once the monitor finds the linked session, even with no open pane.

### Launch a Notes task from a terminal

`pa note-launch --id NOTE_ID` opens one todo or In Progress task in a separate
tracked agent terminal, using the same prompt builder, attachments, dispatch
skills, project placement and ACC linkage as the Notes menu. It waits for the
terminal startup watchdog; a todo moves to In Progress only after the terminal
survives startup. Existing In Progress tasks keep their stable ID when relaunched.

```bash
pa note-launch --id NOTE_ID --model gpt-6.1-terra --effort high
pa note-launch --id NOTE_ID --model gpt-6.1-terra --effort high --codex-instance 2
pa help note-launch
```

`--model` and `--effort` default to the task's saved configuration;
`--codex-instance` overrides the login for this launch only. These options do
not rewrite the task configuration or change ACC's selected login. A saved
Notes account that no longer exists falls back to ACC's current default;
an explicitly requested unregistered account is rejected. Each new terminal
gets its own ACC session, run identity and workflow file, including when the
command is invoked inside another agent terminal.

The command preserves the stored task text without appending a session startup suffix.
It prints one JSON result containing the stable note ID, notes path, launch
arguments and any promotion backup; errors exit nonzero. The task must be todo
or In Progress, have an existing configured project path, and use a supported
model/reasoning combination. Tasks requiring the one-agent confirmation must
use the Notes menu. `--notes-file PATH` selects an explicit document; omitting
it resolves the live shared store with its configured Git sync. An inherited
path to that managed session document retains Git sync; foreign file overrides
remain isolated.

### Worktree Code Review (`§` + Right)

Press `§` then **Right** to open the dark-purple review interface. It reads the
Agent Command Center monitor's cached live-session list. When Codex was launched
from the main checkout and created a task worktree afterward, the background
monitor incrementally reads only structured execution-call `workdir` fields and
selects the latest linked task worktree; prompt text, assistant text, and tool
output are ignored. For all harnesses, the live ACC title can select an existing
registered worktree. Resumed idle sessions retain their note link from the ACC
launch registry even when the tracker omits it after restart. Title links accept
both legacy `wt-` names and the worktree skill's
`<project-or-instance>_<type>-<feature>` names (such as
`claude_feat-commit-graph`); ordinary shell titles cannot replace task metadata.
Git scanning, editor launches, OpenRouter,
staging, and committing all run on background workers; none can block the single
grabbed-input event loop.

F4 and other code reviews open on the tallest active portrait display by
default. The number of diff rows follows its height. With no portrait
display, review opens on the primary monitor.
When the review is done, the green close box appears in the middle of the
console where F4 was pressed, not on the review monitor. If you start the close
from the taskbar, the box appears just above the taskbar at the pointer.
The review window keeps a 2% margin on each side, including when another
review opens on the same monitor. The diff and hotkeys share
one frame. Hotkeys and clickable actions stay at the bottom
while the diff scrolls above them. On narrow displays, the shortcuts wrap
onto additional lines.

To always use the primary monitor, choose `primary` at the installer prompt
or run `KBW_REVIEW_MONITOR=primary bash install.sh`. Choose
`vertical` to restore automatic portrait selection.

After installation, set `KBW_REVIEW_MONITOR=primary` or
`KBW_REVIEW_MONITOR=vertical` in
`~/.config/phrase-automation/env`. Reopen review to pick up the file change.
An explicit process environment value takes precedence. If the running app
inherited the old setting, update it there too and relaunch the app.

**Left Alt+Enter** skips the walkthrough and lists the committed push
targets for the selected session. Release Alt and press **Enter** to request
those pushes, or **Esc** to cancel. Keypad Enter also works. Right Alt
(AltGr) stays separate. **F3** and the top-right commit-count review leave
the task open. **F4** also finishes the task when the requests succeed or
enter the queue. A blocked request keeps the task open. If F4 finds no
committed target, it offers the ordinary close confirmation.

The shortcut leaves uncommitted changes untouched. A queued request can
still wait for a merge, an earlier review or the remote. Check the jobs
panel for publication status.

For a tracked ACC session, **F3** reviews committed changes in the linked
checkouts recorded as edited by that exact session. When the terminal shows
an outgoing commit count, click the **top-right activity and Git status box**
to open the same review. **F4** and the Notes finish action use the same list,
including edits in several repositories. When ACC reports no edited
worktrees, **F3** reports that there is nothing to open. **F4**, the Notes
finish action and the taskbar’s **Alt+click → Close and mark Done** ask for
confirmation. **Enter** closes the selected session and moves its linked
task to Done. **Esc** keeps both open. No changes are approved or pushed.
If you expected a diff, cancel and retry once ACC has refreshed its session
list. Missing or stale session data can also leave the list of edits empty.

The background review worker publishes pending F3 totals in
`session_review_stats.json` beside ACC’s status snapshot. Hover a taskbar tile
to see the unreviewed commit count and lines added and deleted across that
terminal’s prepared ranges. Approved deliveries awaiting publication count
as zero. After a queued push, published worktrees can still appear in F3
as read-only context without adding to the totals. A background scan can lag
a new commit or approval.

A branch push review waits if the proposed range would include inherited
commits outside the task's own history.

**Release imports in F3 and F4.** When a task starts by merging a verified
upstream release, the review shows the imported line counts separately.
For example, `Accepted 801,715 lines (+620,152 -181,563) from contributions
external to this machine` counts additions plus deletions in that checkout.
The release files stay out of the checklist. Later local commits remain in
review, and F4 includes uncommitted changes. In a multi-worktree F4 review,
press **Right** or **Enter** to continue past an import summary with no local
changes left. The summary neither approves local changes nor pushes commits.

Git must match the incoming parent to a fetched
`refs/remotes/upstream/releases/` commit. The same rule covers a task merged
back into its original base. The import includes conflict resolutions made
in the release merge. Keep custom edits in separate commits afterward.
If the boundary is uncertain or earlier local edits would be hidden, the
full range stays visible.

When one CLI has several worktrees, **F3** and **F4** group the files in a
single **WORKTREES** box on the right. Each checkout has its own file list
directly beneath its name. Horizontal lines separate checkouts. **▶** points
to the checkout and file shown on the left. Long lists follow the selection.
If checkout names repeat, the list includes parent directories.

- **Right** visits the next unseen page. One press per page is enough,
  even when a long line wraps across pages; Down is never required. After you have
  seen every page, **Right** checks the file and advances to the next file in that
  checkout. When every file has a **✓**, the checkout name gets a **✓** too.
  Press **Right** again to advance straight to the next worktree and keep
  reviewing. On the final worktree, **Enter** finishes the review.
- **Ctrl+↑** selects the previous checkout and **Ctrl+↓** selects the next.
  Both wrap around. With only one checkout, Ctrl+↑/↓ still scrolls ten lines.
  The review window and **WORKTREES** box stay open while the next diff loads.
  In **F4**, a checkout you already finished stays selected when you return to
  it. Press **Right** or **Enter** to continue to one that still needs review.
  Checking `README.md` in one checkout leaves the others untouched.
- **F3** can show committed changes marked **review only** when Git can
  verify the branch starting point but the range is ineligible for a push.
  Checkmarks on these ranges grant no approval.
  For an eligible patch, press **Enter** after checking its files to request
  a push, or keep pressing **Right** to request the current patch and move to
  the next worktree. **Esc** exits without submitting the remaining patches.
- **F4** also shows checked filenames for previously completed worktrees when
  Git verifies that the review still covers the current changes.
  If consecutive merges from one task edit the same file, **F4** can reuse
  your checks when each merge matches its task snapshot and the combined
  diff still shows every affected path.
  If another task merged in between or a conflict was resolved differently,
  the patch on the default branch can differ from your task diff. For a clean
  checkout, **F4** adds only the differing files to the same checklist.
  The right panel explains why. For example, check `README.md` for the task
  changes and `README.md [push]` for the exact merged patch. The **[push]**
  entry is read-only and has its own checkmark. Use **Right** for both.
  When the last file is checked, the purple review shows the push destination.
  Press **Enter** once to push or queue and close. Git rechecks the patch
  and destination in the background. A change requires fresh approval.
  When several worktrees have eligible patches, one prompt covers all of them
  and names each destination. If any patch changed, nothing is submitted.

Switching worktrees or sessions, opening the editor, and closing with **Esc**
save the selected file, line, visited pages and checked files for each checkout.
Reopen **F3** or **F4** to resume the last checkout still in scope, even after
an app restart. For example, check a file in one checkout, press **Ctrl+↓**
to read another, then press **Esc**. Reopening shows the second checkout with
the first checkout’s checkmarks still visible in **WORKTREES**.

The reviewer keeps committed ranges, task reviews and **§+Right** working
changes separate in `${XDG_STATE_HOME:-~/.local/state}/phrase-automation/code-review.json`.
A changed branch, revision or diff base starts a fresh checklist for that
checkout. If the page height changes, revisit unfinished pages. Restoring
progress never submits a push or closes a task.

For other In Progress tasks, review uses the worktrees linked to the task's
note. The **Review worktrees N/M** header lists those checkouts and marks
the active one with **▶**.

The review shows one changed file at a time with line numbers — old and new for
changed rows, a single number for unchanged context rows — plus green added
lines, red removed lines, dim context, cyan hunk headers, and unchanged lines
around each edit. Staged, unstaged, deleted, renamed, binary, and
untracked-file changes are included.

The editor snapshot skips new files under the checkout’s root `tmp/` directory
so build artifacts do not delay review. Files already in HEAD remain covered.
Keep new source files outside that scratch directory.

Both review modes reserve 2% of the full monitor width on each side and 2%
of its height above and below, rounded to the nearest pixel. The
window stays fixed and the font stays at its default size. Extra diff rows
continue on the next page. Use **PgDn** and **PgUp** to move between pages.
A single line wider than the diff column is not truncated: it wraps onto
continuation rows, each ending with **…** and each continuation starting with a
three-tab indent after the repeated row marker, so long lines keep their
color and all of their content.

In **F3** session review and **right-click** queue review, the header shows
the branch and push destination or **review only**. **Tab** cycles through commit
subjects one line at a time without moving the diff.

The filename and its +/− counts sit immediately above the code. The file,
page and line numbers line up with the top of the right column. In grouped
reviews the **Review map** is part of the **WORKTREES** box. Short diffs
shrink to fit the code and file list. Longer diffs keep the same height as
you page through a file. The highlighted line only follows the code cursor.

Below the diff, **Open repository** and the keyboard hints stay together.
The **Right** hint changes from **next unseen page** to **check file** when
you have seen every page. Pressing **Right** again checks the file.

- **Current patch** shows its commits and full line delta, followed by the
  unchecked file count and the additions and deletions still to review.
- **Total left** on the right includes the current patch and other pending patches in
  this review. Checking a file removes its lines from both remaining counts.
  The patch's commits leave the total together when its last file is checked.
  A patch that only needs push confirmation contributes zero to **Total left**.
  This includes skipped walkthroughs. A file moved between modules can still
  show as both removed and added in a patch that needs review.
  Git counts the merge itself, so a change and its merge can mean two commits
  to review in one patch.
  For example, two patches containing three commits each start at six commits
  left. If Git cannot measure a later patch, the delta reads **Δ unavailable**.
- A local worktree review shows file and line progress without a commit count.
  Binary files count toward file progress and contribute no lines.

To verify the screen data with synthetic Git worktrees, run
`python -m pytest -q tests/test_acc_terminal_review.py`. The optional
`python -m pytest -q -s tests/eval_cli_review.py` uses a signed-in Codex CLI
to send three synthetic screens to GPT-6 Luna at low effort. It compares
the selected worktree, filename and added text with fixed expectations.
Run evidence stays under the ignored `tmp/cli-review-*/` directory.

The right-side **Review map** shows line counts and page coverage for files
in the selected checkout. Pending files stay neutral gray. Files marked reviewed
with **Right** stay lavender with a **✓**. These status colors never inherit
green/red from adjacent added/removed lines when navigating. **● / ○** indicate
seen/unseen pages; viewing every page is required before marking a file reviewed,
but viewing pages or switching files alone does not mark it reviewed.

Deleted files show **DELETED** in the file header and the uppercase notice
**FILE DELETED — THIS FILE DOES NOT EXIST ANYMORE.** in the review area.
Each deleted file occupies one review page, including empty and binary files;
its path and original deletion count remain visible. Files that still exist
with all their contents removed keep the ordinary numbered diff.

When finishing a non-vibe task from the notes list or with **F4**, a successfully
loaded review with no remaining changes offers **Enter** to finish. Git is
checked again before asking whether to move the task to Done; loading errors
never count as an empty review. For worktrees delivered through multiple
merges, completion review follows the task branch history to include its changes
even when merge messages do not name the branch; unrelated main-branch changes
are excluded.

If you press **F4** or choose **Close and mark Done** while the keyboard app
starts, the review waits up to 30 seconds for the first live session list.
**Esc** cancels the request. If the list stays unavailable, close the message
and retry. If the selected terminal has recorded edits but no branch push
target, **F3** can still open the task diff while the outgoing count is loading.
Opening the diff does not approve or push commits. The usual close confirmation
still applies to this fallback.

**F4** also finds directly launched ACC terminals after their agent turn has
finished, as long as the exact registered tmux session remains live. The focused
window selects its own task and its recorded edited worktrees, including those
in a different repository from the launch directory. These sessions need no linked note for
review; idle sessions linked to notes still require that note to be In Progress.
A trailing terminal count such as **·2** does not change the task identity. When
an older launch omitted its note link, the monitor can recover one current note
from the saved task summary, exact launch prompt and project. That live session
remains available after its tracker record expires. The original launch project
still selects vibe mode even when the task worktree belongs to another repository:
**F4** asks to send the recovered task to Done, **Enter** confirms, and **Esc**
cancels. Duplicate or conflicting recovered session owners are not selected.

Confirming Done closes the side menu and queues a **Complete task** job in the
shared taskbar jobs indicator. Notes remain usable while the job backs up the
notes, moves the selected task, and closes its linked session. The indicator
shows the outcome while you continue to use Notes.

Window actions capture the monitor's resolved ACC session id before moving the
note. This also closes recovered sessions whose launch environment has lost the
note link. Cleanup resolves the attached Kitty window before stopping that one
tmux session, then closes only that window. Cancelling the confirmation keeps
the note and session open.

Run the focused completion regressions from the project root with
`uv run --extra test pytest -q tests/test_review_session_cleanup.py tests/test_code_review_state.py tests/test_code_review_controller.py tests/test_project_workspaces.py tests/test_interceptor_builder.py`.
The cases use temporary notes and injected session/window operations.

- **↑ / ↓** — move through diff lines; holding the key repeats safely.
- **Page Up / Page Down** — move between fixed diff pages; **Shift+Page Up /
  Shift+Page Down** jumps to the previous/next diff hunk.
- **Left** — return to the previous file, including in push review. At the first
  file, the review stays open. At final confirmation, Left returns to the diff.
  Use **Esc** or **Backspace** to exit push review.
- **Right** — visit unseen pages, then check the current file and advance.
  On the last file, another **Right** advances to the next worktree; on the
  final worktree, **Enter** accepts when confirmation is available.
  Right never commits or confirms
  moving a task to Done in the side menu. Right in the In Progress notes list
  keeps its existing behavior.
- **Ctrl+Enter (focused F4 task review)** — skip the review and immediately
  ask whether to move the linked task to Done. It does not generate a commit
  message, stage files, commit, or push; existing checkout changes stay in place.
  **Enter** confirms Done and closes that task's session; **Esc**, **Left**, or
  **Backspace** keeps it in progress. Confirming the skip saves the session’s
  identifiable local deliveries for the taskbar queue. This grants no Git
  approval. Normal reviewed acceptance still verifies the diff and commits
  pending changes.
- **Alt+↑ / Alt+↓** — switch between live in-progress agent sessions, including
  sessions from different projects.
- **P (review/completion side menu)** — push this session checkout's committed
  changes, independently of **Enter → Move to Done**. Vibe projects skip the
  diff walk; other projects open the shared upstream-to-HEAD push review first.
  The push appears in the taskbar jobs indicator and leaves the task's agent
  session open. It uses that checkout's configured upstream; no upstream means an
  explanation instead of creating a remote branch. Dirty changes are not pushed.

When a linked task has no Git repository or no commit history, the completion
review menu says **No Git review performed** and offers **Enter = move to Done**
(including closing its linked agent session). **Esc** cancels. This explicit
completion-only path does not commit, push, or mark code as reviewed; other Git
errors still block completion. The move appears in the taskbar jobs indicator.

Focused **F4** matches the task's note identity or exact AI title before project
name hints. To finish a task from the taskbar, hold **Left Alt**, left-click
its tile, then choose **Close and mark Done**. This opens review for that
registered tmux session. **Esc** cancels without closing the CLI or moving
the task to Done. If the launcher and the background process scan both
report the same live launch, they appear as one review target. Conflicting
matches stay unselected so completion cannot affect another task.

#### Mt_stack session review and ordered pushes

Linux Keyboard Workflows reads `repositories.json` and `workstation.json`
from local `mt_stack` and `mt_stack_public` checkouts. It looks under
`~/projects` by default and honors `MT_STACK_PROJECTS_DIR` when the projects
live elsewhere. The review rule applies to the hub and its listed checkouts,
including linked worktrees and projects with vibe mode enabled. When a checkout
still uses an older directory name, its GitHub origin can identify the listed
repository.

- **F4** and the taskbar’s **Close and mark Done** check the selected ACC
  session for changes that still need review. The Notes **Right**
  action and focused **F11**, **F12**, and **§ then Home** actions also require
  review before they close a stack session. Use **Right** after inspecting all
  pages of each file, then choose an action in the purple review.
- **Ctrl+Enter** skips the close review without requesting a push.
  **Enter** confirms the original close action and **Esc** cancels.
  This also works when the stack diff is unavailable. Use **Left Alt+Enter**
  during F4 review to confirm push requests and finish the task together.
- **F3** or a click on the terminal’s outgoing commit count opens the selected
  session’s committed diff.
- When **F4** or the taskbar offers a push on the final purple review screen,
  **Enter** requests the push and closes the initiating session. **P** requests
  the push and dismisses the reviewer while leaving the session open.
  **C** closes without pushing. **Esc** cancels. A confirmed push releases
  the keyboard without a second prompt. The green push confirmation appears
  only when there is nothing left to review.
- **P** or **Enter** in the committed review requests a push to the repository's
  default branch, typically `master` or `main`. If an earlier integration
  still needs review, or if the reviewed worktree has yet to merge, the request
  waits in Git state and is retried in the background. Only a fully reviewed
  prefix can advance the remote. The request keeps the approved commit and
  destination across app restarts.

Completion review checks every worktree from the latest editing turn. **F4**
and **Alt+click** on the taskbar tile go straight to the close confirmation
when all linked worktrees are unchanged and their patches are already approved
or published. Saved approvals count while a push is queued, even after an app
restart. Git must match the approved revisions, patch and destination.

If you cleared a failed push because the branches diverged, **F4** and the
taskbar’s **Close and mark Done** also skip a clean linked checkout whose
commit is already in the local default branch. The saved dismissal must match
the destination and both branch tips, with no pending push request. Clearing
a failure grants no approval and leaves the remote unchanged.

When nothing remains to review, a small confirmation replaces the file list.
Press **Esc** to keep the session open. If **H** is offered, it opens published
history and **Esc** returns to the confirmation.

For example, after approving a feature and its documentation in the queue,
a later executable-bit change brings up just the affected file. New commits,
staged and unstaged edits, and untracked files still count. Untracked files
under a linked checkout’s top-level `tmp/` are excluded.

If you reviewed one repository from the taskbar and another still needs
review, **F4** and **Close and mark Done** open the pending changes directly.
The reviewer skips clean checkouts already published on the remote default
branch as you advance. They remain labeled **Published** in the worktree
list. Select one with **Ctrl+↑ / Ctrl+↓** to see its remote branch.

Press **H** to read the published diff when Git can identify the merge or
exact fast-forward range. Use **Alt+Left / Alt+Right** to switch files and
**H** or **Esc** to return. Reading history adds no checkmarks or push approval.
When another checkout remains, press **Right** or **Enter** to continue.
The reviewer checks Git again and shows any new local edits before advancing.

Creating a worktree from a pending delivery does not assign that delivery to
the new task.

The **Background jobs** indicator restores explicit push requests from Git
refs and also checks unpublished default-branch history at startup and roughly
once a minute. It scans primary checkouts in the MT stack, Notes projects and
ACC activity roots directly under the projects directory. Outside the stack,
hidden and Vibe projects are excluded. Discovery needs a known default branch
and a configured destination with a local tracking ref. Saved side branches
appear only through explicit worktree requests. Closing a terminal leaves
unpublished work in the queue. During a runner reload the indicator shows
**Refreshing…** without stale actions until the new app reports its jobs.
It expires after 90 seconds if the replacement never reports.

Tests set `KBW_DISABLE_OVERLAY=1`, so a test run does not add a second
**Background jobs** indicator beside the running app's. A test that needs a real
overlay process must remove the variable for itself. Worktrees created before
this isolation need `master` merged in before their test runs stay off the taskbar.

Older worktrees can lack that setting. The running app's indicator therefore stops
any jobs indicator started by pytest as soon as it joins the session bus.

To keep an archive out of automatic discovery, run the following in its primary
checkout. This local setting leaves explicit push requests and approvals intact.
It does not block manual pushes or configure Vibe auto-push.

```bash
git config --local phraseautomation.reviewDiscovery false
git config --local --bool --get phraseautomation.reviewDiscovery
```

To restore discovery later, run
`git config --local --unset phraseautomation.reviewDiscovery`.

**Review unpublished changes** includes deliveries without a saved push
request. The queue and **F3** reuse saved approvals for the same default-branch
deliveries and push destination. For consecutive merges from one task, **F3**
skips the approved prefix and shows the remaining changes. A new editor commit
requires review again. Changing the push destination invalidates prior Git
approvals for that target.
If only the push request is missing, **Reviewed · confirm push** opens the
last approved delivery ready for **P** or **Enter**. Submitting publishes
the approved history through that point. **Esc** leaves it local. Discovery
alone never grants permission to push.

With the ACC model status extension active, **right-click the queued count**
to review pending work by completed CLI session. Left-click opens job details.
The review window appears at once and shows **Checking queued reviews…** while
Git is read; reviewing one terminal shows **Checking this terminal's commits…**.
Press **Esc** to cancel either check.

Reviews are prepared in the background, starting 10 seconds after the app does.
Every 15 seconds the app checks each queued project and live ACC session, and
reads Git again only where a commit, branch, checkout or setting changed. Queued
projects are also fetched about every 3 minutes, so a click reuses a remote check
up to 5 minutes old instead of waiting for the network. Prepared answers stay in
memory until the app restarts. A click still checks for changes first, so new
commits always appear, and a push is refused if the remote branch has moved.
Moving to the next worktree with **Enter** reuses the same prepared answers, and
background preparation pauses while the review window is loading.
The taskbar counts repositories, so **4 queued** can open as **Queued review 1/1**
when all four belong to one session. To review a specific CLI, use **F4** in
that terminal. Both views list the session’s worktrees and files in the
**WORKTREES** box on the right when there are multiple checkouts.

**Ctrl+Left Alt+Enter** skips every review still queued in this batch. Press
**Enter** twice to confirm: the first screen lists the reviews, and the second
approves them unread and requests their pushes. **Esc** at either screen returns
to the open review. Reviews that could not be saved are listed and stay queued.
The shortcut works only in the review opened by right-clicking the taskbar count.

In the queue, use **Ctrl+↑** and **Ctrl+↓** to switch worktrees. **Right**
visits pages and checks files. **P** or **Enter** submits the selected patch
for push and leaves the CLI open. The queue stays on that session until its
patches are submitted, then opens the next session. **Esc** exits without
submitting the current patch.

The queue scans from the bottom up and opens sessions in the order it finds
them. Consecutive merges from one worktree can share a diff. If another
session merged in between, the sidebar shows separate entries with short
commit IDs. Patches without a unique session owner open individually.
Work owned by running agents waits, including child worktrees and commits
or worktrees recorded in the active workflow plan. Archived plans
(`.previous.md`) do not mark work as running.

Skipped patches that only need push confirmation come last in their session.
Sessions with only skipped patches come last in the batch. **Total left**
counts work still to review. For example, a skipped refactor contributes zero
lines and commits, but a newer patch may still wait for you to confirm the
refactor because Git publishes in ancestry order. Requests waiting for a
merge stay queued.

Confirmed skips are stored under
`$XDG_STATE_HOME/phrase-automation/skipped-reviews` (by default
`~/.local/state/phrase-automation/skipped-reviews`). Each marker identifies a
delivery in one checkout for one destination. A cancelled skip creates no
marker. If Git cannot verify a worktree’s history, the queue keeps the diff
visible. Changing the destination or adding commits requires a fresh check.

The worker fetches the default tracking ref for outstanding work on the first
scan, about every five minutes and before opening a batch. If a fetch fails,
the panel warns that the remote could not be refreshed and uses local refs.
Diverged repositories are skipped and listed as failed. Check the jobs menu
for the full list. Changes arriving during a batch wait for the next review.

The queue skips upstream release imports before loading diffs or counting
commits. Git must have the exact release commit under
`refs/remotes/upstream/releases/` (including annotated tags). This covers
a direct release merge and a task that delivers that merge unchanged from
the same base. Edits made inside the release merge, including conflict
resolutions, are part of the import. Commit custom work separately after
the merge so it appears in review. Changes added by the enclosing merge
also appear. Without a matching ref or recognized history, review keeps
the full patch. Publishing a later approved change still includes the
release in Git history.

Inspect each page, press **Right** to mark each file reviewed, then **P** or
**Enter** to submit the push. The reviewer saves the approval and push request
in local Git refs before opening the next patch. If the save fails, the current
patch stays open for retry. Network pushes run in the background. After a
restart, the worker resumes saved requests and skips already approved patches. Each patch needs its own
approval. **Esc**, **Backspace**, or **Left** ends the batch and leaves
submitted pushes running. Agent windows stay open and tasks keep their status.
Once those pushes finish, right-click again for new or remaining patches.

When a push queues behind an unreviewed delivery, a corner hint offers **F5**
for ten seconds. After confirming a close with Enter, the hint appears after
the initiating session closes. F5 focuses the uniquely matched ACC terminal
and opens only the blocking delivery’s committed patch. If the terminal is
unavailable, the patch can still be reviewed. **Esc** dismisses the hint.
The blocker’s session stays open. If you pressed **P** in the purple review,
leaving the blocker review returns you to normal input. Open **F4** again
to close the original session. F5 keeps its usual behavior outside an actionable hint.

For example, review and queue a newer worktree with **F3**, **Right** through
each file, then **P**. Use **F5** on the hint to review the next blocker. A new
hint appears after each completed review while more blockers remain. Once the
ordered reviews are complete, the queue pushes the approved delivery automatically.

Use **F5**, then **Enter**, to copy the focused ACC terminal's **F6 handoff
prompt** for pasting into Cursor. The shared ACC transfer builder captures the
current transcript and includes its local file path and worktree instructions.
It does not copy a launch command, open a receiver, or close the source session;
the receiver-only source-closing instruction is omitted. A notification confirms
the clipboard write; **Esc** cancels before copying.

Inside Notes, **Shift+C**, then **Enter**, exports the selected note's linked
session through the same builder and leaves Notes open. Unstarted notes without
a session still copy as a `/goal` prompt. An in-progress note with no available
session fails instead of silently copying incomplete context. Neither export
marks the note transferred or changes its contents.

Use **F6** while an ACC-managed agent terminal is focused to open the same
receiving-agent transfer picker as ACC's session browser. Focus detection and
the launcher run on a background worker, so the grabbed keyboard and pointer
loop stays responsive; unrelated Kitty titles are rejected by ACC. A successful
transfer atomically retargets the linked in-progress note's harness, model,
reasoning effort, Codex account, and worktree to the receiver while retaining
the reserved transfer provenance.

Use **F7** to open a destination CX account picker for all live `STOPPED`
Codex windows on secondary accounts. ACC rechecks each window's published status before transferring it
through the same individual handoff flow. The shortcut works regardless of
which window is focused and runs off the keyboard interception thread.

Use **F8** with an ACC-managed agent console focused to open a centered,
buttonless popup of that session's conversation. It uses 90% of the focused
console’s width and height, centered over that console with about 5% space
on each edge. The viewport keeps its size while scrolling, and the page
length and text wrapping adapt to the console’s dimensions. If window
geometry is unavailable, the popup uses its usual content sizing.
Each Codex-family finish row
appends its recorded model and reasoning effort once per turn. The format is
`description | model effort`, for example:
`Agent finished after 2 messages | GPT-6.1 Sol xhigh`. This keeps settings
changes during a session visible. User prompts are purple,
agent finish summaries are gold, and recorded event times appear in grey just
after their text. Today's entries show local clock time and minutes or hours
ago, except the final agent reply shows only the clock because its finish row
already shows the age. Older entries show day, month, and clock time, adding
the year when it differs from the current year. Scroll with the wheel, arrow
keys, or Page Up/Down. **Ctrl+↑/↓** jumps to the previous or next message,
including wrapped and multiline messages; holding the arrows repeats the jumps.
Each “Agent finished…” header and its following reply summary form one block,
with no blank separator between them. Ctrl+↑/↓ treats that completion block as
one stop, preserving the finish row's model, effort, and timestamp.
These shortcuts also appear in the **F1** help catalog. Press **Esc** to close
it. Complete triple-backtick code blocks appear inside a light blue outline
with a **click to copy** heading. Adjacent code blocks within one message merge
into one by default when only whitespace separates them, even if their language
labels differ. Their contents join with a newline. Press **F3** while history is
open to switch between merged and separate code blocks; the footer shows the
available action. Reopening history restores the merged default.
Left-click anywhere inside a block to copy its contents without the fences or
language label. A brief **Copied** confirmation appears in the corner.
Copying preserves the original indentation, blank lines, and Unicode even when
the display wraps the code or only part of the block is visible on the current
page. Inline backticks and unfinished fences remain ordinary text.
Mouse-wheel input scrolls the history while it is open; pointer movement and
clicks outside code blocks pass through, and closing the popup restores
ordinary mouse scrolling.
Muted grey ellipsis counters, at about two-thirds of the conversation text
size, show how many wrapped history lines remain above and below the page.
The above counter disappears at the top and the below counter at the bottom; both share the
existing popup height with the conversation. The shortcut asks ACC for the
exact focused Kitty title on a background worker, so other agent sessions are
not mixed into the history and the keyboard stays responsive. The title may
include ACC's changing `·N` linked-worktree count; Unicode punctuation in that
title is preserved so the focused session still resolves after its worktree set
changes. ACC filters by the displayed task description before checking a
session's worktree title, keeping the lookup quick with a large session registry.
The popup and its text wrapping stay inside the usable bounds of the monitor
containing the focused console, so a console near a screen edge does not push
the history off-screen.

### Find a line of code with F1

Press **F1** in a focused Kitty terminal or an open code review. You can
also hover an ACC taskbar tile and press **F1**, with or without Super.
The hovered session takes priority. A review otherwise uses its selected
checkout and file. For an ACC terminal the search follows the session's
edited worktree. An ordinary Kitty terminal needs a Git working directory.

Type a question such as *Where do we center the contents of the login card?*
**Backspace** erases a character, **Esc** cancels, and **Enter** sends the
question and source context to OpenRouter. You can keep typing in other
windows while the bottom-right card tracks the search.

1. **Changed code** sends the Git delta, numbered current lines and nearby
   files. This includes staged, unstaged and new files, plus the active
   review range or identifiable linked task commits.
2. **Agent search** lets the model request up to three distinct file reads
   or literal searches. It cannot run commands.
3. **Full repository** sends eligible text in batches until a match is
   found or one pass finishes. A miss produces one notice and stops.

**Right Alt+Enter** opens the proposed line in Grok Build, falling back to
Cursor. Both the line number and the quoted text must still match. In an
editable review, **Ctrl+Super+J** takes you back to your saved position.
Read-only reviews and pending decisions retain their editor restrictions.
**Right Alt+Esc** dismisses the card or cancels further requests from
anywhere. An already submitted request can still finish. Starting another
search replaces the previous one. Notes **F1** and **§ then F1** still open
their help screens.

Use this only for projects you can share with OpenRouter. A search can
send the entire Git-visible text of the checkout, including untracked,
non-ignored files. The reader skips binary files, symlinks and common
private files such as `.env`, and masks likely credentials. These filters
cannot detect every secret. API usage can incur charges.

The default Notes overlay installation supplies GTK and Git. Set
`OPENROUTER_API_KEY` through the existing OpenRouter environment or key
file. Search uses `OPENROUTER_CODEX_MODEL`, then the installed
`~/.codex-openrouter/config.toml` model, then the built-in ACC OpenRouter
choice. For this search only, the retired
[Ox Alpha](https://openrouter.ai/stealth/ox-alpha) slug resolves to
[GLM-5.3-Flash](https://openrouter.ai/z-ai/glm-5.3-flash).
Run `pa env OPENROUTER_CODEX_MODEL` for help with the override. Install
`grok-build` or `cursor` on PATH for the editor jump.

### Console keys from the ACC taskbar

Hover a registered agent in the GNOME ACC taskbar to use its console actions
from the keyboard. The hovered session supplies the target for code search, review, copy,
transfer, history, account selection, directory binding, and the linked note
actions. You can press those keys while holding **Super** to read the first
and latest prompts in the taskbar preview. **F7** still opens the desktop-wide
STOPPED Codex batch picker. Copy, archive, and delete keep their confirmation
steps.

### Window-scoped task actions

Beside **F4**, the focused agent console owns more bare function keys that act
on the same single in-progress note, resolved by the same window title match:

- **F11 — archive this task.** An amber card on the window asks
  **Move “…” to the archive?** first; **Enter** confirms and **Esc**/**Backspace**
  cancels. Confirming makes the usual timestamped notes backup, moves the note
  (with its deadline, priority, project, and timestamps) into the `used_notes`
  archive shown on the **§+Home** list, and then kills the task's tmux session
  and closes its Kitty window — the same teardown completion performs. The task
  is taken out of play rather than finished, so no *Done* toast is shown and no
  commit, push, or diff review happens.

- **F12 — delete this task for good.** A red card warns
  **⚠ Delete “…” permanently?** and states that the task is *not* archived, so
  only the notes backup written just before the removal can bring it back.
  **Enter** deletes; **Esc**/**Backspace** cancels. Blocked notes chained onto
  the deleted task are freed into the todo list, and its tmux session and Kitty
  window are closed as with archiving.

- **§ + Home — send this task back to the todo list.** A blue card asks
  **Move “…” back to the todo list?**; **Enter** confirms. The task stays fully
  in play — deadline, priority, project, tags and notification bell are kept —
  it just stops being *in progress*, and its agent session and Kitty window are
  closed like the other actions.

Nothing moves before the confirmation. When the focused window resolves to no
in-progress note the function key is forwarded to the app instead, so the keys
are inert outside an agent console. (**§+Home** still opens the paginated notes
list and keeps its focused-task todo action.)

> **Vibe mode (skip review):** A project tagged with *vibe mode* in the
> notes **projects submenu** (press `V` on the selected project row — its name is
> then prefixed with `VIBE MODE` so the state is unmistakable) is excluded from
> the `§` + Right review. Its live agent sessions never appear in the reviewer,
> so vibe-coded work is not reviewed on a plain right-arrow press. To review a
> vibe-mode project anyway, **hold Ctrl while pressing Right** (`Ctrl` + `Right`):
> the override forces that session into the review for one pass. The vibe flag is
> stored per project in the shared notes document and is additive, so older
> checkouts that do not know the flag still load it cleanly as disabled.

A focused task review follows the worktree named in that terminal's ACC title.
The appended `·2` (or another worktree count) is display metadata, not part of
the checkout name. If the agent launched in one repository and worked in
another, the reviewer uses the exact launch's native session ID and account
home to find that named worktree. Later diagnostic commands in other checkouts
do not change the selected review target. Review target discovery only reads
cached launch metadata and structured tool calls; it never edits notes.

- **Ctrl+Alt+↑ / Ctrl+Alt+↓** — switch between worktrees in the review scope.
  For a task-scoped review, this cycles only through worktrees linked to the
  selected task.
- **Enter** — in task review, keeps the review open and never opens Cursor. Once
  every file and page has been reviewed, it performs the finish/accept action.
- **A** — suspend the file review and focus the agent’s Kitty window so you
  can type a follow-up. **F3** keeps the originating ACC terminal across
  worktrees. Other reviews use the selected session or a unique live match
  for the checkout. If the window is unavailable, the review stays open.
  Press **Ctrl+Super+J** to return.
- **Decline file** or **D** — check the filename, branch and checkout, then
  press **Enter** to create a local commit restoring just that file to the
  start of the reviewed range. **Esc**, **Backspace** or **←** cancels.
  This removes an added file, restores a deleted file or undoes a rename.
  Other staged changes stay staged. Review refreshes without pushing.
  Decline applies to committed changes on the checked-out branch. A changed
  revision or local edits to the selected file block the revert. Working-tree
  only reviews, published history and review-only ranges have no decline button.
- **F1** — [ask where code lives](#find-a-line-of-code-with-f1) in this review.
- **Open repository** or **Ctrl+Shift+E** — hide the review and open the
  selected Git checkout and file at the highlighted line. Grok Build
  (`grok-build`) takes precedence over `cursor`. The editor uses the full
  folder path to focus an existing classic window for that checkout. A deleted
  file opens its repository only. Published history stays read-only.
- **Ctrl+Super+J** — return from anywhere while a review is suspended. With no
  saved changes, the same session, file, line and review progress reappear.
  Opening a different review replaces the suspended one.
- **Esc / Backspace** — save and close ordinary review.

#### Review edits before the full diff

For example, open an ACC session review with **F3**, click **Open repository**,
save a correction and press **Ctrl+Super+J**. The reviewer compares the checkout
with its contents when review loaded. This includes nonignored new files,
deletions and saves by other processes. Unsaved editor buffers are invisible.

1. Enter a commit message in the Zenity dialog and choose **Review edits**.
   **Keep editing** or a blank message leaves review suspended. Press
   **Ctrl+Super+J** again when ready.
2. Walk the changed files with **→** and visit each page. Press **Enter** to
   approve the local commit. **Esc** cancels the edit review. If older changes
   overlap and cannot be separated, inspect the combined patch and confirm
   again. Unrelated staged files stay staged. If an edited path has a different
   staged version, resolve that staging before retrying.
3. Review the refreshed full diff from the first file. Commit approval alone
   cannot finish a task or push a branch. Previously merged worktrees with new
   local edits still need those commits delivered before publication.

A further save before approval triggers another check. Changes already committed
in the editor can be reviewed without creating a duplicate commit. The same
check runs before ordinary acceptance and push approval.

When uncommitted changes remain, normal task acceptance refreshes the
selected-worktree diff, sends up to 120,000
characters of that diff to the existing OpenRouter configuration, and asks the
same default Qwen model used for Kitty summaries
(`qwen/qwen3.7-flash`) for one validated Conventional Commits subject.
It then stages and commits every tracked/untracked change in that worktree.
Content snapshots before Qwen and after staging prevent an active agent from
slipping unseen edits into the commit; drift refreshes the diff and requires a
new review pass. Untracked symlinks expose only their link target, never the
contents of an external target file. If the session is linked to a Phrase
Automation In Progress note, the note is moved to Done only after the commit
succeeds and after a timestamped, mode-0600 backup is written under
`${XDG_STATE_HOME:-~/.local/state}/Linux Keyboard Workflows/note-backups/`. Missing
credentials, network/model errors, invalid subjects, hooks, or Git errors fail
closed and leave the worktree available for retry.

> [!WARNING]
> Generating the automatic commit message sends the remaining diff to OpenRouter. Review
> generated files and secrets before confirming. The API key itself is loaded
> by `kitty-terminal-description` and is never placed in Linux Keyboard Workflows's
> state or logs.

### Notes Overlay (`§` + arrow keys)

Opening the main notes list starts the recap scan in the background after the
first browse frame is visible. Press **Ctrl+Shift+U** to open the read-only
local-only repository overview; it reuses the in-flight scan or its completed
snapshot without scheduling duplicate repository work. The overview lists
configured checkouts whose local branches contain commits absent from local
remote-tracking refs. It shows project and remote identity, GitHub privacy
(private/public/unknown), the local-only commit count, active branch and
upstream context, working-tree state, local path, and the newest local-only
commit's hash, date, and subject. A checkout without an upstream is still
included and shows **(none)** for its upstream; its behind count is zero. Use
**←/→** for pages and **Esc** to return. The footer's project count uses the same
local-branch comparison. This view does not fetch or push, so remote changes
not yet fetched are not reflected. Non-repositories are omitted; GitHub
visibility failures show **[unknown]**, never a guessed privacy state.
The **[private]**, **[public]**, and **[unknown]** labels use the same colored
indicators as the projects menu.

Press **Ctrl+Shift+P** to immediately queue pushes for every visible project's
current branch in its primary checkout. The hotkey authorizes the push directly:
there is no project picker, diff-review gate, or Enter confirmation, including
for public and unknown-visibility repositories. **Ctrl+Alt+P** does the same for
verified-private repositories only; public and unknown repositories are skipped.
Each eligible project is pushed once even if multiple project tags or path
aliases point to the same checkout. Hidden projects, linked worktree checkouts,
and inactive branches are excluded. A queued job rechecks that its branch is
still current and reports a failure if the checkout switched branches.

While Linux Keyboard Workflows is running, it checks vibe-mode projects every minute
and automatically queues committed changes on their current primary-checkout
branch when the actual GitHub push destination is verified private, or when a
verified public destination has an explicit repository-local opt-in. The Git
push appears in the taskbar jobs indicator. All project tags sharing a checkout
must have vibe mode enabled. Unknown, multiple, and unverifiable destinations
are skipped. The worker checks the project, destination, and public opt-in
again before pushing. It does not commit uncommitted files or fetch remote
changes, and the existing branch and non-forced push safeguards still apply.

To authorize automatic publication for a public repository, save its exact
GitHub `owner/repo` destination in that checkout's local Git configuration:

```bash
git -C /path/to/repo config --local phraseautomation.autoPushPublic owner/repo
git -C /path/to/repo config --local --get phraseautomation.autoPushPublic
```

The setting applies only to that repository and must match its actual push
destination; a global setting does not opt projects in. To revoke it:

```bash
git -C /path/to/repo config --local --unset phraseautomation.autoPushPublic
```

Keep the shared ACC/Linux Keyboard Workflows project in vibe mode for the automatic
scan to include it. These local settings are read every scan and immediately
before queued work runs, so changing them needs no app restart. A fresh clone
requires its own explicit opt-in. Shared project labels and directory shortcuts
identify the project independently of this push authorization.

Scanning and pushing run on background workers; the keyboard stays responsive.
Each push appears in the jobs panel, with results reported after it completes.
Pushes use an explicit branch ref and never force. Git must resolve a target
from the configured push remote, push default, upstream remote, or repository's
only remote; missing or ambiguous remotes are skipped. Branches without an
upstream start tracking the target after the first successful push. No fetch
runs, so local remote-tracking data may be stale; a branch known to be behind
is blocked. **Ctrl+Shift+U** remains the read-only overview.

The completion footer shows **unpushed 31 | 92**, with the nonpublic commit
count first and the known public commit count second. These count unique commits
on existing local `main`/`master` branches that are absent from local
remote-tracking refs. Saved side branches do not contribute to these footer
totals or per-project footer commit badges. The read-only Git overview retains
its all-local-branches counts. Upstream release history merged into `main`/`master`
is excluded when its official release is retained as a local remote-tracking ref,
such as `refs/remotes/upstream/releases/rust-v0.166.0` for the Codex fork. Repositories
whose visibility is not yet known are included in the first count until
classified. The main Notes footer does not show a separate off-main total;
saved branches remain available in the Git overview. These counts use local refs only, deduplicate project tags
for the same checkout, and do not fetch, so newly arrived remote commits are
not included until fetched.

The Notes project registry supports up to 50 entries, and the project menu
lists the full catalog. **P** from the notes list paints every project on
the key handler: gauges, workspace placement, and any commit age, diff,
visibility, or star/fork values already in memory. Cold Git lookups are
scheduled on workers and the open menu repaints once when they land. The
opener does not run Git once per project.

> **Privacy warning:** The optional Git-backed notes component sends the text of
> your notes to GitHub. It is designed to create and use a **private** repository
> and refuses to push unless GitHub reports that repository as private. Review
> this section and your GitHub repository visibility before enabling sync; no
> software safeguard replaces checking where personal notes are stored.
>
> Pressing **M** in the project submenu sends that selected project's tagged
> notes to OpenRouter for initial generation. Later runs send the existing
> prompt plus the complete Git log and diff from its recorded local `master` to
> current local `master`. The API key is never included in the request or logs.

Press the section key and then an **arrow key** (instead of a sequence) to open a
personal notes/prompt stash that reuses the same on-screen overlay. Notes are
stored in a gitignored `notes.json` at the repository root, with separate
`current_notes` and `used_notes` arrays of structured note objects. Each active
note records its text, creation time, optional deadline, bell state, last
notification time, and optional high/medium/low priority. Version-1 string
arrays and version-2 objects without a priority migrate automatically. The stash
survives service restarts but is never committed. Active notes (todo,
in-progress, blocked, scheduled) can be **pinned** with **J**: every pinned note
sorts above every unpinned note in the same category, overriding priority,
deadline, project, and recency for that pin-vs-unpin split. Within each pin band
notes are still grouped by priority (high → medium → low → unprioritized), so a
low-priority note never sits above a higher-priority one in the same band.
Within each priority band a note with a deadline leads the undated ones and the
band is ordered from the closest deadline to the latest (undated notes
newest-first within the band). Done and used/deleted lists ignore pin. Notes
that leave the active list — pasted with **→** or removed with **Delete** — are
kept in the capped `used_notes` array so they are never lost and can be
re-pasted from the **Home** used-notes view. On first use, existing `notes.txt`
and `used_notes.txt` files are imported together without deleting or modifying
the original files, which remain rollback copies.

An In Progress note linked to the currently focused Kitty window gets a teal
line beside it in the notes list. It uses the same teal as the installed Linux
Window Selection Indicator, so the focused console and its note are easy to
match. The notes caret selects that note when the list opens and follows later
focus changes while the active list is open. If the focused window has no
matching active note, the caret starts at the top of the list.

While a scheduled countdown (`Sch:`) or linked run clock is ticking, the row
omits the separate last-edit/last-activity age label. Rows without an active
task timer keep their age label.

The installer also exposes an optional **Git-backed notes storage** component.
Its required configuration submenu lets you choose `local` (the default
fallback above) or `git` and enter a GitHub repository name. Git mode creates
the repository with `gh repo create --private`, stores active notes in
`../phrase_automation_notes/notes.json` (a checkout placed next to this repository), and verifies visibility
again immediately before the first and every later push. If configuration or
the local clone is absent, Linux Keyboard Workflows automatically uses the repository-
root `notes.json` fallback instead. In Git mode both current and used notes are
contained in that private JSON document and are synchronized together.

**Saving and recovering Notes.** Open the menu with **§ + ↓** or **§ + ↑**.
Each applied change, including edits to tags and projects, is saved locally
in `.notes-session/notes.json`. Closing the menu batches those changes into
one background commit when auto-commit is enabled. If the app restarts first,
it recovers the local changes after the startup pull. The next menu open
syncs pending edits from the previous session. Changes made during the new
session wait until you close it. Pushes follow the private-repository and
auto-push settings below.

While you type, Notes records the active draft locally in `.notes-session/`
without rewriting the notes list or committing to Git on each keystroke.
If the app restarts during an **F2** edit, it applies the nonblank draft to
the same note before showing the list. If the saved text changed elsewhere,
Notes keeps that version and offers your draft when you press **F2**.

Resume an unfinished new note with **§ + ←** and save with **Enter** or **Esc**.
For a linked In Progress summary, press **F2** to resume, **Enter** to save
or **Esc** to discard. These drafts stay private until you save them.
Recovery covers app restarts. A sudden power loss can still lose recent typing.

**Automatically commit notes changes**, **Automatically pull notes updates**,
and **Automatically push notes commits** are separate installer components.
Auto-pull runs before the notes session is seeded from the assigned checkout. If
the local and remote notes commits conflict, Linux Keyboard Workflows additively merges
remote-only notes and metadata while preserving local note placement and unknown
document fields; other conflicted files keep the local checkout. Auto-push
requires auto-commit. Because both arrays share one document, Git mode
synchronizes used/deleted history as well as current notes. Authentication is
handled by the GitHub CLI (`gh`); the installer never reads or stores a GitHub
token.

#### Project system prompts

In the **project submenu** (`P` from the browse list or `Ctrl+P` while
composing), highlight a project and press **P** to create or update a high-level
Markdown system prompt for that project and copy the saved, marker-free body to
the system clipboard. Press **Ctrl+P** inside the same submenu for the same
generate/update path without writing the clipboard. A dark-teal progress screen
reports the current stage: collecting tagged notes, reading the existing prompt,
analyzing changes with Qwen Flash, writing Markdown, and committing the NOTES
repository. All model, filesystem, Git, and clipboard work runs on a background
worker, so the grabbed keyboard/pointer event loop remains responsive.

The generator:

- reads only notes tagged with the highlighted project, grouped as Todo, In
  Progress, Scheduled, Blocked, Done, and History;
- resolves the tagged repository's local `refs/heads/master` (never its
  checked-out feature branch), embeds that exact commit in a private Markdown
  marker, and skips note scanning, Git diffing, and the model when it is already
  current;
- uses the shared `kitty-terminal-description` OpenRouter CLI and its existing
  `qwen/qwen3.7-flash` credential path with temperature `0`, a 65,536-token
  output ceiling, and no input clipping (`OPENROUTER_PROJECT_PROMPT_MODEL` may
  override the model);
- creates `project-prompts/<project-name>--<project-id>.md` inside the configured
  private NOTES checkout, reusing the same stable-id file after a project rename;
- uses separate initial-generation and update instructions. Updates include the
  complete commit log and unified diff between the recorded and current local
  master commits, and tell the model to preserve stable wording/structure and
  make only materially necessary edits;
- baseline-stamps a legacy generated prompt without rewriting it or calling the
  model, then uses commit-aware updates on later master changes;
- on plain **P**, after a successful status (`created` / `updated` / `tracked` /
  `unchanged`), copies the marker-free Markdown body to the system clipboard so
  it can be pasted into ChatGPT Project instructions; **Ctrl+P** skips the
  clipboard write. Failures never invent clipboard content;
- never modifies `notes.json`;
- explicitly commits only the generated Markdown path, even when automatic note
  commits are disabled. Automatic push still follows the configured notes
  auto-push setting and re-verifies that the GitHub repository is private.

The output is hard-capped at **8,000 characters**, matching the current ChatGPT
Projects instruction-field limit, with a 7,800-character model target for
headroom. OpenAI's public
[Projects documentation](https://help.openai.com/en/articles/10169521)
describes project instructions but does not currently publish that numeric UI
limit, so the boundary is isolated as a tested constant for easy adjustment if
the product changes. Git-backed NOTES storage is required; local notes mode
shows a clear configuration message and does not call the model.
The `kitty-terminal-description` CLI is also required for model calls; the
shared installation-scripts setup installs it, and an absent CLI is reported in
the progress screen without changing the prompt artifact.

#### Project features export (I / Ctrl+I)

On the **main notes list**, select a project-tagged note and press **I** to
compress that project's Todo / In Progress / Scheduled / Blocked / Done notes
into a comprehensive key-features and completed-work Markdown list via the
shared Qwen Flash path (`qwen/qwen3.7-flash`, overridable with
`OPENROUTER_PROJECT_EXPORT_MODEL`). The model is instructed never to invent
features and to ground every bullet in the supplied notes (especially Done
work). Press **Ctrl+I** for the full raw project history **without** LLM
compression — the same status sections plus used/history notes, formatted as
plain Markdown. **Shift+I** opens the card image manager (plain **I** also opens
images when the selected note has no project tag). The same **I** / **Ctrl+I**
chords work in the **project submenu** on the highlighted project.

#### Repository rename (P then N)

In the **P** project submenu, highlight a repository-linked project and press
**N**. Enter the new repository directory name and press **Enter**. Phrase
Automation takes the old name from the linked repository's directory, not the
Notes project label. It asks Git for every tracked and non-ignored untracked
file, replaces exact old-name references without an LLM, and creates one
`refactor:` commit containing all changed files (an empty commit if there are
no exact references). It then moves the repository directory and repairs its
linked Git worktrees. `.git`, ignored files, symlink targets, and submodule
directories are never searched or rewritten. The operation runs only on the
repository's detected `main` or `master` primary branch, refuses existing
tracked changes and an occupied destination, and does not rename a remote
GitHub repository. On success the Notes project keeps its stable id and
display label while its linked path is updated, so tagged notes remain attached.
**Esc** cancels the editor before repository work starts.

The **Background jobs** gear is in the desktop taskbar and appears while work
is queued or running. Click it for the stage and percent of each background job,
including features export, project system prompts, repo pushes and scans, and
brain-dump tagging. Queued review pushes show the permanent CLI window
numbers from the top-left corner of ACC terminals. For example, in
`Git push: project · 1000  #1 in queue — Waiting on 999 (CX3)`, session
`1000` owns the queued work and session `999` owns a blocking review.
Each list shows a session once, even when it owns several commits.
The panel uses live worktree assignments and saved workflow and note
information with ACC’s window ID ledger. If no number can be resolved,
the repository name stays visible and an unidentified blocker appears as
`Waiting for review`. When all deliveries are already reviewed, rows
distinguish `Waiting to publish`, `Waiting for worktree merge`, and
failed diverged branches (`Diverged from <remote>/<branch>`).
`Worktree merge conflict` means Git detected a conflict between the reviewed
commit and the local default branch. The panel can show both blockers at
once. Resolve them separately before publishing. The check leaves staged
and working files untouched. On a rejected push, the queue refreshes only the remote-tracking
ref, prunes already-published or orphaned merged requests, and flags
diverged default branches as failed instead of retrying indefinitely.
After merging the exact tracked remote tip into your local default branch,
the queue compares the combined patch with the original local changes.
If they match, the walkthrough can omit earlier reviewed or skipped changes
at either end. It keeps the full span between outstanding changes. If the
merge introduces new edits or the comparison fails, the full patch appears.
The confirmation covers the complete merge through the displayed commit,
including skipped changes. Earlier local approvals cannot publish it on their
own. Later deliveries remain separate.

Right-clicking the queued indicator groups pending work by completed CLI
session. If a running agent is the only blocker for a saved push request,
the panel shows `Waiting on <owner> (running)` or `Waiting for running agent`.
When no blockers need review, the queue advances ready pushes and reports
diverged or unmerged repositories.

**Alt+Right-click** (or **Right-Alt/AltGr+click**)
on the indicator clears failed jobs — removing failed transient rows from the
job queue and deleting diverged `refs/acc/push/` requests while preserving
`refs/acc/review/` approvals and active queued jobs. A dismissed divergence
stays hidden across refreshes and app restarts. A new request, a different
destination or a change to either branch makes the failure visible again.
The primary checkout stores the dismissed destination and branch tips locally.
To show the failure again on the next scan, run
`git config --local --unset phraseautomation.dismissedDivergence` in that
checkout. Clearing jobs does not merge or publish changes.

The indicator shows
results for five seconds after all jobs
finish. With the taskbar configured at the bottom, job status sits below the
agent terminal. The taskbar needs an AppIndicator host, such as Ubuntu
AppIndicators on GNOME. The Notes component provides the Ubuntu dependencies
(`bash install.sh --select notes_overlay`).

Successful features export separately shows note counts, character count, and
approximate token size in a centered toast.
Compose **Ctrl+I** still opens draft images.

#### Goal-based note refinement

In the notes browse list, mark notes with **Space** or **Shift+↑/↓**, then press
**F8**. Qwen Flash first creates or updates every tagged project's summary
through the same project-prompt service described above. It then either shows
all necessary clarification questions together, with one combined answer field
for answers and further instructions, or proposes one concise plain-text Goal
direction per selected note. The progress bar remains visible while project,
network, and Qwen work runs outside the grabbed input thread.

Qwen Flash is only the Goal-text generator in this screen; it does not select or
change the note's coding-agent harness, model, preset, or reasoning effort.
**Enter** creates a private timestamped backup and applies only the accepted
text, while **Esc** cancels without changing notes. Choose the coding-agent model
later through the existing Enter send flow. `OPENROUTER_GOAL_REFINEMENT_MODEL`
can override the default `qwen/qwen3.7-flash` refinement model.

#### API task splitting

Select one Todo note and press **F12** to ask the configured Qwen API model
for distinct, actionable child tasks. Generation runs outside the hotkey thread;
the review shows the original task and every proposed replacement. Press **R**
there to open a centered free-text popup, request more tasks or added features,
and regenerate while keeping the original task as the source. **Esc** cancels
without changing the original note. **Enter** creates a timestamped backup, adds
the children with the parent's task properties, and removes the parent in one
atomic notes-document write. `OPENROUTER_TASK_SPLIT_MODEL` can override the
default `qwen/qwen3.7-flash` model.

#### Backlog review

From the active notes list, press **Ctrl+F12** to review every Todo task one at
a time, including tasks hidden by the current browse filter. The review shows
the task and its project before any AI request. Press **F8** to improve an
incomplete task description or **F12** to propose smaller tasks. Each request
uses that task's project summary when a project is configured. Review the
proposal and press **Enter** to apply it, or **Esc** to return to the same task
unchanged. After an accepted proposal, review moves to the next original Todo.
Use **→** or **Enter** to skip, **←** to revisit, and **Esc** to close the review.
Generation and note writes run outside the grabbed input thread; no Todo is
changed until its proposal is accepted.

Open it with:

- `§` then **←** — compose a brand-new note. Type it (full readline-style line
  editing, Shift and Caps Lock honoured) and press **Enter** or **Esc** to save
  (an empty buffer just closes the overlay). **Alt+Enter** saves the draft and
  immediately sends it to an agent — a note that already carries a full agent
  configuration (project with a resolvable repo, harness, model) insta-launches,
  anything else opens the agent menu on the freshly saved note, so a new note
  reaches an agent without saving, reopening the list and pressing Alt+Enter
  again. **Shift+Alt+Enter** still inserts a line break. While composing you can press
  **↓** / **↑** to peek at the existing
  notes without losing the draft — **←** (or **Esc**) from that list returns to
  the note you were writing, so browsing never cancels it. The compose overlay
  keeps deadline and notification metadata at the beginning of the visible note
  while the actual note text remains clean:
  - **Ctrl+H / Ctrl+M / Ctrl+L** — set high, medium, or low priority; pressing
    the active priority again clears it. Priority changes the note text color
    using the same green-to-orange gradient as the notes menu; no priority label
    is added to the text.
  - **Ctrl+P** — open the project submenu to tag the note being written.
  - **Ctrl+U** — apply a reusable coding-agent preset (harness, model, and
    reasoning effort) to the note being written. The configuration is saved
    with the note, including when it is added directly to In Progress.
  - **Ctrl+I** — open the draft image manager. Use **A** to choose one or more
    images from the screenshots folder, or **Ctrl+Shift+V** to attach a copied
    image. **Delete** removes an attachment after confirmation.
  - **Ctrl+Y** while composing or editing a note — add/remove a reboot-safe
    relative schedule (`Sch: HH:MM:SS`). Alt+Left/Right selects hours, minutes,
    or seconds and Alt+Up/Down adjusts it. Expiry promotes a fully model-configured
    task to In Progress and launches its configured coding agent; chained tasks
    stay frozen until their parent releases them.
  - **Ctrl+G** — open the **tag submenu** to label the note being written with
    one or more short user-named tags.
  - **Ctrl+Alt+1 … Ctrl+Alt+0** — tag the note being written with the tag in
    slot 1-10 directly (the same list order the tag submenu shows, where **1** =
    first tag and **0** = tenth), without opening the submenu; pressing the
    already-tagged slot again clears the tag. Each tag renders as a short,
    colored, user-named token at the tail of the compose line.
  - **Left Ctrl+1 … Left Ctrl+0** — tag the note being written with the project
    in slot 1-10 directly (the same list order the submenu shows, where **1** =
    first project and **0** = tenth), without opening the submenu; pressing the
    already-tagged slot again clears the tag. The colored project square appears
    at the row's left edge, just like tagged notes in the browse list.
  - **Right Ctrl+1 … Right Ctrl+0** — same quick-assign for projects 11-20
    (**1** = 11th project, …, **0** = 20th). Out-of-range slots are a silent
    no-op; the digit is never typed into the note text.
  - **Ctrl+K** — flag the note being written for **night mode**. A 🌙 moon badge appears in the compose line, and the launched agent is told to finish the work on its own without asking the user any architecture or approach questions.
  - **Ctrl+Shift+D** — flag the note being written as a recurring **daily task**. A
    `[DAILY]` badge appears at the start of the compose line (after the project
    square); pressing it again clears the flag. Daily tasks show in the
    right-side daily box (see below); the `[DAILY]` badge itself is never shown
    there. (Bare **Ctrl+D** is reserved for duplicating a selected note in the
    browse list, so the daily flag moved to Ctrl+Shift+D.)
  - **Ctrl+T** — add a deadline (one hour from now by default) inline without
    leaving the text editor or opening a submenu. Press it again to remove the
    deadline.
  - **Alt+← / Alt+→** — select the hour, minute, day, month, or year field;
    **Alt+↑ / Alt+↓** adjusts that field. Hold an Alt+arrow to keep cycling or
    adjusting repeatedly without tapping the key once per step. Normal arrows
    and Ctrl+arrows remain available for character-wise and word-wise caret
    movement.
  - **Ctrl+N** — toggle 🔔/🔕 once a deadline exists. **Ctrl+B** keeps its
    existing readline behavior and moves the text caret back one character.
  The Alt time-field and Ctrl+N notification shortcuts appear in the legend only
  while a deadline is configured; removing the deadline hides them again.
- `§` then **↓** — browse the list with the selection on the **newest** note (top).
- `§` then **↑** — browse the list with the selection on the **oldest** note (bottom).
- `§` then **Home** — browse the **most recent 10** notes; pressing **↓** past the
  bottom reveals 10 more at a time. The `§↑`/`§↓` menu is never capped at 10.

While the list is open:

- **F1** — open the **categorized hotkey help screen**. The browse list no longer
  trails a long unreadable key legend at the bottom; it shows a single
  `F1-hotkeys` hint instead, and every binding is documented on this full-screen
  page grouped by task: *OPENING & CLOSING*, *MOVING & SELECTING*, *NOTE
  EDITING* (**F2**, **Delete**, **Ctrl + D**, …), *TASK FLOW*, *AGENTS &
  MODELS*, *TIME & SCHEDULING*, *ORGANIZING*, *VIEWS, FILTERS & SEARCH*, *GIT*,
  and *ARCHIVE & DONE LISTS*. The overlay is fixed height and cannot scroll, so
  the catalog is **paged**, never clipped: **← / →** move between pages,
  and the header shows `— page N/M`
  whenever more than one page is needed.
  **Ctrl+F** filters the catalog; **Enter** keeps that filter, and **Esc**
  clears it. Outside the search box, **Esc**, **Q**, or **Backspace** clears
  a filter first and otherwise closes help; **F1** closes it directly. The
  Notes catalog is defined as `Hotkey` entries in `src/hotkey/notes_hotkeys.py`;
  `src/hotkey/notes_help.py` builds its categories and pages from those entries.
  Runtime keycodes remain in `src/hotkey/notes_keymap.py`, and named bindings
  are linked to their catalog entries. Update the relevant entry when changing
  a binding. Text-entry editors such as note composing keep **F1** free.
- **I** — copy a compressed features list for the selected note's project
  (or the sole project in the active filter if the note has no project);
  **Ctrl+I** copies its full history. If no project resolves, **I** opens the
  selected card's image manager. **Shift+I** opens the image manager directly.
  It shows attachment thumbnails;
  **A** opens the screenshots-folder chooser without a second confirmation,
  **Ctrl+Shift+V** pastes an image from the clipboard, and **Delete** asks before
  removing an attachment. Sending the card to any configured coding-agent
  harness forwards every cached attachment in card order before the note prompt.

- **↑ / ↓** — tap to move one row or hold to scroll. Releasing the key stops
  scrolling without replaying queued repeats. In `§Home`, moving down past
  the page reveals more notes.
- **←** — switch to composing a new note, or return to a draft you were writing
  before you opened this list (so browsing never discards it).
- **→** — paste the selected note into the focused window **and delete it** from the
  list (the default). The pasted note is moved into the used-notes history.
- **Ctrl + →** — paste the selected note but **keep it** in the list (it stays in
  the active stash and is not added to the used-notes history).
- **Ctrl + C** — copy the selected note's full text to the **clipboard** and show a
  clear purple corner **notification** confirming the copy. The note stays in the list
  (copying does not paste, archive, or delete it), and works in the used-notes,
  done, and daily views too. A red notification appears if the copy fails.
- **Ctrl + D** — **duplicate** the selected note as a fresh clone kept in the
  same list (active and daily views). The clone gets a new id/timestamp and a
  reset daily-done state but copies every other field (text, deadline, project,
  tags, schedule, images, agent config) verbatim; a green corner notification
  confirms the duplicate. The used-notes and done history views are read-only
  for duplication, so **Ctrl + D** there is silently ignored.
- **Delete** — delete the selected note but **keep the list open**, moving it into
  the used-notes history just like a note removed by pasting it.
- **F2** — for a selected **In Progress** task with a registered ACC session,
  edit its AI summary directly in the Notes row, prefilled with the current
  summary. **Enter** saves a nonblank replacement; **Esc** cancels. The saved
  summary updates the CLI window title without changing the task text.
  Other notes retain the normal note-writing editor, prefilled with their
  current text; **Enter** or **Esc** saves that note edit and returns to the
  originating menu. Saving a newly composed note still closes the overlay.

- **Ctrl+Shift+B** — bind the selected active note to an ACC taskbar session.
  Choose a session with **↑ / ↓**, press **Enter** to bind it, or **Esc** to
  cancel. Picker rows show the session's model and status when available,
  plus priority, effort, and task details from its linked note. Sessions without
  a linked note leave those note-specific details unset. Reopen the picker to
  see the current binding or select a different session. This watch is separate
  from the note's own agent session. A bound note has a muted blue background
  and the watched session's name at the right of its row before completion.
- When the watched session finishes a newly observed run, the note is shown
  above pinned notes with a flashing dark background and an exclamation mark;
  the session name appears in a box at the right end of its row. Select that
  note and press **Esc** to dismiss the alert without editing the note. The
  alert is held in memory until dismissed. An already finished live session is
  treated as the baseline when first observed. If the session's linked source
  task is in Done, the alert is recovered even when the session no longer
  appears in the taskbar; this Done-based alert can reappear after an app restart.

- **U** — edit the selected note's individual agent configuration. **Ctrl+U**
  opens the separate reusable-preset menu; add, edit, delete, or reorder model
  and reasoning-effort combinations there. New presets appear directly below
  the selected preset, and provider glyphs and colors identify each entry.
  Use **Alt+↑ / Alt+↓** to move the
  selected preset earlier or later, immediately renumbering its
  **Ctrl+Super+1 … Ctrl+Super+0** quick-apply slot. A compose draft can apply one with
  **Ctrl+U**, including a draft that will be added to In Progress.

You can also focus the tracked CLI window on the X11 desktop and press **F2**:
an empty inline editor appears near the top of that window. Type the replacement,
then press **Enter** to save or **Esc** to cancel. Its saved summary appears in
the linked In Progress row on the next monitor refresh. The terminal command
`acc sessions rename SESSION_ID "New summary"` uses the same ACC operation;
`acc help sessions` describes the command.

Every Notes agent launch passes the task prompt and any dispatch-skill prefix
directly as one prompt argument without appending session startup instructions,
while preserving model, reasoning and attachment flags. Existing-worktree
prompts use the selected native policies rather than the retired
general-programming-guidelines skill.

A current `Conversation interrupted` state displays as red (`#ef4444`) in
Notes agent badges, matching ACC's CLI outline and taskbar. Quota heads-up
notices, model footers and unsent composer text preserve that state. A newer
accepted task-start hook clears a matched native abort; native interruption
persists through hidden banners or unavailable captures until that start.
Pane-only banners also clear after resumed assistant output; old completion
receipts do not. The fallback recognizes Codex's 5h quota and shortcuts/warning
footers. Notes normally consumes ACC's published stopped status and applies the
same native timestamp and banner rules when using its local fallback. ACC also
announces an interrupted turn once with its model, project and workspace,
respecting the shared TTS mute setting.

An active `/goal` colors that agent's running timer purple in the notes
list. The badge reads the goal flag from ACC's published status, including
Codex goals stored in the selected account. For these goals, the displayed
elapsed time follows the goal's creation time across Working turns; each new
turn does not reset it. Claude's visible goal status line remains a local
color fallback, on its own line or at the end of a custom statusline row.
Paused and completed goals use the regular task timer.

- **¨** (the unshifted Nordic key immediately right of **å**) — open the
  available Codex accounts for the selected note. Usage figures come from the
  status snapshot and may be unknown. Both this picker and the focused console's
  **F9** account switcher skip accounts at ACC's configured weekly quota floor
  until their weekly reset. Press **1–9** to apply that
  available `CXn` directly, **0** to clear the override, or use **↑/↓ + Enter**. The override is launch-local and never
  changes ACC's saved default; only an explicit `caN` launch does that. A Codex
  note shows the choice as a purple **CXn** badge immediately before its model.
  In the **P** project menu, **¨** opens the same picker for the highlighted
  project’s default. **0** clears it.
  Project CX defaults also appear beside the project name and are inherited by
  Codex tasks without an explicit task override. Other harnesses ignore them;
  clearing a task override restores project inheritance, then ACC’s default.
- **Ctrl+Shift+1 / Ctrl+Shift+2** — assign **CX1 / CX2** directly. In **P**,
  this sets the highlighted project’s default; in the notes list it sets the
  selected task’s project default (or its own override when untagged).
  **Ctrl+Shift+0** clears that setting. Digits **1–9** select registered ids;
  unavailable accounts leave the setting unchanged. Assignment keeps a valid
  Codex GPT model, otherwise selects the first enabled GPT model for the target
  task and adjusts its reasoning effort through the usual model selector.
  A project-menu assignment adjusts the highlighted task only when it belongs
  to that project. Other tasks inherit the account only when using Codex.
  Clearing CX never changes the model. If no GPT model is enabled, enable one
  through **Ctrl+Shift+M** before assigning an account to a task.
- **Enter** — on a Todo or Blocked task, promote it to In Progress and start
  the configured agent flow. On an In Progress task, open a fresh terminal
  attached to its linked ACC tmux session. If the pane is absent after reboot,
  ACC restores it from the persisted registry bookmark first. If an older
  launch linked the session to an untitled duplicate note, the original row
  can recover an opening link using its saved ACC title, matching project,
  and full launch prompt. Recovery runs in the background after every restart,
  rejects ambiguous matches, and does not edit either note or copy session
  metadata between them. A note with a saved title never falls back to an
  unrelated agent solely because it shares a project. New launches retain the
  note id directly; older bookmarks recover through an exact
  prompt/project match and the persistent agent feature key. Ambiguous matches
  are never selected, and an unlinked row remains a no-op so its prompt is not
  launched twice.
- **Ctrl+Alt+Enter** — on an In Progress task, open the normal harness/model/effort
  picker for a receiving agent, capture the linked tmux pane's complete retained
  scrollback, write it to a markdown file under the launch project's `tmp/`
  directory, create an isolated handoff worktree, and send a compact prompt that
  references that file plus the task note. The receiving agent is told to read
  the instructions inside the goal before continuing. Goal-enabled ACC launches
  are left on so `/goal` prefixing applies normally. Receiver worktrees use the
  recognizable sibling path
  `.worktrees/<project>/<project>_transfer_feature-<timestamp>`. A successful
  transfer also adds the internal `context-transfer` marker to the Phrase
  Automation note; that reserved provenance label cannot be created or assigned
  through the user tag menu.
- Project-linked tasks show their assigned workspace as a compact `W1`–`W10`
  label. Fresh agent terminals and explicit ACC session recovery are placed on
  that workspace. After login following a reboot, the app automatically
  reopens saved conversations for unbenched **In Progress** tasks, including
  missing tmux panes. Recovery runs once per boot on a background worker and
  opens the eligible terminals concurrently, with one window per saved
  session. Routine app reloads respect terminals closed during that boot.
  Startup skips already attached windows and avoids GNOME monitor 1.
  It keeps a saved monitor if connected and uses the primary or another
  connected monitor when needed. If no alternative display is available, automatic reopening
  is skipped. Historical, ambiguous, and missing conversation links never
  start a replacement prompt. After the startup windows are open and their
  placement is confirmed, Notes applies the **Super+T** application grid once
  per destination workspace and monitor without switching workspaces.
  Notes uses `agent-command-center sessions attach SESSION_ID` for each restore.
  On X11, only sessions hidden in the ACC taskbar start minimized and stay
  out of the grid. Other restored terminals remain visible on their workspaces.
  Marking the task done queues deactivation
  of its linked tmux session.
- **Ctrl+Shift+R** and **Enter** return a session to its last saved connected
  monitor. ACC detects and persists the terminal's actual display using GNOME
  display identity and terminal geometry; Notes uses that same resolver for
  its final placement. A saved monitor wins over a workspace monitor pin,
  while the project's workspace and tile still apply. Disconnected displays
  use the existing workspace/primary-monitor fallback. This also works from
  the app's Python virtual environment. The notes document is not rewritten
  to store monitor preferences; they live in ACC's session registry.
- Benching an In Progress task with **F6** closes only that task's Kitty window
  in its assigned workspace; its tmux session remains alive and can be
  reopened when the task is un-benched.
- Live In Progress rows also show the linked ACC session's generated Kitty
  title (`🪟 …`) beside the agent status.
- GPT model choices include GPT-6.3 Astra (low through max), GPT-6.2 Sol and
  GPT-6.2 Astra (low through ultra), legacy GPT-6.1 Sol (low through max),
  GPT-6.1 Terra, GPT-6 Luna, and GPT-6 Astra. Select a model and reasoning
  level in the Notes picker; the existing
  initial picker selection stays unchanged. NVIDIA uses its
  wrapper-configured model and does not list ChatGPT models in the Notes model
  picker. Older NVIDIA/GPT selections route to Codex at launch without rewriting
  saved notes; older Sol assignments resolve to GPT-6.1 Sol when launched.
  Select the task and press **Ctrl+R**, then **Enter**, to retry.
- Live In Progress model badges follow the model reported by the bottom row of
  the linked ACC tmux pane for Codex, Claude Code, OpenRouter, NVIDIA, Qwen,
  Cline, Grok, and OpenCode. A changed model is persisted into ACC's restore
  command, so reopening the session keeps the model selected in the TUI.
- The agent monitor refreshes tracker/status badges once per second and caches
  tmux pane contents and window titles between faster custom refreshes. This
  bounds CPU, subprocess, and overlay-redraw load as the live agent fleet grows
  without putting terminal capture work on the grabbed input-device thread.
- Active agent badges display an **elapsed timer**; waiting and finished agents
  display **ATTN** or **DONE**. A linked run
  is shown as **DONE** when its process disappears, or when the tracker reports
  no active turn and its still-live shell has produced no meaningful output for
  two minutes. This is display-only: the note stays In Progress until you mark
  workflow completion explicitly from the notes UI.
- The attention monitor uses the event time in notify.log when it records an
  **ATTN** pulse. Restarting the monitor does not turn old permission requests
  into fresh attention for already-finished agents.
- The ticking run clock uses ACC's published run start, or the tracker's active
  turn start while ACC is unavailable, and appears only during an active task.
  Unknown active starts show **--:--**, never the word RUNNING. ACC requires a
  recorded Codex task-start event before activating a project, even if restored
  output contains a Working counter. A waiting **ATTN** phase shows no run clock;
  a terminal's process or tmux creation time is not a task start.
- When ACC publishes `queued_reset_at` for a linked Codex session, the In
  Progress badge shows a yellow-green negative countdown (for example,
  `-1:22:00`) before **STOPPED**. Linux Keyboard Workflows reads that ACC deadline from
  `agent_status_snapshot.json`; it does not poll or infer rate limits itself.
- The grey age on an In Progress row uses the later of its note-text edit and
  ACC's last worked time. A Codex rate-limit heads-up can therefore reset that
  displayed age, matching the agent window, without editing the saved note.
  Other notes still show the age of their text.
- In Progress rows whose task owns a worktree carry a **↓N lag badge** left of
  the agent status: how many commits that worktree is behind its repository's
  primary branch, the same number GitHub prints as "N commits behind master".
  A worktree that is level with the primary branch shows nothing at all.
  The color ramps green → yellow → red across the rows currently listed, so the
  reddest badge is always the most stale task you can actually see; revealing
  the bench (**F7**) folds the benched rows into both the numbers and the ramp.
  Calculation and background caching are owned by Agent Command Center's
  `worktree_behind.py`; `src/notes/worktree_behind.py` re-exports its public
  `compute_behind_count` and `WorktreeBehindCache` API. Notes keeps checkout
  selection, badge colors, and repaint handling here. No Git runs on the
  hotkey thread, so a freshly opened list fills its badges in a moment.
  The [installation steps](#install) cover the ACC prerequisite and source
  lookup order. The master installer installs ACC first.
- **X** — expand or collapse a selected note that is truncated by the overlay.
- **T** — add or edit the selected note's deadline (the time editor works
  for the deadline when no event date is set, or the notify-before offset when an
  event date is set with **E**). **← / →** cycles hour, minute, day, month, and
  year; **↑ / ↓** changes the selected value and writes it to JSON immediately.
  Time uses 24-hour `HH:MM` format. **Enter** returns to the list, **Delete**
  clears the time, and **Ctrl + T** removes the configured time again. The Alt
  hotkeys appear above the usual hints only while editing.
- **Y** — add or edit the selected note's **relative schedule** (`Sch: HH:MM:SS`).
  **← / →** cycles hour, minute, and second; **↑ / ↓** changes the selected value
  and writes it to JSON immediately. **Enter** returns to the list, **Delete**
  clears the schedule, and **Ctrl + Y** removes a configured schedule straight
  from the list. A new schedule starts counting immediately; expiry promotes a
  fully model-configured task to In Progress and launches its configured coding
  agent. Tasks already in **In Progress** remain editable, but never move into
  the **Scheduled** list; any schedule metadata stays attached to the running
  task instead.
- **R** — **schedule the selected note for the next rate-limit reset.** Arms the
  note so it fires the minute *after* its coding agent's usage limit next
  resets — ideal for queueing work to start the instant a fresh window opens.
  The reset instant is read from the optional
  [`agentic-cli-status`](https://github.com/mikaeltorni/linux_taskbar_agentic_coding_cli_status_bar) taskbar
  poller, which already tracks every CLI's rate-limit windows; **R** reuses that
  data rather than probing any CLI itself. The note's launcher decides which
  window is used — `ca`→Codex, `cca`→Claude Code, `ga`→Grok, `oa`→OpenRouter —
  and the soonest upcoming reset for that CLI is chosen (so a 5-hour window is
  picked over a weekly one when it resets first). Weekly windows can be days
  away: the relative timer is **not capped at 24 hours**, so a multi-day
  schedule is armed correctly. Arming requires a **selected model** (press **u**
  first) so the scheduler can actually launch the note when it comes due;
  without one — or when no reset time is published for the note's CLI — a red
  centered warning appears in the middle of the screen (styled like the
  Shift+Delete confirmation) instead of arming. **Disarm** by removing the
  schedule (**Ctrl + Y**, or **Delete** in the schedule editor) or by pressing
  **R** again on the note while it sits in the Scheduled tab. **If the
  `agentic-cli-status` service is not installed** (its
  `$XDG_STATE_HOME/agentic-cli-status/` state directory is absent) the **R**
  key does nothing and is hidden from the hint line entirely.
- **E** — add or edit the selected note's event date and time. **← / →** cycles
  hour, minute, day, month, and year; **↑ / ↓** changes the selected value and
  writes it to JSON immediately. **Enter** returns to the list, **Delete** clears
  the event, and **Ctrl + E** removes the event and its notify-before offset.
  **Ctrl + Shift + E** opens the selected note in VS Code.
- **K** — toggle **night mode** on the selected note. A night-mode note shows a 🌙 moon glyph right of its project square and launches its configured coding agent with an appended directive to finish the work autonomously without asking the user any questions about the architecture or approach.
- **J** — toggle **pin** on the selected todo, in-progress, blocked, or scheduled
  note. Pinned notes show a 📌 pushpin and sort above every unpinned note in the
  same category (priority, deadline, project, and recency still order notes
  inside the pinned band and inside the unpinned band). Press **J** again to
  unpin. Done and archive views ignore pin.
- **N** — on a note with no event date or deadline, open the deadline editor
  (the same editor opened by **T**); once a deadline exists, toggle the selected
  timed note's notification bell. New deadlines default to **🔔 on**; undated
  notes show no bell, and **🔕** timed notes remain sorted by deadline but do not
  display an alert.
- **H / M / L** — set the selected note's priority to **high** (yellow-orange),
  **medium** (greenish-yellow), or **low** (green); the row is colored along a
  readable urgency gradient. Pressing the note's current priority key again
  clears it, so priorities can be changed at any time. Overdue deadline rows
  stay red regardless of priority. Pinned notes still lead the list; among
  unpinned notes, deadline rows keep their time-sorted spot inside each priority
  band and undated notes re-sort by priority immediately.
- **Alt + , / Alt + .** — nudge the selected note's reasoning effort down or up
  one rung on that model's supported ladder, clamping at both ends and clearing
  the setting when lowering its bottom rung. Models without reasoning control,
  including both Grok choices, ignore the shortcut and never store an invalid
  effort. The new effort shows as a heat-ramp badge (⚡EFFORT) in the row and as
  a corner toast; clearing it shows **CLEARED**. This also works on In Progress
  notes to configure the next **Ctrl+R** retry without changing the already
  running agent.
- **Alt + K / Alt + L** — cycle the selected note's configured model/provider
  backward or forward through every model in the agent catalog. The provider
  follows the selected model, while the reasoning effort is preserved whenever
  possible and otherwise snapped to the closest enabled level for that model.
  Like the effort toggle, this applies to **Scheduled**, **Todo**, and
  **Blocked** notes, not a running **In Progress** agent.
- **Alt + I / Alt + O** — skip backward or forward to the adjacent provider,
  selecting its nearest enabled model. Providers with no enabled models are
  skipped, and the selected reasoning effort is preserved or snapped to the
  closest supported rung.
- **F8** — improve the highlighted note or current **Space** / **Shift +
  ↑/↓** multi-selection into concise Goal directions. Clarification questions
  appear together; Qwen changes only the accepted note text, and the coding-agent
  model is selected later through the normal Enter send flow. No note is changed
  until the final confirmation.
- **Ctrl + M** — configure the enabled model rows for each harness. Choose a
  provider, toggle rows with **Space**, enable all with **A**, disable all with
  **N**, or refresh the dynamic provider catalog with **R**. Codex/Claude Code
  use their installed catalogs; Cline, OpenRouter, OpenCode, and LM Studio also
  discover the models currently exposed by their local provider configuration.
  Grok exposes the installed launcher's exact choices: **Composer 2.5**
  (`grok-composer-2.5-fast`, `-comp`), **Grok 4.7** (`grok-4.7`, `-grok` /
  `-grok47`), **Grok 4.6** (`grok-4.6`, `-grok46`), and **Grok 4.5**
  (`grok-4.5`, `-grok45` / `-grok-4.5`).
  Preferences are stored separately from `notes.json` under the XDG config
  directory. The **⚡** badge is the note's reasoning-effort level (low through
  ultra), not a provider icon.
- **D** — open the **daily-task view**, the active notes flagged daily filtered
  into a focused list you can edit like the active list (the used/done views stay
  on **Home**). Press **D** again (or **← / Esc**) to return to the active list.
- **Numpad 1-9 / 0** — mark the matching daily-box task **done** (or undone).
  The digit next to each task in the right-side box is its numpad key, and the
  keypad keys work **whether or not NumLock is on** (they are read at the evdev
  layer, before NumLock translation).
- **Home** — switch to the **used-notes view** (notes already pasted or deleted).
- **G** — open the **tag submenu** for the selected note (see below).
- **Alt+1 … Alt+0** — quick-tag the selected note with the tag in slot 1-10
  directly, mirroring the compose-view `Ctrl+Alt` shortcut; pressing the
  already-tagged slot again clears the tag. Holding the key while sweeping
  **↑/↓** replicates the tag set onto neighbouring notes.
- **B** — toggle the selected note into or out of the **Blocked** tab. From the
  todo or in-progress list it moves the note down to Blocked (tasks that cannot
  be started yet); from the Blocked tab it moves the note back up into the todo
  list. Blocked notes behave exactly like todo notes for the other hotkeys
  (see the Blocked tasks section below).
- **Esc / Backspace** — close the overlay without doing anything.
- **Ctrl + F** — open a temporary **search box** at the bottom of the list
  (while any notes list is open). For active notes, a non-empty query searches
  beyond the `S` browse filter while still respecting the workspace filter.
  Clearing the query restores the `S` browse-filtered view. The
  query is matched case- and accent-insensitively against the note text,
  project name, and tag labels, and updates the list as you type. Press
  **Enter** or **Esc** to leave the box: with text typed the search stays
  applied and the narrowed list is shown behind it; with an empty box it
  closes entirely. **Backspace** deletes a character (it does not close),
  and a second **Ctrl + F** toggles the box closed.

In the **used-notes view** (reached with **Home**):

- **↑ / ↓** — move the selection.
- **→** — paste a used note again; it is bumped back to the top of the history.
- **Delete** — drop a used note from the history, keeping the view open.
- **Home** / **←** / **Esc** — return to the active notes list.

The done-menu list (**D**) shows finished tasks newest-first — the most
recently removed (marked-done) task sits at the top — regardless of each note's
original creation date, priority, deadline, or project. Marking a long-standing
task done most recently lifts it above tasks you finished earlier; the list
always reflects the moment each task was added to the done menu, not its age.

#### Daily tasks (right-side box)

Notes flagged **daily** (with **Ctrl+Shift+D** while composing) form a recurring
to-do list shown in a separate box to the **right** of the notes overlay,
in its own overlay window. The box appears whenever notes mode is open **and**
at least one daily task is still undone for the day; when every daily task is
done (or none exist) the box is hidden.

- Marking a task done (**numpad** digit, or the **D** view) does **not** remove
  it — the row stays in the box **struck through** so you can see what's already
  handled.
- Done tasks **reset at 6 AM local time**: after the boundary a task counts as
  undone again automatically (computed at read time — no background job — so a
  service restart never loses or double-fires the reset).

#### Tags (short user-named labels)

Tags are lightweight, user-defined labels for notes. Unlike projects they carry
**no git-repository binding** — a tag is just a short piece of text plus an
optional color. They reuse the exact same submenu and color-randomizing config
component as projects, so creating and coloring a tag works identically to
creating and coloring a project.

A note can carry any number of tags. In the browse list and in the compose line
each tag renders as a short, colored, **user-named** token (e.g. `[ship]`) at the
row's tail — not as a project color square. Tag names are entered by the user,
up to the per-tag length limit, and each tag's color is set with the same R/G/B
picker used by projects; **R** rerolls all three channels to a fresh random
color, just like a project.

- **G** (browse list) or **Ctrl+G** (compose) — open the tag submenu for the
  note. **A** adds a new tag (type a name, then **Enter**); **E** edits the
  selected tag's name and color; **↑ / ↓** move the selector; **Alt+↑ / Alt+↓**
  reorders the tags (renumbering their quick-assign slots); **→ / Enter** or
  **1-9 / 0** toggles the highlighted/slot tag onto the note; **Delete** or
  **Backspace** deletes the highlighted tag (and untags every note); **← / Esc**
  returns.
- **Alt+1 … Alt+0** (browse) or **Ctrl+Alt+1 … Ctrl+Alt+0** (compose) —
  toggle the tag in slot 1-10 onto the note without opening the submenu. On the
  browse list, holding the key while sweeping **↑/↓** replicates the resulting
  tag set onto neighbouring notes (one git commit for the whole sweep).
- **S** — open the **unified filter** menu. **Tab** / **Shift+Tab** switch
  between **projects**, **groups**, **tags**, **agent harness**, **agent
  model**, and **reasoning effort**; **↑ / ↓** move within the active
  dimension; **Space** toggles the highlighted row; **→ / Enter** applies every
  dimension; **Delete** clears all filters; **← / Esc** returns without
  applying. Project, group, harness, model, and effort selections are
  **OR-matched** within their dimension; tag selections are **AND-matched**; every
  active dimension must pass. Saved filter references unavailable in this
  checkout are ignored while reading and preserved during unrelated changes.

  The **projects**, **groups**, and **tags** dimensions also offer a **∅ none
(untagged)** row (right after `✻ all notes`). Toggling it on shows the notes
for that dimension that carry *no* value — notes with no project, no group
membership, or no tags — so untagged notes are no longer left out when a
positive selection is also active in that dimension. The untagged row is
**OR-combined** with any selected projects/groups/tags, and it is preserved
across reloads (it is stored as part of the browse filter). The agent
harness, model, and effort dimensions already behave the same way with their
`∅ none (unset)` row.

Tags are stored in the same `notes.json` document as projects and notes, in a
`tags` array of `{id, name, color}` objects, and a note references tags by id in
its `tags` list. The tag schema migrates automatically alongside the note schema.

#### Project completion bars

Project names in the notes overlay show a yellow star count and a cyan fork
count immediately after the name. For projects linked to a GitHub checkout,
the app reads both counts from GitHub's repository API in the background through
`gh`. Projects without a linked repository omit both indicators. For linked
repositories, `?` means no count is available yet or the origin is not GitHub.
Cached counts refresh in the background after five minutes on the next overlay
redraw; the last successful counts stay visible if GitHub is temporarily down.

GitHub star and fork activity is published by Agent Command Center, which polls
the linked repositories' stargazers every minute and records every event —
including the username of who removed a star — in
`$ACC_TRACKER_STATE_DIR/github_activity.json`. This app subscribes to
that ACC document; it never calls the GitHub activity API itself. Open the
notes list with `§` then `Down`, press `P` for projects, then `L` for the
timestamped activity log. Opening the log requests a fresh read and updates
the visible list when it finishes. New stars and forks show a temporary
top-right notice, and a removed star shows a red `-★ REDSTAR · @user` notice
naming who removed it; in the log the row renders as `-★ @user REDSTAR repo`.
A star removed before a scan cannot be observed by the GitHub polling API, so
leave it starred until the notification appears when testing.

Every project carries a live **completion gauge** showing how much of it is
finished, so a glance at the notes screen tells you which projects still have
work left. The gauge counts **every task tagged with the project**: the active
todo notes (the `current_notes` list), the in-progress notes (the
`in_progress_notes` list, promoted out of the todo list with Enter), and
the archived done notes (the `done_notes` / used-notes collection reached with
**Home**). A note tagged with
several projects counts once toward each, and untagged notes never affect a
project's totals. For each project the count is shown as a 12-cell block gauge
followed by `NN%  done/total`, for example `████░░░░░░░░ 33% 1/3`.

#### Workspace activity graph

Run the app with `uv run python main.py`; the weekly counters and meters
appear in the Notes workspace footer and project-menu activity graphs.

Agent Command Center publishes the shared `daily_activity.json` snapshot while
its tracker monitor runs. Notes reads it in a background worker and shows the
last completed snapshot; the optional ACC AFK screen uses the same workspace
data. If ACC is not running or has not published a snapshot yet, the graph
remains empty until one is available.
Open Notes with `§` then `Down` and look in the workspace footer, or press
`P` and highlight a project to see its calendar. For each date a yellow
`★N` counts star gains and a red `★N` counts star removals. When a date has
both kinds of activity, the red count appears first, followed by the gold count.
Commits, tokens, and agent time follow the stars.
When the ACC AFK screen is visible, intercepted playback and volume keys
continue to control media without dismissing the screen; ordinary input wakes it.

The activity graph beside the footer bars sums daily commit counts from every
visible project repository and the separately configured Git-backed notes
repository. The notes repository is counted once if that same checkout is also
tagged as a visible project. This workspace total can therefore differ from a
count taken from one code repository. Project-menu graphs remain scoped to the
selected project's repository. Counts come from local Git history, use the
machine's local calendar day, and include only commits authored or committed
by the repository's configured `user.email`, excluding unrelated upstream
history. They refresh in the background; rendering the
graph does not fetch or push repositories.
When daily token totals are supplied, a cell prints a compact value next to
its commit count (for example, `6.7M` means 6,700,000 tokens). Empty totals
leave that part of the cell blank.
ACC combines its published `daily_token_usage.json` into `daily_activity.json`
in `$ACC_TRACKER_STATE_DIR` (default
`~/.local/state/codex-agent-tracker/`), alongside commits and stars. Daily and weekly totals measure all
processed tokens: input (including cached context) plus output. Cached context
counts on each request that uses it, so long sessions can accumulate hundreds
of millions of tokens without generating that much new text. These are usage
counts, not monetary costs. ACC's Codex and Grok throughput rates separately
measure generated output; reasoning is counted according to each provider's
reported counters without adding subsets twice. Older ACC publications counted
only generated output for Codex and Grok daily totals; the corrected publisher
rebuilds available histories with the processed-token metric and preserves
retained totals for missing sources.
ACC owns the walk of local Codex,
Claude Code, OpenCode, and Gemini CLI histories; Linux Keyboard Workflows does not
scan those files. ACC retains per-source snapshots so totals remain after a
history file disappears, maps sibling `.worktrees/<project>/` checkouts to the
live repo, and counts copied Codex rollouts once (most complete snapshot).
The ACC collector refreshes this activity snapshot approximately every five
minutes. The Notes cache checks for updates in a background worker while the
view is in use; rendering never waits for disk I/O.
Project-menu graphs use the session's working directory to assign tokens to
the selected project; sibling `.worktrees/<project>/` checkouts count toward
their live project. Usage without a known directory appears only in the
workspace total.
Empty days keep a faint fill. Days with commits start with a more visible
background tint, then opacity rises linearly with their share of the busiest
day's commit count, reaching full opacity at that peak. The label text color
stays fixed; token and star totals remain visible as labels but do not change
the commit-based background scale.
The visible graph spans up to 12 weeks and contracts further on narrow screens.
The workspace footer also shows total active agent time on the left of each
date when ACC publishes a `daily.runtime` entry. The time uses the same color as the AFK
display, from soft orange for short runs to bright green at eight combined
agent-hours. Gray values prefixed with `~` include a token-based estimate.
ACC adds concurrent agent time, excludes observed answer and rate-limit
waits, and publishes the label and color. The Notes menu shows seconds below
a minute (`18s`), minutes and seconds below an hour (`59:59`), and total hours
and minutes from one hour onward (`1h00m`, `1h23m`, `74h01m`). The workspace accepts older
snapshots with no runtime field.

Each week header shows its compact token total and, when runtime is available,
its total active agent time. Both sum Sunday through Saturday up to the current
date. A weekly time total that includes an estimate starts with `~`. Empty
weeks show `0K` tokens and `0s` when the time series is displayed.
The teal token meter and the muted violet time meter to its right have the
same width. Each fills upward from Saturday's bottom edge toward Sunday and
scales to the busiest visible week for its metric. If the peak is 1M tokens,
a 100K week fills 10% of the height. Positive totals have a one-pixel minimum.
Daily commit tint stays in the commit-label area where the meters are shown.

#### Blocked tasks (third active-list tab)

The browse list shows three active sections stacked top to bottom: **In
Progress**, then **Todo**, then **Blocked**. The Blocked tab holds tasks that
cannot be picked up right now (waiting on something else, blocked by a
dependency, or simply not actionable). Press **B** on a todo or in-progress
note to drop it into Blocked; press **B** again while the Blocked tab is
selected to pull it back into the todo list. Blocked notes keep the same
hotkeys as the todo list, so the workflow is identical:

- **→** — paste the blocked note into the focused window and delete it from the
  list (the default), moving it into the used-notes history.
- **Ctrl + →** — paste the note but keep it in the Blocked tab.
- **F** — mark the blocked note done (it leaves the active lists for the done
  view, reached with **Home**).
- **Shift + ←** — return the blocked note to the todo list (without needing **B**).
  Plain **←** opens compose, same as on the todo tab.
- **Enter** — promote the blocked note straight into In Progress and open
  the send-to-agent menu, exactly like Enter on a todo note.
- **Delete** — archive the blocked note into the used-notes history.
- **↑ / ↓** — move the selection across all three sections as one continuous
  list (In Progress → Todo → Blocked).

Blocked notes are an active collection, so they keep their deadline
notifications armed just like todo and in-progress notes, and they count toward
project completion gauges alongside the other active and done tasks.

#### Project workspaces

From the Notes list, press `P` to open Projects and highlight a project. Hold
`Right Ctrl` and press a number-row key from `1` to `9` to set that workspace,
or `0` for W10. For example, `Right Ctrl+8` sets W8. The Projects menu stays
open and shows the new `W#` label, which also appears on tasks tagged with
that project. `Left Ctrl+Left Shift+Left Alt` with the same digits also sets
the workspace. A plain digit selects a project slot for tagging the note.

Use `Left Ctrl+Left Shift+Left Alt+Delete` to clear an assignment. Assignments
are optional, so existing projects continue using the desktop's normal
placement until configured.

#### Workspace monitors and auto-tile

Each workspace (W1–W10) can optionally target a monitor (M1–M6) and a
half-screen tile (`right` / `left` / `top` / `bottom`) for agent terminals.
In the project submenu, assign a project to a workspace first, then press
`Left Ctrl+Left Alt+1`–`6` to set that workspace's monitor and
`Left Ctrl+Left Alt+R` / `L` / `T` / `B` to set its tile mode. Use
`Left Ctrl+Left Alt+Delete` to clear the workspace's monitor/tile settings.
Project rows show compact `W#`, `M#`, and `TILE-*` labels when configured.

A project that has no monitor of its own is **not** left to the window
manager: new agent terminals open on the desktop's main monitor. Without that
default the terminals landed on whichever monitor held the focused window, so
starting agents while another app was focused on a side screen threw every new
window onto that screen. Because it is automatic rather than assigned, every
project row shows the fallback as a **red** `M#`, next to any `W#`/`TILE-*` it
does have; an assigned monitor keeps the normal row color. The main monitor is
read from Mutter (`org.gnome.Mutter.DisplayConfig`, whose logical-monitor order
is the `MoveToMonitorN` numbering), falling back to `xrandr --current --query` output
order, and can be forced with `KBW_PRIMARY_MONITOR`. Opening the
notes UI re-checks the layout with one `xrandr --current --query` fingerprint
and only re-probes when a screen was actually added, removed, moved, or
re-primaried. An explicit monitor override skips all display probes. Avoid
`--listmonitors`/`--listactivemonitors` here: NVIDIA still probes hardware with
those flags even when `--current` is supplied. The test suite pins notes geometry
and workspace discovery and rejects real `xrandr` subprocesses, so parallel
agent test runs cannot repeatedly probe the operator's monitors. See the
[2026-09-19 investigation](docs/desktop-lag-2026-09-19.md) for measured evidence.
Re-focusing an already-open agent window keeps configured-only
placement, so a window you moved by hand is never dragged back.

Fresh agent launches and ACC session recovery move the terminal to the project
workspace (xdotool), then focus it and call the same
`org.gnome.shell.extensions.MonitorWindowHotkeys` D-Bus methods
(`MoveToMonitor1`–`MoveToMonitor6`, `TileRightHalf`, …) that the Ctrl+Back
tiler in `linux_hotkey_setup` uses.

- Across the bottom of the main notes screen — and the compose/edit screen,
  which reuses the active-list view — one bar is shown per project, prefixed
  with that project's colored square and name like the list rows above. The
  bars are packed onto a single row; when they would overflow the screen width
  the extra projects wrap onto the next row, so a wide monitor shows every
  project at once and a narrow one never truncates. They are emitted only on
  the active lists (not the used/done drill-in views, where the header already
  reports the archived total).
- In the **project submenu** (`P` in the browse list, **Ctrl+P** while
  composing) the selected project's gauge sits between the project list and
  the hint, so you see how much is done before assigning it. A brand-new
  project being configured shows `0% 0/0` until notes are tagged with it.
- In the **project config submenu** (`F2` in the project submenu) the gauge for
  the project being edited sits between the color preview and the hint, so
  the count is visible while you rename or recolor it.

A project that has no tagged notes at all stays at `0% 0/0`; the gauge never
disappears, so you always see every project's current state at a glance.

Selecting a note types it through the same keystroke-emitter path used by
regular § commands, with a short per-key delay. It does not touch the clipboard
or send a paste chord, so terminal and GUI targets receive the same direct key
events.

When a deadline arrives, the configured corner overlay plays the bundled bling
and remains visible until that note is explicitly handled: press **N** to disable
its bell, **→** to type and remove it, or **Ctrl+→** to type and keep it. A
pending alert survives service restarts until one of those actions acknowledges
it.

### CLI Commands

Use `pa help` to list every subcommand, or `pa help <command>` for one
command's own options:
```bash
pa help              # full command list (same as pa --help)
pa help env          # options accepted by pa env
```
An unknown topic exits with status 2 and names the commands that do exist.

The accepted `pa` subcommands are `help`, `ls`, `sc`, `fast-archive`,
`fast-archive-noworktrees`, `fast-archive-test`, `env`, `add-in-progress`,
`note-add`, `note-update`, `note-launch`, `find-duplicates` (alias `fd`),
`audit-agent-tasks` (alias `ata`), `dupecheck_interval`, `ap`,
`mark-in-progress-done`, `mark-in-progress-transferred`, and `add-project`.
The interceptor runtime entrypoint is `main.py` (`uv run python main.py` in a
checkout); the installer provides `pa` as the console command and manages the
`phrase-automation-tmux.service` user unit (legacy receipt namespace
`phrase_automation`).

| `pa` command | Purpose |
| --- | --- |
| `help [COMMAND]` | List all subcommands or one command's options. |
| `ls` / `sc` | List/save saved terminal commands. |
| `fast-archive[-noworktrees\|-test]` | Archive finished worktree work (test variant is dry-run). |
| `env` | Print the automation environment. |
| `add-in-progress` / `ap` | Mark a task in progress. |
| `note-add` / `note-update` / `note-launch` | Create, update, or launch a note. |
| `find-duplicates` (`fd`) | Find duplicate notes. |
| `audit-agent-tasks` (`ata`) / `dupecheck_interval` | Audit/dedupe agent tasks. |
| `mark-in-progress-done` / `mark-in-progress-transferred` | Move a linked task to Done / Transferred. |
| `add-project` | Register a project. |

All hotkeys are evdev-level §-sequences defined in the root `default.json`
(`sequence`, `description`, `action`, `script`/`path`/`command`, `append_enter`,
`overlay_color`, `sound`; plus `section_keycodes`, `section_chars`,
`default_sound`, `command_variable_prefix`, `excluded_project_paths`) — the
only gsettings key this repository writes is `org.gnome.mutter
dynamic-workspaces false`.

### Configuration reference

`default.json` top level: `section_keycodes` (default `["KEY_GRAVE"]` — the §
key starts every sequence), `section_chars` (accepted section characters:
`` ` ``, `§`, `±`, `~`), `command_variable_prefix` (`§`),
`default_sound` (`sounds/command.mp3`), `excluded_project_paths`
(`["pxpipe"]`), and the `bindings` array (58 entries; each has `sequence`,
`description`, and an `action` with `script`/`path`/`command`). The shipped
bindings group by prefix: project openers (`§c…` family: `cm`, `ci…`, `cc…`,
`ca…`, `ch…`, `cw…`, `ct…`, `cp…`, `cl…`, `ck`, `cs`, …), kitty overlays
(`§ki`/`§km`/`§ks`, clipboard clone `§gcl`), saved commands (`§sc…`),
notes (`§p…` family incl. `§pp`, `§pe`, `§pa`), worktree/task (`§tw`, `§wa`,
`§zt`/`§zw`/`§zp`/`§za`), name transformer (`§tn`), AI command generation
(`§ac`), devbuild (`§d`), and more — run `pa ls` / read `default.json` for the
full list.

Environment variables: `pa env` prints every `KBW_*` variable
the interceptor reads (42 documented), grouped by purpose, with an optional
substring filter and `--json`; the machine-readable source is
`src/env_reference.py`. The main groups:

| Group | Examples (defaults) |
| --- | --- |
| Paths & state | `KBW_CONFIG_DIR` (`~/.config/phrase-automation`), `KBW_STATE_DIR` (repo `.cache`), `KBW_NOTES_FILE` (`notes.json`), `KBW_NOTES_HISTORY_FILE` (`used_notes.txt`), `KBW_SAVED_COMMANDS_FILE` (`saved_commands.json`), `KBW_COMMAND_USAGE_FILE` (`command_usage.json`), `KBW_NOTES_GIT_CONFIG` (`~/.config/phrase-automation/notes-git.conf`) |
| tmux service | `KBW_TMUX_SESSION` (`phrase_automation`), `…_TMUX_APP_WINDOW` (`app`), `…_TMUX_SHELL_WINDOW` (`shell`), `…_TMUX_CHECK_SECONDS` (5), `KBW_RESTART_SECONDS` (15), `KBW_INPUT_SETTLE_SECONDS` (10) |
| Installer (unattended) | `KBW_NOTES_MODE` (`git`), `KBW_NOTES_REPO`, `KBW_CONFIRM_KEY_LOGGING` (must be `1` to accept key logging) |
| API keys (from `.env` / env) | `OPENROUTER_API_KEY`, `OPENROUTER_*_MODEL`, `OPENROUTER_ENDPOINT`, `OPENROUTER_ENV_FILE`; `TRELLO_API_KEY`/`TRELLO_API_TOKEN` (see `.env.example`) |

`pa mark-in-progress-done` moves one linked task from In Progress to Done.
The note-only form requires `--id NOTE_ID` and `--notes-file PATH`; the
optional `--done-max-entries COUNT` defaults to 200. It retains the existing
note-only bridge behavior.

The taskbar uses the session-only form to open the desktop review for the
registered session. The explicit form also accepts a note ID and notes file
for the existing confirmed completion bridge.

```bash
pa help mark-in-progress-done
pa mark-in-progress-done --close-session SESSION_ID
pa mark-in-progress-done --id NOTE_ID --notes-file /path/to/notes.json --close-session SESSION_ID
```

The session-only form resolves the note from the selected ACC registry entry
and prints `{"review_requested": true, "note_id": "..."}` once the request is
sent. It needs the running Keyboard Workflows interceptor. Finish in the
review UI to create the private backup, move the task to Done, and close its
registered session. The explicit bridge checks both note operands against the
same registry ownership before completing and reports `{"moved": true,
"note_id": "..."}` on success. Partially supplied note operands are rejected.
Backups are stored under the local Keyboard Workflows state directory.


`pa ap` controls automatic pushing of commits in the configured private notes
repository. It changes synchronization settings, without editing notes:

```bash
pa ap                # show the configured enabled/disabled state
pa ap on             # enable automatic notes pushes
pa ap off            # disable automatic notes pushes
pa env NOTES_GIT     # show the configuration-path environment variable
```

The setting tokens are case-insensitive: `on`, `enable`, `true`, `1`, and `yes`
enable it; `off`, `disable`, `false`, `0`, and `no` disable it. Unknown tokens
and extra operands are rejected. The running synchronizer re-reads the setting
before pushing; an open notes list refreshes its display in about one second.
Enabling does not immediately push a backlog: the next normal notes commit or
sync push opportunity uses the updated setting.

`KBW_NOTES_GIT_CONFIG` selects the settings file, defaulting to
`~/.config/Linux Keyboard Workflows/notes-git.conf`. There is no separate environment
variable that switches auto-push on or off. For an explicit profile:

```bash
KBW_NOTES_GIT_CONFIG="$HOME/.config/Linux Keyboard Workflows/notes-git.conf" pa ap on
```

Effective automatic push requires valid Git-backed notes configuration,
`auto_commit=true` and `auto_push=true` in that file, plus a verified private
GitHub remote. `pa ap` reports the stored push flag; disabling auto-commit also
prevents automatic pushing even if that flag remains true.

When effective auto-push is disabled, the notes completion footer displays a
red `AUTO-PUSH OFF` badge to the left of the unpushed-commit status. It replaces
existing leading blank cells so counters, total progress, project rows, and
the activity graph keep their positions. The badge disappears when auto-push
is enabled. It is omitted if the measured header has insufficient left padding
or there is no completion header, rather than shifting existing elements.

`pa fast-archive` creates a timestamped 7z archive of the current working
directory in its parent. `pa fast-archive-noworktrees` does the same while
omitting the `.worktrees` directory and its contents; the `§zw` hotkey runs
this command. `pa fast-archive-test` checks the latest archive created for the
current working directory.

Press `§zp` in a terminal or run `pa fast-archive-partial` in the directory
you want to back up. It uses the same timestamped 7z format and parent
directory as `§za`. The first run backs up the entire directory. Each
successfully created archive advances the source directory’s timestamp under
`${XDG_CACHE_HOME:-~/.cache}/Linux Keyboard Workflows/zip-partial/`.

Later runs include changed files at the source root and the full contents of
any changed immediate subfolder. Each folder directly inside `.workspaces`
or `.worktrees` is checked independently, including changes to files deeper
inside it. Unchanged folders are skipped. If nothing changed, the command
creates no archive. An incomplete archive leaves the previous timestamp in place.

Keep the full backup and subsequent partial archives together. A partial
archive contains the current contents of the folders it includes. It carries
no record of an entire source folder or workspace that was removed. The
command requires `7z` and a writable parent directory that supports hard
links. Its own cache files are excluded if the cache is inside the source.

Use `pa ls` to list all available hotkeys and their descriptions:
```bash
pa ls
```

The repository installer installs `pa` into the target user's command path.
For development without installation, use `uv run pa ls`.

Use `pa sc` (Linux Keyboard Workflows shortcut) from a project directory to print its
configured change-directory shortcut. It selects the deepest matching directory
binding, so a project-specific shortcut such as `kwad` wins over a general
`~/projects` binding:
```bash
cd ~/projects/webar-demo
pa sc                  # prints: kwad
shortcut=$(pa sc)      # also works in command substitutions
```
The repository installer includes this command because it installs the `pa`
console entry point from the editable Linux Keyboard Workflows package. If no
configured directory binding matches, `pa sc` exits with status 1 and explains
which directory was not found.

Use `pa env` to list every environment variable Linux Keyboard Workflows reads,
grouped by purpose (paths and state, runtime behavior, launch environment,
tmux service, installer, OpenRouter, and external tools):
```bash
pa env               # full reference
pa env tmux          # only variables whose name contains "tmux"
pa env --json        # machine-readable output for scripts
```

The reference lives in `src/env_reference.py` and is drift-guarded by
`tests/test_env_reference.py`: a new `KBW_*` variable, or any
variable read from `os.environ`, fails the test suite until it is documented.

Fresh terminal agent launches from Agent Command Center use two machine-readable
CLI bridges so `ca`, `oa`, `na`, `cca`, `cla`, `ga`, `qa`, and `oca` prompts
appear in `in_progress_notes` with their original text, project tag, harness,
model, and reasoning effort. Resume and commit-only launcher variants do not
create duplicate notes. The exact `commit` completion path moves a linked note
to `done_notes`.

If a terminal launch fails or its session closes, the Notes monitor can return
the prompt to Todo. It checks the note ID against a fresh ACC snapshot and live
tmux sessions for at least two minutes. Incomplete readings interrupt the check.
A saved session that has not yet been seen live stays available for restoration.

Only new `pa add-in-progress` rows participate. A collection move clears the
launch marker. Manual, benched, transferred and watched tasks stay in place.
Before recovery, Notes backs up the document under
`$XDG_STATE_HOME/phrase-automation/note-backups` (normally in `~/.local/state`).
Recovery preserves the task ID and does not complete the task or close a window.

Notes-menu launches pass the existing In Progress note ID to ACC. The new
terminal drops inherited agent ownership markers so ACC keeps that link instead
of registering a second note. Focused-window `F4` moves only the linked ID to
Done; it does not infer that a separate note with matching text is also done.
For older duplicates, confirm the completed ID in the logs and Done list before
removing the unlinked In Progress copy.

```bash
pa add-in-progress \
  --text "Run the migration script" \
  --harness ca \
  --project-path "$PWD" \
  --model gpt-6.1-terra \
  --effort high
```

The command prints one JSON linkage object on stdout. Diagnostics stay in
`.log/phrase_automation.log`; all note writes are serialized across the running
app and terminal bridge processes.

Use `pa audit-agent-tasks` (alias `ata`) to check that every AI task summary
belongs to exactly one note. The summary is the ACC-published window title
(`summary - project - worktree`), and the overlay reads the worktree straight
out of it, so the same summary on two notes advertises the wrong worktree on
one of them:
```bash
pa audit-agent-tasks         # report only; never writes
pa audit-agent-tasks --fix   # keep one owner, clear the copies
pa ata --json                # machine-readable report
```
The owner is the note whose own text matches the title's words, with the most
recently created note breaking ties. The store refuses a second owner on write
and the app repairs legacy documents at startup, so this command is a manual
check rather than routine maintenance.

### Configuration

Hotkeys are defined in `default.json` at the repository root. Shipped project
shortcuts use `~/projects`. Before typing a directory command, the app expands
`~` or `~/` to your home directory, so the shortcut can type the full path on
layouts where typing a literal tilde requires extra modifiers. A custom projects
layout can use its own paths in the bindings.
To retire a
repository from directory shortcuts, add `"excluded_project_paths": ["pxpipe"]`
at the top level. Relative paths resolve against the projects root; absolute
paths are also accepted. The list must contain nonblank strings. Exclusions
remove both explicit directory bindings and automatically generated bindings,
so keeping a retired repository on disk does not recreate its shortcut. Reload
the app after changing this configuration.

Shared ACC/Linux Keyboard Workflows project tracking is separate: retire the project
in ACC metadata as well, retaining its removal tombstone so a legacy notes
catalog cannot reintroduce it. Removing that tracking entry does not require
deleting the repository or editing historical task contents.

Example hotkey configuration:

```json
{
  "section_keycodes": ["KEY_GRAVE"],
  "section_chars": ["`", "§", "±", "~"],
  "default_sound": "sounds/command.mp3",
  "bindings": [
    {
      "sequence": "ki",
      "description": "Open a kitty terminal running a command",
      "action": "command_overlay",
      "script": "scripts/kitty_single_launcher.py",
      "overlay_color": "rgba(255, 111, 60, 0.88)",
      "sound": "sounds/kitten.mp3"
    },
    {
      "sequence": "w",
      "description": "Work directory",
      "action": "change_directory",
      "path": "~/projects"
    },
    {
      "sequence": "cpa",
      "description": "Linux Keyboard Workflows project",
      "action": "change_directory",
      "path": "~/projects/linux_keyboard_workflows"
    },
    {
      "sequence": "tn",
      "description": "Transform clipboard name",
      "action": "transform_clipboard_name"
    },
    {
      "sequence": "pam",
      "description": "Linux Keyboard Workflows monitor",
      "action": "type_command",
      "command": "tmux attach -t phrase_automation",
      "append_enter": true
    },
    {
      "sequence": "par",
      "description": "Restart Linux Keyboard Workflows service",
      "action": "type_command",
      "command": "systemctl --user restart phrase-automation-tmux.service",
      "append_enter": true
    }
  ]
}
```

Operate the running session:

```bash
# Attach to the app session.
tmux attach -t phrase_automation

# Move between tmux windows.
# Press Ctrl-b, then n for next window, or Ctrl-b, then w to pick from a list.

# Detach from tmux while leaving the app running.
# Press Ctrl-b, then d.

# Restart the app and update from git when the checkout is clean.
systemctl --user restart phrase-automation-tmux.service

# Check whether the supervisor is active.
systemctl --user status phrase-automation-tmux.service

# Stop the app and kill the tmux session.
systemctl --user stop phrase-automation-tmux.service

# Start it again.
systemctl --user start phrase-automation-tmux.service
```

While `pa` or `uv run python main.py` is forwarding input, terminal diagnostics
are best effort. A full terminal can drop output so the keyboard stays responsive.
If Linux cannot reopen the terminal for nonblocking writes, the service silences
that stream. The watchdog still records stalls in `.log/phrase_automation.log`.
CLI subcommands retain their normal output.

The `app` background pane keeps 2,000 lines in tmux and archives received
console output in private compressed files under `.log/scrollback/app/` in the
live service checkout. The installed recorder manages archive retention.
A background reload snapshots existing scrollback, so the snapshot and live
recording can overlap. Agent conversation panes and the maintenance shell
keep their existing history settings.

```sh
# Browse retained background diagnostics with unlimited scrolling on disk.
gzip -cd ~/projects/linux_keyboard_workflows/.log/scrollback/app/*.gz | less -R
```

`src/install_tmux_autostart.sh` installs `tmux-background-output` from the shared
`linux_installation_scripts_functions` framework. The supervisor uses its
`start --target SESSION:WINDOW --archive-dir DIR [--cwd DIR] -- COMMAND...`
interface for app starts and reloads; the helper's `record --file FILE` command
records raw tmux output. The live dashboard continues displaying normally.
For an app-only reload, use the live checkout and preserve its old output:

An implementation request authorizes this routine reload and the app's
configured startup pull, session seeding, and normal notes flush. Agents should
complete delivery without asking for separate notes-edit approval for these
lifecycle operations. Direct edits, migrations, normalization, and repairs of
note contents still require an explicit user request; see [AGENTS.md](AGENTS.md).

```sh
LIVE="$HOME/projects/linux_keyboard_workflows"
printf -v APP_COMMAND 'KBW_PROJECT_DIR=%q exec bash %q' \
  "$LIVE" "$LIVE/src/phrase_automation_tmux_runner.sh"
~/.local/bin/tmux-background-output start --target phrase_automation:app \
  --archive-dir "$LIVE/.log/scrollback/app" --cwd "$LIVE" -- bash -c "$APP_COMMAND"
```

The runner protects active edits: if the checkout has uncommitted changes, it skips `git pull` and starts the code already on disk. Git updates are also best-effort, so temporary DNS, network, or GitHub failures are logged in the app tmux pane and mirrored to `.log/phrase_automation_runner.log` without blocking startup. Supervisor decisions are mirrored to `.log/phrase_automation_supervisor.log`. Commit or stash edits before restarting when you want the restart to pull from GitHub.

The input permission step installs a udev rule for `/dev/uinput` and input event access, and applies immediate ACLs to the current `/dev/input/event*` nodes. If the app still only sees mouse devices or reports permission errors after running it, log out and back in once so the new group membership is applied, then restart the service.

When one physical keyboard exposes multiple Linux event nodes, only the top-ranked node is grabbed. This avoids duplicate forwarding paths that can suppress or repeat normal letters.

Primary keyboard interfaces such as `/input0` are ranked above secondary split-keyboard nodes, so the interceptor listens to the event stream that normally carries typing.

Backspace is always forwarded immediately and cancels any active hotkey capture, so deletion keeps working even after an incomplete prefix sequence.

The tmux runner waits for input devices to settle before it starts the interceptor. The default wait is 10 seconds and can be changed with `KBW_INPUT_SETTLE_SECONDS`; set it to `0` to skip the delay.

Git updates during tmux startup are best-effort. If the configured remote host is not resolvable yet during boot, the runner skips the update for that startup and starts the local checkout without printing a `git fetch` fatal error.

## Environment variables

All environment variables owned by this repository use the `KBW_` prefix
(formerly `PHRASE_AUTOMATION` and `PA` prefixed). `pa env` prints the same reference
from `src/env_reference.py`. Variables the installer persists into the user's
system — the `Environment=` lines of `~/.config/systemd/user/phrase-automation-tmux.service`
and the `~/.config/phrase-automation/env` file, both written by
`src/install_tmux_autostart.sh` — are first checked against the current
environment, `~/.bashrc` / `~/.profile` / `~/.zshrc`, `/etc/environment`,
`systemctl --user show-environment`, and the existing env/unit files; when a
variable already exists there, the installer prints a
`Notice: <VAR> already exists in <where> ...` line before overwriting it.

### Paths and State

| Variable | Meaning (default) | Read / written where |
| --- | --- | --- |
| `KBW_PROJECT_DIR` | repository checkout the running process treats as its project root (debug log directory, notes/command files; default: current directory) | `install.sh`, `src/app.py`, `src/env_reference.py` |
| `KBW_CONFIG_DIR` | configuration directory holding key-logging.conf and friends (default: $XDG_CONFIG_HOME/phrase-automation, i.e. ~/.config/phrase-automation) | `src/app.py`, `src/env_reference.py`, `src/notes/dupecheck_settings.py` |
| `KBW_STATE_DIR` | state/cache root for the OpenRouter response cache (default: the repository's .cache directory) | `src/env_reference.py`, `src/openrouter_client.py` |
| `KBW_COMPONENTS_FILE` | installer-managed feature-flag document listing enabled components (default: the packaged enabled_features path) | `src/env_reference.py`, `src/feature_flags.py` |
| `KBW_NOTES_FILE` | notes JSON document used by the compose editor and the notes CLI (default: notes.json in the project root) | `src/agent_monitor/tracker_state.py`, `src/env_reference.py`, `src/hotkey/notes_mode_constants.py` |
| `KBW_NOTES_HISTORY_FILE` | plain-text log of already-used notes (default: used_notes.txt in the project root) | `src/env_reference.py`, `src/interceptor_builder_build2.py` |
| `KBW_NOTES_SESSION_FILE` | per-session working copy of the notes document; set by the launcher so a session edits its own snapshot instead of the shared store | `src/env_reference.py`, `src/notes/session_working_copy.py` |
| `KBW_NOTES_GIT_CONFIG` | notes-git.conf path controlling notes commit/auto-pull/auto-push behavior (default: ~/.config/phrase-automation/notes-git.conf; see `pa ap`) | `src/env_reference.py`, `src/notes/git_sync.py` |
| `KBW_SAVED_COMMANDS_FILE` | saved-command store for the command palette (default: saved_commands.json in the project root) | `src/env_reference.py`, `src/interceptor_builder_build.py` |
| `KBW_COMMAND_USAGE_FILE` | usage counters that order the command list (default: command_usage.json in the project root) | `src/env_reference.py`, `src/interceptor_builder_build.py` |
| `KBW_MODEL_CATALOG` | model catalog JSON backing the model picker (default: the packaged catalog) | `src/env_reference.py`, `src/hotkey/model_catalog.py` |
| `KBW_DISPATCH_SKILLS_DIR` | directory scanned for dispatch skills offered when launching an agent (default: the packaged dispatch-skills directory) | `src/env_reference.py`, `src/notes/dispatch_skills.py` |
| `KBW_DEADLINE_CONFIG` | deadline-notification config path; unset uses the built-in defaults | `src/env_reference.py`, `src/interceptor_builder_build.py` |
| `KBW_AUTOSHUTDOWN_CONFIG` | auto-shutdown config path (default: ~/.config/phrase-automation/auto-shutdown.json) | `src/agent_monitor/auto_shutdown.py`, `src/env_reference.py` |

### Runtime Behavior

| Variable | Meaning (default) | Read / written where |
| --- | --- | --- |
| `KBW_DEBUG` | set to 1 to enable debug logging to .log/phrase_automation.log and the console | `src/app.py`, `src/env_reference.py` |
| `KBW_KEYSTROKE_LOGGING` | developer override for sensitive key-event logging (1/true/yes/on); unset falls back to the installer-managed key-logging.conf and fails closed | `src/app.py`, `src/env_reference.py` |
| `KBW_PRIMARY_MONITOR` | monitor number (1-6) treated as the main monitor when a project has no monitor of its own; unset auto-detects the desktop's primary monitor | `src/env_reference.py`, `src/notes/primary_monitor.py` |
| `KBW_REVIEW_MONITOR` | code-review overlay monitor: 'vertical' (default) uses the tallest portrait display when available and otherwise primary. Set 'primary' to force primary. Choose at install time or in ~/.config/phrase-automation/env. An explicit process variable overrides the saved value. | `install.sh`, `src/code_review/review_monitor.py`, `src/env_reference.py` |
| `KBW_LIST_ROWS` | number of visible rows in the notes/command list (minimum 1; default: auto-sized) | `src/env_reference.py`, `src/hotkey/notes_mode_constants.py` |
| `KBW_COMPLETION_MAX_CHARS` | character budget for a single completion hint line (minimum 40) | `src/env_reference.py`, `src/hotkey/notes_mode_hints.py` |
| `KBW_CLIPBOARD` | clipboard contents injected instead of reading the real clipboard (test and headless override) | `src/env_reference.py`, `src/output/read_strategies/env.py` |
| `KBW_DISABLE_OVERLAY` | set to disable the GTK overlay window (headless, tests, or bare X sessions) | `src/env_reference.py`, `src/overlay/overlay_controller.py`, `src/phrase_automation_tmux_runner.sh` |
| `KBW_OVERLAY_DEBUG` | set to 1 before runner startup to log overlay subprocess diagnostics to a private file bounded at 5 MiB | `src/env_reference.py`, `src/overlay/overlay_controller.py`, `src/overlay/overlay_helper.py` |
| `KBW_OVERLAY_PYTHON` | interpreter used to run the overlay subprocess (default: /usr/bin/python3, then python3 from PATH) | `src/env_reference.py`, `src/overlay/overlay_controller.py` |

### Launch Environment (Set On Launched Terminals/Agents)

| Variable | Meaning (default) | Read / written where |
| --- | --- | --- |
| `KBW_WORKSPACE` | workspace number a launched terminal is placed on (1-10) | `src/env_reference.py`, `src/notes/workspace_runtime_constants.py` |
| `KBW_MONITOR` | monitor index a launched terminal is placed on | `src/env_reference.py`, `src/notes/workspace_runtime_constants.py` |
| `KBW_TILE` | tile mode applied to a launched terminal window | `src/env_reference.py`, `src/notes/workspace_runtime_constants.py` |
| `KBW_WINDOW_TITLE` | window title stamped on a launched terminal so it can be found again | `src/env_reference.py`, `src/notes/workspace_runtime_constants.py` |
| `KBW_IN_PROGRESS_NOTE_ID` | stable id of the in-progress note a launched agent belongs to; read back from the agent's launch environment to link notes to running sessions; sessions saved under the older `PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID` and `PHRASE_AUTOMATION_NOTES_FILE` names still link | `src/agent_monitor/tracker_state.py`, `src/code_review/sessions.py`, `src/env_reference.py` |
| `KBW_ACTIVE_WORKTREE` | worktree path recorded in the tmux session environment and reused as the launch directory for terminal-launched prompts | `src/env_reference.py`, `src/notes/in_progress_cli_resolve.py`, `src/phrase_automation_tmux_supervisor.sh` |
| `ACC_FEATURE_KEY` | shared feature key read from an agent's launch environment to group its session with the tracked feature (set by the agent command center) | `src/agent_monitor/mapper_registry.py`, `src/agent_monitor/runner_sessions.py`, `src/agent_monitor/tmux_activity.py` |

### Tmux Service

| Variable | Meaning (default) | Read / written where |
| --- | --- | --- |
| `KBW_TMUX_SESSION` | tmux session hosting the interceptor (default phrase_automation) | `src/env_reference.py`, `src/install_tmux_autostart.sh`, `src/notes/in_progress_cli_resolve.py` |
| `KBW_TMUX_APP_WINDOW` | tmux window running the interceptor process (default app) | `src/env_reference.py`, `src/phrase_automation_tmux_supervisor.sh` |
| `KBW_TMUX_SHELL_WINDOW` | tmux window kept as a free shell (default shell) | `src/env_reference.py`, `src/phrase_automation_tmux_supervisor.sh` |
| `KBW_TMUX_CHECK_SECONDS` | supervisor poll interval in seconds (default 5) | `src/env_reference.py`, `src/phrase_automation_tmux_supervisor.sh` |
| `KBW_RESTART_SECONDS` | delay before the runner restarts a crashed interceptor (default 15) | `src/env_reference.py`, `src/phrase_automation_tmux_runner.sh` |
| `KBW_INPUT_SETTLE_SECONDS` | delay letting input devices settle before the interceptor starts (default 10) | `src/env_reference.py`, `src/phrase_automation_tmux_runner.sh` |

### Installer (Install.Sh)

| Variable | Meaning (default) | Read / written where |
| --- | --- | --- |
| `KBW_NOTES_MODE` | notes storage mode chosen non-interactively: git or local (default git) | `install.sh`, `src/env_reference.py` |
| `KBW_NOTES_REPO` | remote notes repository used when the notes mode is git | `install.sh`, `src/env_reference.py` |
| `KBW_CONFIRM_KEY_LOGGING` | set to 1 to accept the keystroke-logging component in an unattended install | `install.sh`, `src/env_reference.py` |
| `KBW_NOTIFICATION_RGB` | notification color passed to the installer as --rgb | `install.sh`, `src/env_reference.py` |
| `KBW_NOTIFICATION_CORNER` | notification corner passed to the installer as --corner | `install.sh`, `src/env_reference.py` |
| `KBW_KEY_LOGGING_EXPLICIT_SELECTION` | set to 1 when the key-logging component was explicitly selected, so an unattended run does not prompt again (default 0) | `install.sh`, `src/env_reference.py` |

### Additional owned variables

| Variable | Meaning (default) | Read / written where |
| --- | --- | --- |
| `KBW_STARTUP_RESTORE` | set to 1 on a launched agent's environment to mark a startup-restore launch (read by the agent command center launcher) | `src/notes/session_startup.py` |
| `KBW_OPENROUTER_SOURCE_ENV` | source .env file the installer copies OPENROUTER_API_KEY from (default: the agent command center checkout's .env) | `install.sh` |

Stack-owned `ACC_*` variables referenced here (owned by
`linux_agent_command_center`) were renamed per the cross-repo rule
`(the `AGENT_COMMAND_CENTER` and `CODEX_AGENT` prefixed variables -> `ACC_*`; `ACC_WORKFLOW_FILE`
already had the prefix and is unchanged): `ACC_DIR`, `ACC_STATE_DIR`,
`ACC_LOG_DIR`, `ACC_TRACKER_STATE_DIR`, `ACC_FEATURE_KEY`, `ACC_LABEL`,
`ACC_RUN_ID`, `ACC_SESSION_RUN`, `ACC_RAW_LAUNCH`, `ACC_WORKFLOW_FILE`.

## Todo

- Add text output for specific prompt files.

## MT Stack membership

[MT Stack](https://github.com/mikaeltorni/mt_stack) lists this repository in its [public installer manifest](https://github.com/mikaeltorni/mt_stack/blob/master/repositories.json). You can select it from the hub or run its component installer from this checkout.

## Component selection

Run this repository's `install.sh` directly for an interactive component menu. MT Stack also passes component selections to the same installer.

```bash
bash install.sh                 # interactive component selection (TTY), else defaults
bash install.sh --default       # install all default-on components, no prompts
bash install.sh --all           # install every component, no prompts
bash install.sh --select a,b    # install exactly these component ids
bash install.sh --list-components  # print: id<TAB>label<TAB>default
```

In the interactive menu, **space** toggles a component, `a`/`n` select all
or none, and **Enter** installs the selection. The core interceptor, `pa`
command, input-device permission setup, and tmux service are always installed
for any real install command; the menu controls only optional feature modules.
The selected optional feature ids are recorded in
`~/.config/Linux Keyboard Workflows/enabled_features`, and the running service uses
that file to hide deselected bindings while keeping core shortcuts available.

Optional components:

| Component id | Description | Default |
|---|---|---|
| `sequence_overlay` | Normal on-screen sequence suggestions (GTK/X11 overlay packages) | on |
| `sound_effects` | Binding sound playback (`ffmpeg`/`ffplay`) | on |
| `kitty_overlays` | `§ki` / `§km` / `§ks` kitty command overlays (`kitty` plus overlay packages) | on |
| `notes_overlay` | `§` + arrow-key notes plus `§` + Right worktree review (GTK, Git, Zenity; Grok Build/Cursor and Qwen integrations) | on |
| `deadline_notifications` | Due-note colored overlay with Ubuntu Yaru message chime | on |
| `git_notes` | Git-backed notes storage (private GitHub repo) | off |
| `notes_auto_commit` | Automatically commit notes changes (requires `git_notes`) | off |
| `notes_auto_push` | Automatically push notes commits (requires `git_notes`, `notes_auto_commit`) | on |
| `notes_auto_pull` | Automatically pull notes updates (requires `git_notes`) | on |
| `name_transformer` | `§tn` clipboard name transformer (`wl-clipboard`/`xclip`) | on |
| `api_commands` | `§ac` AI terminal-command generation via OpenRouter qwen Flash (also provisions the project-prompt `OPENROUTER_API_KEY`) | on |
| `devbuild` | `§d` loaded commit, branch, and worktree overlay | off |
| `key_logging` | Developer key-event diagnostics (records typed keys locally — security-sensitive) | off |

Normal diagnostics rotate automatically at 25 MiB and retain two backups
(75 MiB maximum across the active file and rotations). General
`KBW_DEBUG=1` diagnostics exclude per-input-event and repeated
browse-render traces; those high-volume, potentially sensitive details require
the explicit `key_logging` component below.

> [!WARNING]
> **Key-logging privacy notice**
>
> Linux Keyboard Workflows can log pressed key codes and typed hotkey/command sequence
> content to `.log/phrase_automation.log` and the managed local tmux output. This
> may capture passwords, commands, personal messages, or other sensitive text.
> Key logging is disabled by default,
> is intended only for short-lived developer debugging, and must not be enabled
> for normal use. The files remain local to this machine and are restricted to
> the current user, but local storage does not make sensitive content safe.
>
> Explicitly enable it with `bash install.sh --select key_logging`, and turn it
> off immediately after debugging with
> `bash install.sh --uninstall key_logging`. Both commands restart
> `phrase-automation-tmux.service` so the setting takes effect. Disabling future
> logging does not erase previously recorded content; remove the affected local
> log files separately if they are no longer needed.

The deadline-notification component has an installer configurator. Press
**R/G/B** to select a color channel, **↑/↓** to adjust it from 0–255, and **→**
to cycle top-left, top-right, bottom-right, and bottom-left on the primary
monitor. Press **Enter** to save. Unattended installs can set
`KBW_NOTIFICATION_RGB=R,G,B` and
`KBW_NOTIFICATION_CORNER=<corner>`; otherwise idempotent reruns
preserve the existing configuration.

## Detect, reconfigure, and uninstall

This installer tracks what it has installed and can re-apply or remove it, so you
can refresh configuration after a repo update or cleanly back a feature out.

```bash
bash install.sh --detect            # show each component as installed|absent
bash install.sh --reconfigure a,b   # re-apply (idempotent) these component ids
bash install.sh --uninstall a,b     # uninstall these component ids
```

In the interactive menu (run `bash install.sh` on a terminal, or via the master
installer), already-installed components show a green `✓`. Select one with
**space** to **reconfigure** it (`~`), press **`u`** to mark it for **uninstall**
(`✗`), or press **`r`** to reconfigure every installed component at once. Detection
uses a live check where deterministic and otherwise an install receipt under
`${XDG_STATE_HOME:-~/.local/state}/isc/receipts/`; a component without a reversal
step simply clears that receipt on uninstall.

## Disclaimer

This software is provided under the MIT License on an **“as is”** basis, without warranties of any kind. To the maximum extent permitted by applicable law, the authors and copyright holders shall not be liable for any claims, damages, losses, or other liability arising from the use of this software.

You are solely responsible for determining whether this software is suitable, safe, lawful, and appropriate for your intended use. Unless explicitly stated otherwise, this project is general-purpose software and is not designed, tested, certified, or approved for safety-critical, medical, automotive, aviation, industrial-control, life-support, cybersecurity-critical, financial-critical, or other high-risk use cases.

The authors and copyright holders make no guarantees regarding security, reliability, availability, correctness, compliance, non-infringement, or fitness for any particular purpose.

This notice is intended to clarify the nature of the project and does not impose additional restrictions beyond the MIT License.

Ctrl+Shift+R reopens and places in-progress agent terminals in the background,
keeping the active workspace. Automatic monitor/half-screen placement targets
each window directly through MonitorWindowHotkeys `PerformWindowAction`; it
never activates the target as a fallback. After placement, each destination
workspace and monitor gets one Super+T application grid through the automatic
window tiler's background D-Bus method, grouped by where each window actually
lives (including windows moved to another monitor by hand). Newly opened Notes terminals also
grid with their application peers after placement, including when no project
workspace is configured. Opening a single session remains interactive.

ACC provider blocks appear as `RATE` in the Notes agent badge. Ordinary stops
retain `STOPPED`; the ACC reset timer releases an expired idle wait to `DONE`.
The RATE badge uses a distinct pink (`#f472b6`) color.

### Shared default workspace

Unassigned project agent windows use workspace **6** by default. The Projects
menu shows `W6 (default)` for inherited assignments. `acc dws N` changes the
persistent fallback; `acc dws` shows it. `ACC_DEFAULT_WORKSPACE=N` overrides
the fallback for a process. Explicit project assignments remain authoritative,
and monitor/tile placement follows the effective workspace. ACC stores these
settings in `~/.config/agent-command-center/projects.json` (`ACC_PROJECTS_FILE`
can select another file). Phrase reads the installed ACC backend, with a sibling
checkout fallback; `ACC_PROJECTS_BACKEND` can select a backend file for development.

`acc ws N` assigns the registered repository containing the terminal's current
directory to a workspace, and `acc ws --clear` restores inheritance. The existing
Projects menu uses the same shared assignment. Reads and terminal assignments
leave the notes document untouched; existing menu edits retain their notes
compatibility metadata.

### Shared project management

`acc projects list` (or `acc projects`) lists project metadata as JSON.
`acc projects add [path]` registers an existing Git repository, defaulting to
the terminal's current directory; `--name`, `--label`, and `--color R,G,B`
set its display metadata. Repeating an add keeps the existing stable id.
The Projects menu retains its add, edit, reorder, merge, delete, and workspace
controls while sharing ACC's independent catalog. Open it with **P** from the
Notes list. **Alt+↑ / Alt+↓** moves the highlighted project one row.
**Ctrl+Alt+↑** moves it to the top, and **Ctrl+Alt+↓** moves it to the bottom.
The highlight follows the project, and quick-assign slots follow the new order.

Existing project ids, note links, colors, order, and extra metadata are
preserved when the first project edit adopts the catalog. ACC commands and read-only menu operations leave note
contents untouched. Unrelated exported notes documents keep their own catalogs.

## Installer lifecycle

Run these commands from this checkout. The component IDs printed by discovery
are the same IDs used by the terminal menu and programmatic actions.

| Command | Behavior |
| --- | --- |
| `bash install.sh` | Open component selection on a terminal; use the default/config selection otherwise. |
| `bash install.sh --help` | Show accepted options (`-h` is equivalent). |
| `bash install.sh --list-components` | Print component IDs, labels and defaults. |
| `bash install.sh --default` | Apply default-on components. |
| `bash install.sh --all` | Apply every component. |
| `bash install.sh --select ID,...` | Apply exactly the named components. |
| `bash install.sh --reconfigure ID,...` | Reapply those components through the same install operations. |
| `bash install.sh --uninstall ID,...` | Run the selected removal operations. |
| `bash install.sh --detect` | Print `ID<TAB>installed` or `ID<TAB>absent`. |
| `bash install.sh --export-selection` | Print selection JSON without applying it. |

The shared interface also accepts `--config NAME` (an installation JSON name
or path) and `--auth` (explicit permission for authenticated component actions).
`--config=NAME`, `--select=ID,...`, `--reconfigure=ID,...`,
`--uninstall=ID,...` and `--configure-component=ID` are equivalent forms.
Advanced discovery is available through `--list-configurable-components`,
`--list-select-configure-components` and `--list-component-config-values`;
`--configure-component ID` opens an available nested screen. Atomic owners
return empty advanced listings and reject unavailable nested configuration.

Explicit `--select ""` selects no optional components; a defined mandatory core
or installation preflight still runs. `--uninstall ""` is a no-op. Unknown or
duplicate IDs, missing operands and conflicting modes reject before component
installation/removal. Help, discovery, detection and export perform no installation.
Cancelling the component menu performs no install/removal. Configuration screens
may save their own settings when explicitly accepted.

The shared terminal screen uses arrows to move, Space to toggle, Enter to
apply and `q`/Escape to cancel; installed components support `u` for removal.
A right-arrow detail action appears where the owner provides configuration.
Removal-only selections skip core installation.

The licensed `.installer-support/` package is generated by
`linux_installation_scripts_functions`; `manifest.json` records provenance and
SHA-256 hashes, and `LICENSE.md` retains the MIT grant. It is a shared library
subset, not an application checkout. The default bootstrap requires no private
download or sibling repository. Explicit `ISC_COMPONENT_LIB_DIR` /
`ISC_FUNCTIONS_DIR` overrides remain available for development and the old setup
chain. Regenerate support from its owner rather than editing copies. Bash and
Python 3 are needed for this library; project build/runtime requirements above
still apply.

The [MIT license](LICENSE.md) grants reuse; the separate
[disclaimer](DISCLAIMER.md) adds no permission restrictions. Input permissions,
private notes storage and optional account integrations retain their documented
requirements. Naming `key_logging` explicitly in `--select`/`--reconfigure`
retains explicit selection consent; broad selections retain confirmation.

For example, inspect IDs first, then use the same ID with either interface:

```bash
bash install.sh --list-components
bash install.sh --select sequence_overlay
bash install.sh --detect
bash install.sh --uninstall sequence_overlay
```

## Frequently asked questions

### What does Linux Keyboard Workflows do?

It provides keyboard shortcuts for text expansion, saved commands, notes,
and Git worktree review. See the [hotkey reference](#hotkeys) for bindings.

### What does it require before installation?

It needs Linux, Python 3.13 or newer, and Agent Command Center's worktree-lag
API. The [installation guide](#install) covers both MT Stack and direct setup.

### Can I inspect the installer without applying changes?

Yes. Run `bash install.sh --list-components` from the checkout to see the
selectable features and their defaults.

### Which command opens the keyboard workflows tools?

After installation, run `pa help` to see the supported commands.
Existing `pa` commands keep their name.

### How do I enable or remove an optional feature?

Use the IDs from the installer catalog. The [installer lifecycle guide](#installer-lifecycle)
shows selection, reconfiguration, and uninstall commands.

## License

[MIT License](LICENSE.md) and [disclaimer](DISCLAIMER.md).
