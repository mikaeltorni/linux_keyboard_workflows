# Project menu, workspaces and activity

[Back to the README](../README.md)

Project settings, system prompts, feature exports, renames, progress bars and workspace placement.

## Project system prompts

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

## Project features export (I / Ctrl+I)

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

## Repository rename (P then N)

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
once. A standalone `Worktree merge conflict` (with no reviewable blockers or
unmerged open-session worktrees) is marked failed so it can be cleared; when
unreviewed work remains and the branch is not diverged, the row stays queued
so right-clicking still opens that review. Resolve them separately before
publishing. The check leaves staged and working files untouched. A worktree
request whose reviewed base is already on the remote default branch and whose
non-empty tree change leaves that remote tree unchanged drops out of the list
immediately and is deleted on the next queue advance (empty commits stay
queued). On a rejected push, the queue refreshes only the remote-tracking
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
job queue and deleting diverged `refs/acc/push/` requests and conflicting
worktree `refs/acc/push/` requests (where `git merge-tree --write-tree` reports
a merge conflict with exit code `1`) while preserving `refs/acc/review/`
approvals, merged requests, non-conflicting worktree requests, and active
queued jobs. Clearing a non-diverged worktree conflict does not record
`phraseautomation.dismissedDivergence`. A dismissed divergence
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

## Project completion bars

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

## Workspace activity graph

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

## Blocked tasks (third active-list tab)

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

## Project workspaces

From the Notes list, press `P` to open Projects and highlight a project. Hold
`Right Ctrl` and press a number-row key from `1` to `9` to set that workspace,
or `0` for W10. For example, `Right Ctrl+8` sets W8. The Projects menu stays
open and shows the new `W#` label, which also appears on tasks tagged with
that project. `Left Ctrl+Left Shift+Left Alt` with the same digits also sets
the workspace. A plain digit selects a project slot for tagging the note.

Use `Left Ctrl+Left Shift+Left Alt+Delete` to clear an assignment. Assignments
are optional, so existing projects continue using the desktop's normal
placement until configured.

## Workspace monitors and auto-tile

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
re-primaried. An explicit monitor override skips all display probes.

Avoid `--listmonitors`/`--listactivemonitors` here: NVIDIA still probes hardware with those flags even when `--current` is supplied.

The test suite pins notes geometry
and workspace discovery and rejects real `xrandr` subprocesses, so parallel
agent test runs cannot repeatedly probe the operator's monitors. See the
[measured evidence](desktop-lag-2026-09-19.md).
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

## Window placement and agent badges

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

## Shared default workspace

Unassigned project agent windows use workspace **6** by default. The Projects
menu shows `W6 (default)` for inherited assignments. `acc dws N` changes the
persistent fallback; `acc dws` shows it. `ACC_DEFAULT_WORKSPACE=N` overrides
the fallback for a process. Explicit project assignments remain authoritative,
and monitor/tile placement follows the effective workspace. ACC stores these
settings in `~/.config/agent-command-center/projects.json` (`ACC_PROJECTS_FILE`
can select another file). Phrase reads the installed ACC backend, with a sibling
checkout fallback; `ACC_PROJECTS_BACKEND` can select a backend file for development.
The loader temporarily prepends that file's parent directory for `exec_module` and
always removes the inserted entry afterward, so sibling imports such as `acc_native`
work without a persistent `PYTHONPATH` override and `sys.path` is restored on success
or failure.

`acc ws N` assigns the registered repository containing the terminal's current
directory to a workspace, and `acc ws --clear` restores inheritance. The existing
Projects menu uses the same shared assignment. Reads and terminal assignments
leave the notes document untouched; existing menu edits retain their notes
compatibility metadata.

## Shared project management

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
