# Coding agent tasks from the terminal

[Back to the README](../README.md)

Create, launch and link agent tasks from the command line, the taskbar and a focused terminal.

## Agent-callable note creation and editing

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

Both commands also accept `--notes-file PATH` to select a standalone notes document instead of the resolved live store.

## Sync a missing In Progress console

`! SYNC` beside an In Progress task means the local ACC monitor has no
status, live pane or reopenable session for that task. The warning can
also appear before a task has ever launched. Notes sync carries the task
ID. To bring over its conversation, use `acc save` on the source computer
and `acc load` with the mounted USB stick here. The warning clears on
redraw once the monitor finds the linked session, even with no open pane.

## Launch a Notes task from a terminal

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

## Console keys from the ACC taskbar

Hover a registered agent in the GNOME ACC taskbar to use its console actions
from the keyboard. The hovered session supplies the target for code search, review, copy,
transfer, history, account selection, directory binding, and the linked note
actions. You can press those keys while holding **Super** to read the first
and latest prompts in the taskbar preview. **F7** still opens the desktop-wide
STOPPED Codex batch picker. Copy, archive, and delete keep their confirmation
steps.

## Window-scoped task actions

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
  window are closed as with archiving, including the same background
  **Super+T** retiling.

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
- **F1** — [ask where code lives](code-review.md#find-a-line-of-code-with-f1) in this review.
- **Open repository** or **Ctrl+Shift+E** — hide the review and open the
  selected Git checkout and file at the highlighted line. Grok Build
  (`grok-build`) takes precedence over `cursor`. The editor uses the full
  folder path to focus an existing classic window for that checkout. A deleted
  file opens its repository only. Published history stays read-only.
- **Ctrl+Super+J** — return from anywhere while a review is suspended. With no
  saved changes, the same session, file, line and review progress reappear.
  Opening a different review replaces the suspended one.
- **Esc / Backspace** — save and close ordinary review.

### Review edits before the full diff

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
`${XDG_STATE_HOME:-~/.local/state}/phrase-automation/note-backups/`. Missing
credentials, network/model errors, invalid subjects, hooks, or Git errors fail
closed and leave the worktree available for retry.

> [!WARNING]
> Generating the automatic commit message sends the remaining diff to OpenRouter. Review
> generated files and secrets before confirming. The API key itself is loaded
> by `kitty-terminal-description` and is never placed in Linux Keyboard Workflows's
> state or logs.
