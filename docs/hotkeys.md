# Linux keyboard shortcuts and command overlays

[Back to the README](../README.md)

Every `§` shortcut, the overlay that shows what you have typed, and the commands you can save and reuse.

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
- `§ctws` — Open the Linux Task Workspaces project (`~/projects/linux_task_workspaces`).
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

Timing and the commands are optional overrides in `~/.config/phrase-automation/auto-shutdown.json` (path override: `KBW_AUTOSHUTDOWN_CONFIG`). No config file is needed — the hotkey works out of the box:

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

## Kitty Command Overlays (`§ki` / `§km` / `§ks`)

Bindings with `"action": "command_overlay"` open a second, colored overlay after the sequence matches and the binding's sound plays (`kitten.mp3` for `§ki`, `§km`, and `§ks`). Type a free-form command into the colored overlay — printable editing keys are swallowed unless a desktop-owned modifier chord takes priority, Backspace edits, Esc (or Enter on an empty buffer) cancels — and press Enter to submit. Shift works while typing, so layout-aware shifted symbols (`&`, `(`, `=`, `?`, uppercase letters, …) and chained commands like `cd projects && ls` are supported. The command is handed to the binding's `"script"`:

Shift press/release is forwarded without changing the buffer. Shift-first and Super-first desktop chords leave the overlay and its existing text unchanged.

- `dist/kitty-single-launcher` (`§ki`, warm orange `rgba(255, 111, 60, 0.88)`) opens one kitty terminal in the active window's working directory and runs the command, then drops into an interactive shell (`; exec bash`) so the output stays visible and the terminal — including § hotkeys — remains fully usable.
- `dist/kitty-multi-launcher` (`§km`, turquoise `rgba(0, 184, 169, 0.88)`) opens one kitty terminal per non-hidden subfolder of the active window's working directory, running the command in each. Every mapped window is moved onto the X11 primary monitor before it is tiled, so GNOME's overflow placement cannot send later windows to another display. With `projects/project1..project4`, typing `ls` opens four terminals listing each project. For commands listed in the binding's user-editable `skip_clean_git_for_commands` array (the default commit aliases are `cac`, `ccc`, `clac`, and `qac`), repositories with no staged, unstaged, or untracked changes are removed before any Kitty windows open. Add ` -- project_name` or the compact form ` --project_name` to omit a folder; list several names with spaces. For example, `§cca --phrase_automation` expands `§cca` normally, runs that command in every other project, and does not pass the exclusion token to the shell. This works with every configured command variable, including `§ca`; regular command flags are preserved unless they exactly match a project folder. Without subfolders it falls back to a single terminal.
- `dist/kitty-split-launcher` (`§ks`, purple `rgba(138, 75, 255, 0.9)`) uses the same `~/projects` default fan-out as `§km`, but prefixes the first sorted half of project commands with `cca` and the second half with `ca`. With `projects/project1..project4`, typing `-l -c scan the structure of the project` runs `cca -l -c scan the structure of the project` in `project1` and `project2`, then `ca -l -c scan the structure of the project` in `project3` and `project4`.

Overlay commands can embed other § sequences as variables: typing `§cat ls` expands `§cat` to that binding's payload (`cd ~/projects/linux_automatic_window_tiling`) and inserts `&&` before `ls` before the command is handed to the launcher, so you can hop into any project and run something there in one go. Explicit separators still work, so `§cat && ls` produces the same command. `change_directory` bindings expand to `cd <path>`, `type_command` bindings to their command; unknown or partial tokens are left as typed. The trigger prefix is configurable via the top-level `"command_variable_prefix"` key (default `§`).

A binding can pin its working directory with `"base_dir"` (the default config uses `$HOME/projects` for `§ki`, `§km`, and `§ks`, so the actual user home is resolved at runtime instead of being hardcoded); it is passed to the launcher as `--cwd`. Without `base_dir`, the target directory resolves in order: `--cwd` argument → `KBW_KITTY_CWD` env var → the focused X11 window's shell cwd (read from X11 and `/proc`) → `$HOME`. Launchers log to `.log/command_overlay.log`, and the launcher scripts support `--dry-run` to print the launch plans as JSON:

```bash
dist/kitty-multi-launcher --command ls --cwd ~/projects --dry-run
```

## AI Command Generation (`§ac`)

Bindings with `"action": "api_command"` open a second, darkened-green overlay after the sequence matches and the binding's sound plays (`sounds/command.mp3`). Type a natural-language prompt into the overlay — printable editing keys are swallowed unless a desktop-owned modifier chord takes priority, Backspace edits, Esc (or Enter on an empty buffer) cancels — and press Enter to submit. The prompt is sent to the OpenRouter `qwen/qwen3.7-flash` model, which returns shell command(s); those are pasted verbatim into the focused terminal (no Enter is appended, so you can review before running). A small corner toast reports progress (`§ac: generating…`, `§ac: pasted`, or an error such as `§ac: no OPENROUTER_API_KEY`).

Shift press/release is forwarded without changing the buffer. Shift-first and Super-first desktop chords leave the overlay and its existing text unchanged.

The OpenRouter call runs on a background worker thread; the hotkey interceptor never blocks, so keyboard and pointer input stay live while the model responds. The result is applied on the interceptor loop, keeping all synthetic keystrokes input-safe.

This feature is an optional component (`api_commands`). It requires an `OPENROUTER_API_KEY`, read from the environment or the repository-root `.env` (the installer copies it from `linux_agent_command_center/.env`); the Notes project-system-prompt action reuses the same credential. Requests and results are cached for six hours keyed by prompt + model (set `OPENROUTER_API_COMMAND_CACHE_TTL=0` to disable). Model and timeout are tunable with `OPENROUTER_API_COMMAND_MODEL` and `OPENROUTER_API_COMMAND_TIMEOUT`. Generated commands are parsed from fenced `bash` blocks, raw lines, backslash continuations, and trailing comments; empty or unsafe responses produce no paste.

## Sequence Overlay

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

## Saved terminal commands 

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
(see [Worktree Code Review](code-review.md)). When no display or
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
