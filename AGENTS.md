# Notes Data Is Sacred

Never create, edit, move, delete, reorder, or otherwise mutate the user's
notes data (`notes.json`, `notes.txt`, `used_notes.txt`, or any note contents
in the running store) unless the user explicitly requests that exact change in
the current message. This includes "helpful" cleanup, migrations run for
convenience, recovery, or test writes against the real files — do none of it
on your own initiative.

When a code change could touch notes storage, exercise it only against a
temporary path (e.g. `tmp_path` in tests or a scratch copy), never the live
`notes.json`. If you believe the notes data must change, stop and ask first.
Always make a timestamped backup copy before any user-requested notes edit.

Routine runtime reloads are authorized by the implementation request, including
the app's configured startup pull, session seeding, and shutdown/pre-commit flush.
These normal application lifecycle operations do not require separate notes-edit
approval. Do not stop a feature or block its goal pending reload approval.
Use the Runtime Verification procedure below and retain the user's configured
sync behavior; never author, migrate, normalize, or repair note contents as part
of a reload. An actual requested notes edit still follows the restrictions above.

# Agent-requested task creation and editing

When the user explicitly asks an agent working in this directory to create,
add, or schedule tasks in the notes app, carry out the request through the
installed additive tool surface; do not leave the tasks as prose in the chat:

- Run `pa note-add` **once for each requested task**. Never batch several tasks
  into one note or one command. The command writes a timestamped backup, returns
  the stable note id as JSON, and asks the configured notes Git sync to commit
  that one task. Therefore **EACH task must be COMMITTED one by one** before the
  next task is added.
- Preserve the user's task wording and attach the correct configured project
  with `--project` whenever the task names or clearly belongs to a repository.
  An unknown project is an error; never silently create an untagged substitute.
- Pass requested dates through `--deadline`. Natural local-calendar phrases
  such as `today 18:00`, `tomorrow`, `sunday`, `monday`, and `next monday` are
  supported and must resolve relative to the current local date. Use one
  explicit deadline per dated task so its scheduled day is unambiguous.
- Attach any explicitly relevant dispatch skill with `--skill` in the same
  `note-add` call, so the task and its agent instructions land in one commit.
- To change a task the user identifies, call `pa note-update --id <stable-id>`
  once with only the requested fields. This may change text, project, deadline,
  notification bell (`--notify` / `--clear-notify`), priority, or dispatch
  skills, but it must never delete or move the note.
- After every add/update, require a successful JSON result, verify the returned
  id and metadata in the active notes document, and verify that the notes
  repository gained exactly one corresponding commit before continuing.

Ordinary implementation requests are not automatically notes requests. Mutate
the notes store only when the current user message explicitly asks to create or
edit tasks, as required by **Notes Data Is Sacred** above.

# Model replacement and upgrades

When this kind of model replacement or upgrade is done — an older model is
retired and a smarter one becomes the default — also change the Phrase
Automation models that are currently assigned:

- Move the model slots to the smarter model.
- Move tasks that are todo, in progress, or blocked to the smarter model.
- Leave deleted and archived tasks unchanged.
- Keep the xhigh model slot on GPT-6 Luna (`gpt-6-luna`). That slot stays on
  Luna across upgrades.

Make a timestamped backup before that notes edit, and commit the notes file
separately from the code change.

# Shared Notes Store Compatibility

The shared notes document is used concurrently by multiple checkouts that may
run different revisions of this program. Do not use schema/version numbers as
the coordination mechanism: never add a version gate, bump a notes version, or
reject the document because another checkout has a different version value.
Treat any existing `version` field as opaque legacy metadata and leave it
unchanged.

Notes readers and writers must be additive and forward-compatible. Preserve
unknown top-level keys, per-note keys, project/group/tag fields, and agent
variables when loading and writing the document. Read only the fields this
checkout owns, default missing fields when safe, and ignore extra fields or
environment-specific values from newer revisions rather than crashing or
reconstructing the document in a way that drops them.

Exercise shared-store changes against temporary copies only, including fixtures
that contain newer version metadata and extra fields. Never normalize or
migrate the live notes file to make one checkout match another.

# Runtime Verification

The app runs persistently inside the `app` window of the `phrase_automation`
tmux session; code edits are NOT applied until that process re-executes. After
changing ANY runtime code (interceptor, hotkey, overlay, notes, git sync,
command-expansion, launcher, or service code), you MUST RELOAD the running app
as the final step of the change — before telling the user it is done and before
validating behavior.

Reload by re-executing just the app window from the **live service
checkout**. `KBW_ACTIVE_WORKTREE` is only the launch directory
for agent terminals. Pointing the interceptor at a worktree destroys/recreates
uinput and starts mutter's NVIDIA RandR hardware-probe loop.

