# Configure Linux Keyboard Workflows

[Back to the README](../README.md)

Environment variables, `default.json`, and the background service.

## Environment variables

All environment variables owned by this repository use the `KBW_` prefix
. `pa env` prints the same reference
from `rust/src/settings/environment.json`. Variables the installer persists into the user's
system — the `Environment=` lines of `~/.config/systemd/user/phrase-automation-tmux.service`
and the `~/.config/phrase-automation/env` file, both written by
`src/install_tmux_autostart.sh` — are first checked against the current
environment, `~/.bashrc` / `~/.profile` / `~/.zshrc`, `/etc/environment`,
`systemctl --user show-environment`, and the existing env/unit files; when a
variable already exists there, the installer prints a
`Notice: <VAR> already exists in <where> ...` line before overwriting it.

### Where to set a variable

| Kind of setting | Where to put it |
| --- | --- |
| API keys and tokens (`OPENROUTER_*`, `TRELLO_*`) | `.env` in the checkout. Copy `.env.example` to start. Never commit it. |
| Anything the background service reads | `~/.config/phrase-automation/env`, one `NAME=value` per line, without `export` |
| Installer settings | In front of the command, such as `KBW_REVIEW_MONITOR=primary bash install.sh`. With `sudo`, put them after `sudo`. |

Restart the service after changing either file: `systemctl --user restart phrase-automation-tmux`. The service does not read `~/.bashrc`.

