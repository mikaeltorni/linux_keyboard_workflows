# The pa command line

[Back to the README](../README.md)

What each `pa` command does, with its options and behavior.

## Commands at a glance

Use `pa help` to list every subcommand, or `pa help <command>` for one
command's own options:
```bash
pa help              # full command list (same as pa --help)
pa help env          # options accepted by pa env
```
An unknown topic exits with status 2 and names the commands that do exist.

The accepted `pa` subcommands are `help`, `ls`, `sc`, `fast-archive`,
`fast-archive-noworktrees`, `fast-archive-partial`, `fast-archive-test`, `env`, `add-in-progress`,
`note-add`, `note-update`, `note-launch`, `find-duplicates` (alias `fd`),
`audit-agent-tasks` (alias `ata`), `dupecheck_interval`, `ap`,
`mark-in-progress-done`, `mark-in-progress-transferred`, and `add-project`.
The interceptor runtime entrypoint is `main.py` (`uv run python main.py` in a
checkout); the installer provides `pa` as the console command and manages the
`phrase-automation-tmux.service` user unit (legacy receipt namespace
`phrase_automation`).

| `pa` command | Purpose |
| --- | --- |
| `help [COMMAND]` | List all commands, or one command's options. |
| `ls` | List every configured hotkey with its description. |
| `sc` | Print the shortcut configured for the current directory. |
| `fast-archive` | Archive the current directory with 7z into its parent directory. |
| `fast-archive-noworktrees` | The same, without `.worktrees`. |
| `fast-archive-partial` | Make one full backup, then archive only what changed. |
| `fast-archive-test` | Check the integrity of the archives made for this directory. |
| `env [FILTER]` | List the environment variables the program reads. |
| `add-in-progress` | Add a prompt started in a terminal to the In Progress list. |
| `note-add` / `note-update` / `note-launch` | Create, change or launch a note. |
| `find-duplicates` (`fd`) | List near-duplicate notes; accepts `--threshold RATE` from 0.0 through 1.0 (default `0.82`), `--notes-file PATH`, and `--json`. |
| `audit-agent-tasks` (`ata`) | Report AI task summaries shown on more than one note; accepts `--fix`, `--notes-file PATH`, and `--json`. |
| `dupecheck_interval` | Show or set the duplicate-check refresh interval in seconds (`0.5–600`); omit seconds to print the current value. |
| `ap` | Show or set automatic pushing of note commits. |
| `mark-in-progress-done` | Move a linked terminal-launched note to Done. |
| `mark-in-progress-transferred` | Apply transfer provenance; requires `--id NOTE_ID --notes-file PATH`, with optional `--harness HARNESS`, `--model MODEL`, `--effort EFFORT`, `--codex-instance N`, and `--worktree PATH`. |
| `add-project` | Register a repository as a notes project; requires `--path PATH`, with optional `--name NAME`, `--label LABEL`, `--no-jump`, and `--no-reload`. |

All hotkeys are evdev-level §-sequences defined in the root `default.json`
(`sequence`, `description`, `action`, `script`/`path`/`command`, `append_enter`,
`overlay_color`, `sound`; plus `section_keycodes`, `section_chars`,
`default_sound`, `command_variable_prefix`, `excluded_project_paths`) — the
only gsettings key this repository writes is `org.gnome.mutter
dynamic-workspaces false`.

| API keys (from `.env` / env) | `OPENROUTER_API_KEY`, `OPENROUTER_*_MODEL`, `OPENROUTER_ENV_FILE`; `TRELLO_API_KEY`/`TRELLO_API_TOKEN` (see `.env.example`) |

## Finish a linked task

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
registered session. Closing the session also asks the automatic window tiling
extension to grid the remaining same-app windows on the closed window's
workspace and monitor from the background; if the extension is unavailable,
closing still succeeds. The explicit bridge checks both note operands against
the same registry ownership before completing and reports `{"moved": true,
"note_id": "..."}` on success. Partially supplied note operands are rejected.
Backups are stored under the local Keyboard Workflows state directory.

## Automatic note pushes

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
`~/.config/phrase-automation/notes-git.conf`. There is no separate environment
variable that switches auto-push on or off. For an explicit profile:

```bash
KBW_NOTES_GIT_CONFIG="$HOME/.config/phrase-automation/notes-git.conf" pa ap on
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

## Archive a directory

`pa fast-archive` creates a timestamped 7z archive of the current working
directory in its parent. `pa fast-archive-noworktrees` does the same while
omitting the `.worktrees` directory and its contents; the `§zw` hotkey runs
this command. `pa fast-archive-test` checks the latest archive created for the
current working directory.

Press `§zp` in a terminal or run `pa fast-archive-partial` in the directory
you want to back up. It uses the same timestamped 7z format and parent
directory as `§za`. The first run backs up the entire directory. Each
successfully created archive advances the source directory’s timestamp under
`${XDG_CACHE_HOME:-~/.cache}/phrase-automation/zip-partial/`.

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
For development without installation, use `uv run pa-python ls`.

Use `pa sc` (Linux Keyboard Workflows shortcut) from a project directory to print its
configured change-directory shortcut. It selects the deepest matching directory
binding, so a project-specific shortcut such as `kwad` wins over a general
`~/projects` binding:
```bash
cd ~/projects/webar-demo
pa sc                  # prints: kwad
shortcut=$(pa sc)      # also works in command substitutions
```
If no configured directory binding matches, `pa sc` exits with status 1 and explains
which directory was not found.

Use `pa env` to list the maintained environment-variable reference, grouped by purpose: paths and state, runtime behavior, launch environment, tmux service, installer, OpenRouter, Trello, testing, and external tools and desktop. The machine-readable source is `rust/src/settings/environment.json`; keep it in sync when environment-variable owners change.
```bash
pa env               # full reference
pa env tmux          # only variables whose name contains "tmux"
pa env --json        # machine-readable output for scripts
```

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
