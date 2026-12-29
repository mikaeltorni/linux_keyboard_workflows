# Notes and task overlay

[Back to the README](../README.md)

Capture tasks, work through the backlog, and start coding agents from the notes list. Open it with `§` then an arrow key.

## Notes Overlay (`§` + arrow keys)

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

## Goal-based note refinement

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

## API task splitting

Select one Todo note and press **F12** to ask the configured Qwen API model
for distinct, actionable child tasks. Generation runs outside the hotkey thread;
the review shows the original task and every proposed replacement. Press **R**
there to open a centered free-text popup, request more tasks or added features,
and regenerate while keeping the original task as the source. **Esc** cancels
without changing the original note. **Enter** creates a timestamped backup, adds
the children with the parent's task properties, and removes the parent in one
atomic notes-document write. `OPENROUTER_TASK_SPLIT_MODEL` can override the
default `qwen/qwen3.7-flash` model.

## Backlog review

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

Every Notes agent launch passes the task prompt and any dispatch-skill prefix directly as one prompt argument without appending session startup instructions, while preserving model, reasoning and attachment flags.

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
  missing tmux panes. Before launching anything it waits until the network
  answers (DNS resolution and an outbound connection, polled for up to two
  minutes), because restored agents refresh their sign-in over the network at
  cold start and an early launch can leave them showing a login screen; an
  offline boot still reopens after the wait expires. Recovery runs once per
  boot on a background worker and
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
  title (`🪟 …`) beside the agent status. Display titles are sanitized to one line
  and truncated to 255 Unicode code points in Notes rows and corner toasts; this
  display limit does not rewrite the note's task text.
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
  The [installation steps](installation.md) cover the ACC prerequisite and source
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

## Daily tasks (right-side box)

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

## Tags (short user-named labels)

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