The service file sets `KBW_PROJECT_DIR` and `KBW_TMUX_SESSION`. Launched terminals get the [launch environment](#launch-environment-set-on-launched-terminalsagents) from the program, so you do not normally set those yourself.

### Settings files

These files are in `~/.config/phrase-automation` unless a variable below moves them:

| File | What it holds |
| --- | --- |
| `env` | Variables for the background service |
| `enabled_features` | Installed optional components. Written by the installer; do not edit it. |
| `notes-git.conf` | Notes storage and automatic commit, push and pull. Change it with the installer or [`pa ap`](cli.md#automatic-note-pushes). |
| `deadline-notifications.json` | `rgb` colour (default `[220, 70, 50]`), `corner` (default `top-center`) and `poll_seconds` (default `15`) |
| `auto-shutdown.json` | Optional [auto-shutdown timing and commands](hotkeys.md#idle-agent-auto-shutdown-alts) |
| `key-logging.conf` | Whether key logging is on. Written by the installer. |

### Paths and State

| Variable | Meaning (default) | Read / written where |
| --- | --- | --- |
| `KBW_PROJECT_DIR` | repository checkout the running process treats as its project root (debug log directory, notes/command files; default: current directory) | `install.sh`, `src/app.py`, `rust/src/settings/environment.json` |
| `KBW_CONFIG_DIR` | configuration directory holding key-logging.conf and friends (default: $XDG_CONFIG_HOME/phrase-automation, i.e. ~/.config/phrase-automation) | `src/app.py`, `rust/src/settings/environment.json`, `src/notes/dupecheck_settings.py` |
| `KBW_STATE_DIR` | state/cache root for the OpenRouter response cache (default: the repository's .cache directory) | `rust/src/settings/environment.json`, `src/openrouter_client.py` |
| `KBW_COMPONENTS_FILE` | installer-managed feature-flag document listing enabled components (default: `~/.config/phrase-automation/enabled_features`) | `rust/src/settings/environment.json`, `src/feature_flags.py` |
| `KBW_NOTES_FILE` | notes JSON document used by the compose editor and the notes CLI (default: notes.json in the project root) | `src/agent_monitor/tracker_state.py`, `rust/src/settings/environment.json`, `src/hotkey/notes_mode_constants.py` |
| `KBW_NOTES_HISTORY_FILE` | plain-text log of already-used notes (default: used_notes.txt in the project root) | `rust/src/settings/environment.json`, `src/interceptor_builder_build2.py` |
| `KBW_NOTES_SESSION_FILE` | per-session working copy of the notes document; set by the launcher so a session edits its own snapshot instead of the shared store | `rust/src/settings/environment.json`, `src/notes/session_working_copy.py` |
| `KBW_NOTES_GIT_CONFIG` | notes-git.conf path controlling notes commit/auto-pull/auto-push behavior (default: ~/.config/phrase-automation/notes-git.conf; see `pa ap`) | `rust/src/settings/environment.json`, `src/notes/git_sync.py` |
| `KBW_SAVED_COMMANDS_FILE` | saved-command store for the command palette (default: saved_commands.json in the project root) | `rust/src/settings/environment.json`, `src/interceptor_builder_build.py` |
| `KBW_COMMAND_USAGE_FILE` | usage counters that order the command list (default: command_usage.json in the project root) | `rust/src/settings/environment.json`, `src/interceptor_builder_build.py` |
| `KBW_MODEL_CATALOG` | model catalog JSON backing the model picker (default: the packaged catalog) | `rust/src/settings/environment.json`, `src/hotkey/model_catalog.py` |
| `KBW_DISPATCH_SKILLS_DIR` | directory scanned for dispatch skills offered when launching an agent (default: the packaged dispatch-skills directory) | `rust/src/settings/environment.json`, `src/notes/dispatch_skills.py` |
| `KBW_DEADLINE_CONFIG` | deadline-notification config path (default: `~/.config/phrase-automation/deadline-notifications.json`) | `rust/src/settings/environment.json`, `src/interceptor_builder_build.py` |
| `KBW_AUTOSHUTDOWN_CONFIG` | auto-shutdown config path (default: ~/.config/phrase-automation/auto-shutdown.json) | `src/agent_monitor/auto_shutdown.py`, `rust/src/settings/environment.json` |

### Runtime Behavior

| Variable | Meaning (default) | Read / written where |
| --- | --- | --- |
| `KBW_DEBUG` | set to 1 to enable debug logging to .log/phrase_automation.log and the console, including routine function traces | `src/app.py`, `rust/src/settings/environment.json` |
| `KBW_KEYSTROKE_LOGGING` | developer override for sensitive key-event logging (1/true/yes/on); unset falls back to the installer-managed key-logging.conf and fails closed | `src/app.py`, `rust/src/settings/environment.json` |
| `KBW_PRIMARY_MONITOR` | monitor number (1-6) treated as the main monitor when a project has no monitor of its own; unset auto-detects the desktop's primary monitor | `rust/src/settings/environment.json`, `src/notes/primary_monitor.py` |
| `KBW_REVIEW_MONITOR` | code-review overlay monitor: 'vertical' (default) uses the tallest portrait display when available and otherwise primary. Set 'primary' to force primary. Choose at install time or in ~/.config/phrase-automation/env. An explicit process variable overrides the saved value. | `install.sh`, `src/code_review/review_monitor.py`, `rust/src/settings/environment.json` |
| `KBW_LIST_ROWS` | number of visible rows in the notes/command list (minimum 1; default: auto-sized) | `rust/src/settings/environment.json`, `src/hotkey/notes_mode_constants.py` |
| `KBW_COMPLETION_MAX_CHARS` | character budget for a single completion hint line (minimum 40) | `rust/src/settings/environment.json`, `src/hotkey/notes_mode_hints.py` |
| `KBW_CLIPBOARD` | clipboard contents injected instead of reading the real clipboard (test and headless override) | `rust/src/settings/environment.json`, `src/output/read_strategies/env.py` |
| `KBW_KITTY_CWD` | folder in which `§ki`, `§km` and `§ks` open (default: the active window's folder, then your home folder); a `--cwd` in the binding wins | `rust/src/launcher/directory.rs` for native launchers; `scripts/launcher_common.py` for other callers |
| `KBW_DISABLE_OVERLAY` | set to disable the GTK overlay window (headless, tests, or bare X sessions) | `rust/src/settings/environment.json`, `src/overlay/overlay_controller.py`, `src/phrase_automation_tmux_runner.sh` |
| `KBW_OVERLAY_DEBUG` | set to 1 before runner startup to log overlay subprocess diagnostics to a private file bounded at 5 MiB | `rust/src/settings/environment.json`, `src/overlay/overlay_controller.py`, `src/overlay/overlay_helper.py` |
| `KBW_OVERLAY_PYTHON` | interpreter used to run the overlay subprocess (default: /usr/bin/python3, then python3 from PATH) | `rust/src/settings/environment.json`, `src/overlay/overlay_controller.py` |

### Launch Environment (Set On Launched Terminals/Agents)

| Variable | Meaning (default) | Read / written where |
| --- | --- | --- |
| `KBW_WORKSPACE` | workspace number a launched terminal is placed on (1-10) | `rust/src/settings/environment.json`, `src/notes/workspace_runtime_constants.py` |
| `KBW_MONITOR` | monitor index a launched terminal is placed on | `rust/src/settings/environment.json`, `src/notes/workspace_runtime_constants.py` |
| `KBW_TILE` | tile mode applied to a launched terminal window | `rust/src/settings/environment.json`, `src/notes/workspace_runtime_constants.py` |
| `KBW_WINDOW_TITLE` | window title stamped on a launched terminal so it can be found again | `rust/src/settings/environment.json`, `src/notes/workspace_runtime_constants.py` |
| `KBW_IN_PROGRESS_NOTE_ID` | stable id of the in-progress note a launched agent belongs to; read back from the agent's launch environment to link notes to running sessions; sessions saved under the older `PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID` and `PHRASE_AUTOMATION_NOTES_FILE` names still link | `src/agent_monitor/tracker_state.py`, `src/code_review/sessions.py`, `rust/src/settings/environment.json` |
| `KBW_ACTIVE_WORKTREE` | worktree path recorded in the tmux session environment and reused as the launch directory for terminal-launched prompts | `rust/src/settings/environment.json`, `src/notes/in_progress_cli_resolve.py`, `src/phrase_automation_tmux_supervisor.sh` |
| `ACC_FEATURE_KEY` | shared feature key read from an agent's launch environment to group its session with the tracked feature (set by the agent command center) | `rust/src/monitor/row.rs` |

### Tmux Service

| Variable | Meaning (default) | Read / written where |
| --- | --- | --- |
| `KBW_TMUX_SESSION` | tmux session hosting the interceptor (default phrase_automation) | `rust/src/settings/environment.json`, `src/install_tmux_autostart.sh`, `src/notes/in_progress_cli_resolve.py` |
| `KBW_TMUX_APP_WINDOW` | tmux window running the interceptor process (default app) | `rust/src/settings/environment.json`, `src/phrase_automation_tmux_supervisor.sh` |
| `KBW_TMUX_SHELL_WINDOW` | tmux window kept as a free shell (default shell) | `rust/src/settings/environment.json`, `src/phrase_automation_tmux_supervisor.sh` |
| `KBW_TMUX_CHECK_SECONDS` | supervisor poll interval in seconds (default 5) | `rust/src/settings/environment.json`, `src/phrase_automation_tmux_supervisor.sh` |
| `KBW_RESTART_SECONDS` | delay before the runner restarts a crashed interceptor (default 15) | `rust/src/settings/environment.json`, `src/phrase_automation_tmux_runner.sh` |
| `KBW_INPUT_SETTLE_SECONDS` | delay letting input devices settle before the interceptor starts (default 10) | `rust/src/settings/environment.json`, `src/phrase_automation_tmux_runner.sh` |

### Installer (`install.sh`)

| Variable | Meaning (default) | Read / written where |
| --- | --- | --- |
| `INPUT_PERMISSIONS` | `off` skips the keyboard permission step of a `sudo` install (default `on`) | `src/configure_input_permissions.sh` |
| `KBW_NOTES_MODE` | notes storage mode chosen non-interactively: git or local (default git) | `install.sh`, `rust/src/settings/environment.json` |
| `KBW_NOTES_REPO` | remote notes repository used when the notes mode is git | `install.sh`, `rust/src/settings/environment.json` |
| `KBW_CONFIRM_KEY_LOGGING` | set to 1 to accept the keystroke-logging component in an unattended install | `install.sh`, `rust/src/settings/environment.json` |
| `KBW_KEY_LOGGING_EXPLICIT_SELECTION` | internal flag set to 1 only for an explicit `key_logging` selection so an unattended run does not prompt again (default 0); use `--select key_logging` or `KBW_CONFIRM_KEY_LOGGING=1` rather than setting it manually | `install.sh`, `rust/src/settings/environment.json` |
| `KBW_NOTIFICATION_RGB` | notification color passed to the installer as --rgb | `install.sh`, `rust/src/settings/environment.json` |
| `KBW_NOTIFICATION_CORNER` | notification corner passed to the installer as --corner | `install.sh`, `rust/src/settings/environment.json` |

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

### OpenRouter (AI features)

The program looks for the key in the environment, then in `.env` files.

| Variable | Meaning (default) |
| --- | --- |
| `OPENROUTER_CODEX_MODEL` | F1 code search model override (defaults to the ACC OpenRouter profile) |
| `OPENROUTER_API_KEY` | OpenRouter API key used for every model-backed feature |
| `OPENROUTER_ENV_FILE` | explicit env file searched for the API key before the default locations |
| `OPENROUTER_API_COMMAND_MODEL` | model for the generic API command (default qwen/qwen3.7-flash) |
| `OPENROUTER_API_COMMAND_TIMEOUT` | request timeout in seconds (default 20.0) |
| `OPENROUTER_API_COMMAND_CACHE_TTL` | response cache lifetime in seconds (default 21600, i.e. 6 hours) |
| `OPENROUTER_BRAIN_DUMP_MODEL` | model for brain-dump note expansion (default qwen/qwen3.7-flash) |
| `OPENROUTER_DATE_PHRASE_MODEL` | model that parses typed date phrases in the notes date editor (default qwen/qwen3.7-flash) |
| `OPENROUTER_GOAL_REFINEMENT_MODEL` | model for goal refinement (default qwen/qwen3.7-flash) |
| `OPENROUTER_PROJECT_EXPORT_MODEL` | model for project export summaries (default qwen/qwen3.7-flash) |
| `OPENROUTER_PROJECT_PROMPT_MODEL` | model for generated project system prompts (default qwen/qwen3.7-flash) |
| `OPENROUTER_TASK_SPLIT_MODEL` | model for splitting a compound task into independent child tasks (default qwen/qwen3.7-flash) |

### Trello

See [Trello setup](trello-setup.md) for creating the key and token.

| Variable | Meaning (default) |
| --- | --- |
| `TRELLO_API_KEY` | public Trello Power-Up API key (see docs/trello-setup.md) |
| `TRELLO_API_TOKEN` | private Trello token paired with the API key; grants read/write over the whole account, so keep it in .env and never commit it |
| `TRELLO_API_TIMEOUT` | per-request timeout in seconds (default 15.0) |

### Variables shared with other tools

| Variable | Meaning (default) |
| --- | --- |
| `ACC_DEFAULT_WORKSPACE` | fallback workspace for unassigned projects (1–10, default 6) |
| `ACC_PROJECTS_BACKEND` | path to the shared ACC project registry Python module |
| `ACC_DIR` | ACC checkout used for project and worktree helpers |
| `ACC_STATE_DIR` | fallback ACC state directory for Codex account snapshots |
| `MT_STACK_PROJECTS_DIR` | projects root used by stack review and automatic publishing |
| `ACC_TRACKER_STATE_DIR` | agent command center state root read when pairing notes with tracked sessions |
| `ACC_LOG_DIR` | agent command center log directory watched for attention events (checked after ATTS_LOG_DIR) |
| `ATTS_LOG_DIR` | attention-log directory watched for agent attention events |
| `KITTY_LISTEN_ON` | kitty remote-control socket used to drive the terminal |
| `KITTY_WINDOW_ID` | kitty window id of the current terminal |
| `KITTY_PID` | kitty process id read from a launched terminal's environment |
| `KITTY_TERMINAL_DESCRIPTION_CLI` | override for the kitty CLI binary used to describe terminal windows |
| `TERM` | terminal type used to detect terminal capabilities |
| `DISPLAY` | X display used for key remapping and window placement |
| `WAYLAND_DISPLAY` | Wayland display detected when choosing an overlay backend |
| `XAUTHORITY` | X authority file passed to overlay and window tooling |
| `GDK_BACKEND` | GTK backend forced for the overlay subprocess |
| `XDG_CONFIG_HOME` | base config directory (default ~/.config) |
| `XDG_STATE_HOME` | base state directory (default ~/.local/state) |
| `XDG_DATA_HOME` | base data directory (default ~/.local/share) |
| `XDG_CACHE_HOME` | base cache directory (default ~/.cache) |
| `XDG_RUNTIME_DIR` | runtime directory used for document lock files |
| `XDG_PICTURES_DIR` | pictures directory used when saving note card images |

## Configuration reference

`default.json` top level: `section_keycodes` (default `["KEY_GRAVE"]` — the §
key starts every sequence), `section_chars` (accepted section characters:
`` ` ``, `§`, `±`, `~`), `command_variable_prefix` (`§`),
`default_sound` (`sounds/command.mp3`), `excluded_project_paths`
(`["pxpipe"]`), and the `bindings` array (69 entries; each has `sequence`,
`description`, and an `action` with `script`/`path`/`command`). The shipped
bindings group by prefix: project openers (`§c…` family: `cm`, `ci…`, `cc…`,
`ca…`, `ch…`, `cw…`, `ct…`, `cp…`, `cl…`, `ck`, `cs`, …), kitty overlays
(`§ki`/`§km`/`§ks`, clipboard clone `§gcl`), saved commands (`§sc…`),
notes (`§p…` family incl. `§pp`, `§pe`, `§pa`), worktree/task (`§tw`, `§wa`,
`§zt`/`§zw`/`§zp`/`§za`), name transformer (`§tn`), AI command generation
(`§ac`), devbuild (`§d`), and more — run `pa ls` / read `default.json` for the
full list.

Environment variables: `pa env` prints all 85 documented variables (45 `KBW_*` variables plus OpenRouter, Trello, testing, and external-tool settings) used by the interceptor and its helpers, grouped by purpose, with an optional substring filter and `--json`; the machine-readable source is `rust/src/settings/environment.json`. The main groups:

| Group | Examples (defaults) |
| --- | --- |
| Paths & state | `KBW_CONFIG_DIR` (`~/.config/phrase-automation`), `KBW_STATE_DIR` (repo `.cache`), `KBW_NOTES_FILE` (`notes.json`), `KBW_NOTES_HISTORY_FILE` (`used_notes.txt`), `KBW_SAVED_COMMANDS_FILE` (`saved_commands.json`), `KBW_COMMAND_USAGE_FILE` (`command_usage.json`), `KBW_NOTES_GIT_CONFIG` (`~/.config/phrase-automation/notes-git.conf`) |
| tmux service | `KBW_TMUX_SESSION` (`phrase_automation`), `…_TMUX_APP_WINDOW` (`app`), `…_TMUX_SHELL_WINDOW` (`shell`), `…_TMUX_CHECK_SECONDS` (5), `KBW_RESTART_SECONDS` (15), `KBW_INPUT_SETTLE_SECONDS` (10) |
| Installer (unattended) | `KBW_NOTES_MODE` (`git`), `KBW_NOTES_REPO`, `KBW_CONFIRM_KEY_LOGGING` (must be `1` to accept key logging) |

## Edit hotkeys in default.json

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
      "script": "dist/kitty-single-launcher",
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

The service shows messages, log records, failures and worker crashes. It drops
routine function traces, which otherwise cost CPU even while idle. Set
`KBW_DEBUG=1` before starting the service to show them.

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
note contents still require an explicit user request; see [AGENTS.md](../AGENTS.md).

```sh
LIVE="$HOME/projects/linux_keyboard_workflows"
printf -v APP_COMMAND 'KBW_PROJECT_DIR=%q exec bash %q' \
  "$LIVE" "$LIVE/src/phrase_automation_tmux_runner.sh"
~/.local/bin/tmux-background-output start --target phrase_automation:app \
  --archive-dir "$LIVE/.log/scrollback/app" --cwd "$LIVE" -- bash -c "$APP_COMMAND"
```

The runner protects active edits: if the checkout has uncommitted changes, it skips `git pull` and starts the code already on disk. Git updates are also best-effort, so temporary DNS, network, or GitHub failures are logged in the app tmux pane and mirrored to `.log/phrase_automation_runner.log` without blocking startup. Supervisor decisions are mirrored to `.log/phrase_automation_supervisor.log`. Commit or stash edits before restarting when you want the restart to pull from GitHub.

The input permission step installs a udev rule for `/dev/uinput` and input event access, and applies immediate ACLs to the current `/dev/input/event*` nodes. If the app still only sees mouse devices or reports permission errors after running it, log out and back in once so the new group membership is applied, then restart the service.

Every detected keyboard candidate is grabbed in ranked preference order; scores affect diagnostic/order preference only and never disable a connected keyboard. Primary interfaces such as `/input0` are ranked above secondary split-keyboard nodes, and input topology is checked every 100 ms so hot-added or replugged keyboards can join automatically.

Backspace is always forwarded immediately and cancels any active hotkey capture, so deletion keeps working even after an incomplete prefix sequence.

The tmux runner waits for input devices to settle before it starts the interceptor. The default wait is 10 seconds and can be changed with `KBW_INPUT_SETTLE_SECONDS`; set it to `0` to skip the delay.

Git updates during tmux startup are best-effort. If the configured remote host is not resolvable yet during boot, the runner skips the update for that startup and starts the local checkout without printing a `git fetch` fatal error.