```bash
LIVE="${KBW_PROJECT_DIR:-$(tmux show-environment -t phrase_automation KBW_PROJECT_DIR | cut -d= -f2-)}"
LIVE="${LIVE:-$HOME/projects/linux_keyboard_workflows}"
printf -v APP_COMMAND \
  'KBW_PROJECT_DIR=%q exec bash %q' \
  "$LIVE" "$LIVE/src/phrase_automation_tmux_runner.sh"
~/.local/bin/tmux-background-output start --target phrase_automation:app \
  --archive-dir "$LIVE/.log/scrollback/app" --cwd "$LIVE" -- bash -c "$APP_COMMAND"
```

The shared helper preserves the previous app output before re-executing the
app window. Leave agent conversation panes and other tmux windows running.

Do NOT set `KBW_ACTIVE_WORKTREE` as part of an interceptor
reload. Do NOT use `systemctl --user restart phrase-automation-tmux.service`
for a routine code reload — it kills and recreates the whole tmux session
(and any attached panes) and is heavier than needed. Reserve a full service
restart for changes to the systemd unit or supervisor/runner scripts
themselves.

After reloading, verify the pane command is the live checkout, then inspect
the relevant logs under that checkout's `.log/` and the `app` window
(`tmux capture-pane -t phrase_automation:app -p`) — the app should come back
listening within ~15s. Do not assume an already-running `uv run python main.py`
process has loaded modified code — the user would otherwise still be running the
old code and report the bug as unfixed. Merge worktree interceptor changes into
the live checkout before this reload; the supervisor will snap a worktree-bound
app pane back to the live checkout.

# Overlay / toast color readability

Overlay and corner-toast backgrounds must keep white/light text readable no
matter the accent. Use darkened, high-contrast variants like the regular blue
overlay — e.g. `TODO_QUICK_OVERLAY_COLOR = "rgba(150, 82, 12, 0.93)"` in
`src/hotkey/notes_mode.py` and `IN_PROGRESS_RGB = (150, 82, 12)` in
`src/notes/workflow_notifier.py`. Never reintroduce bright fills such as
`(234, 179, 8)` yellow or `rgba(234, 122, 30, …)` amber behind light text;
verify contrast when adding or changing any overlay/toast color.

# Input / evdev safety

The § hotkey interceptor owns a single evdev event loop. While that thread is
blocked or deadlocked, keyboard and pointer input stop reaching the desktop for
every grabbed `/dev/input` node — the session looks frozen even though other
apps and processes keep running.

Do not:

- Block the hotkey thread with synchronous I/O: `stdin.flush()` to overlay
  helper subprocesses, `subprocess.run`, git commit/push, or GTK calls. Offload
  these to background threads (see notes session git flush and external-edit
  wakeup patterns).
- Re-enter a non-reentrant lock on the hotkey thread. For example, holding an
  overlay-controller lock and calling a helper that tries to take the same lock
  again deadlocks the loop and freezes all input.
- Grab pointer devices exclusively without forwarding every non-consumed
  `EV_REL` and `EV_KEY` event through uinput. Wheel steps may be swallowed in
  notes mode; movement and button events must still forward.
- Swallow modifier or key releases when the OS already saw the press
  (`forwarded_down`). Always forward those releases so modifiers do not stick.

When adding hotkey-thread work, ask whether it can stall or deadlock the loop;
add a regression test that would fail if input forwarding or prompt return is
lost.

# Super shortcuts in overlays

Keep Super available to the desktop while review, Notes, or another keyboard
overlay is open. Route desktop keys before modal actions in EventRouter.
Preserve modifier-first screenshots (Shift+Super+S), repeats and releases
even when Super comes up first. Keep hovered console keys on the shared
taskbar dispatch path.

Use exact Ctrl+Super for any new overlay shortcut involving Super. Register
it in notes_keymap.py, restrict it to its owning context and document it in
F1. Ctrl+Super+J resumes a suspended review. Ctrl+Super+1–0 applies presets
in editable Notes views. Outside those contexts, leave the chords available
to the desktop. Test both paths with tests/test_event_router_super.py.

# Nordic keyboard hotkeys

Primary keyboards in this environment are Nordic (Finnish/Swedish) ISO layouts.
New hotkey bindings MUST be keys the user can press without Shift or AltGr on
that layout. Do **not** bind browse-mode (or other primary) actions to
US-punctuation keys that are shifted or AltGr-only on Nordic keyboards — in
particular `[` `]` `{` `}` `\` and similar. Prefer plain free letter keys
(A–Z) that are not already used for an unshifted browse binding, or other
unshifted Nordic keys (e.g. comma/period when free). The Codex login picker
uses the key immediately right of å (¨ / evdev ``KEY_RIGHTBRACE``) only after
§; bare ¨ must pass through without opening an overlay. Modifier chords
(Ctrl/Alt/Super + letter) are fine when the base letter itself is unshifted.
When two related actions need a pair of keys, prefer two free unshifted letters
that sit next to each other on the letter block when such a pair is available.

Direct overlay entry points such as the CX picker must call
`_resume_browse_overlay()` before painting. Closing Notes suppresses subsequent
text updates; merely setting a color and calling `show()` leaves an empty box.
Verify the rendered rows after closing Notes and after closing/reopening the
picker, not only its internal mode or selected tmux id.

# Notes app keymappings live in one file

Every key binding for the notes app lives in a single file:
**`src/hotkey/notes_keymap.py`**. That includes every `*_KEYCODE` constant, the
key→action tables (`PRIORITY_KEYS`, `_VIEW_TRIGGERS`, `_TILE_MODE_KEYS`), the
digit/numpad slot banks and their helpers, and the autorepeat policy sets.
`notes_mode.py` imports and re-exports them, so `from src.hotkey.notes_mode
import <BINDING>` still works and existing call sites are unaffected.

**Before adding or changing any notes-app feature that involves a key, read
`src/hotkey/notes_keymap.py` first.** Its module docstring maps out the
sections and lists the checklist. In short:

- Add the new constant or table entry **there**, never inline a raw
  `ecodes.KEY_*` at a call site in `notes_mode.py`.
- Grep that file for the keycode before claiming it — most unshifted letters
  are already taken by a browse action, and the file is the only reliable way
  to see the whole picture at once.
- Check the new binding against the *Nordic keyboard hotkeys* rule above.
- Comment what the key does and why that key was chosen, matching the style of
  the surrounding entries.

# Every hotkey must be documented in the F1 help catalog

The browse overlay no longer trails a giant one-line legend. The user-facing
key documentation is a *categorized catalog* in
**`src/hotkey/notes_hotkeys.py`** (`HOTKEYS`), assembled into
`HELP_SECTIONS` in `src/hotkey/notes_help.py` and rendered as the full-screen
help page opened with **F1** from the notes list.

Rules when you add, change, or remove a key binding:

- **Always update `HOTKEYS` in the same commit as the keymap change.** A
  binding that exists in `notes_keymap.py` but not in the catalog is an
  undocumented key and counts as an unfinished task.
- Put the entry in the category that matches the task it belongs to
  ("OPENING & CLOSING", "MOVING & SELECTING", "NOTE EDITING", "TASK FLOW",
  "ARCHIVE & DONE LISTS", "VIEWS, FILTERS & SEARCH", "AGENTS & MODELS",
  "TIME & SCHEDULING", "GIT / TASK FLOW", "ORGANIZING", …). Add a new
  `HelpSection` only when no existing category fits — do not dump keys into an
  unrelated group.
- Write the `keys` field exactly as the user presses it (`Ctrl+Shift+E`,
  `Shift+Del`, `←/→`), and keep the `action` text one short line, phrased like
  the surrounding entries.
- Keep the compact browse hint short: it advertises only the handful of
  everyday keys. Everything else is discoverable through F1, and the hint
  itself must keep pointing at F1.
- Layout is automatic: `help_columns` packs the catalog into **four**
  newspaper columns sized to the overlay row budget, and `help_pages` groups
  the columns four-per-page (`_COLUMNS` in `src/hotkey/notes_help.py` is the
  single source of truth — change it there, never in the tests or callers).
  The overlay is fixed height and cannot scroll, so
  extra columns spill onto further pages walked with **←/→** (never ↑/↓, which
  stay free for other use). Never hand-wrap or hand-pad the catalog text; just
  add the entry and let the renderer reflow it.
- Cover the change with tests in `tests/test_notes_help.py` (catalog/layout)
  and `tests/test_notes_mode.py` (the key reaches the help screen and is
  documented) — the suite already asserts that documented keys stay in sync
  with the bindings.

## ACC taskbar target for console keys

Keep hover targeting in the shared console function-key dispatcher in
`src/hotkey/event_router.py`. `console_function_key_action` is the source of
truth for Linux Keyboard Workflows's console keys. When a registered ACC taskbar tile
is hovered, the same handler uses its session ID, tmux name, or working
directory. Preserve that identity through confirmation and worker dispatch.
The Shell owns F2/F3 and sends hover state over the existing local input
socket. Treat a cleared or expired hover as ordinary focused-console use.
Keep the evdev path free of blocking I/O and continue forwarding releases for
modifiers the desktop has already received.

When modifying a console key, run the router checks for both focused and
hovered use and the sibling taskbar repository's hover check. Cover bare keys
and Super held over a registered tile. F7 stays desktop-wide.

## Installer performance

For targeted keyboard workflow updates, use `bash install.sh --detect`
and verify prerequisite versions before reuse. If detection fails or a
prerequisite is missing, stale or uncertain, run its setup and verify again.
Honor explicit updates and reinstalls. Skip unrelated setup.

Batch compatible targets per Cargo workspace and profile in
one `cargo build --locked` invocation. Let Cargo schedule jobs and reuse
its cache. Show progress and lock waits on stderr, keeping stdout clean.
Measure link-time optimization costs before changing release settings.

Verify clean, repeated and overlapping installs in isolation. Inspect shared
build directories and final outputs. Simulate detection and build failures
to confirm stale artifacts cannot mask errors.
