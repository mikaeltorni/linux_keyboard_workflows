# Git worktree code review overlay

[Back to the README](../README.md)

Review, comment on and deliver worktree changes from the keyboard. Open it with `§` then **Right**.

## Worktree Code Review (`§` + Right)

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

To switch reviews, press **F4** in another console or over its taskbar tile,
or open a review from the taskbar. The current review closes as if you pressed
**Esc**. Reopen an unchanged diff to return to the same file and line with
your reviewed files and visited pages intact. Switching leaves the previous
task open and does not approve or push its changes.

F4 and other code reviews open on the tallest active portrait display by
default. The number of diff rows follows its height. With no portrait
display, review opens on the primary monitor.
When the review is done, the green close box appears in the middle of the
console where F4 was pressed, not on the review monitor. If you press F4 over a taskbar tile,
the box appears just above the taskbar at the pointer.
While the green F4 box is waiting for a choice, unrelated typing stays out
of the terminal. The box flashes amber and plays a short alert if sound effects
are enabled. Press **Esc** to cancel and return to typing.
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
worktrees, **F3** reports that there is nothing to open. **F4** and the Notes
finish action ask for confirmation. **Alt+click** uses the confirmation
on the taskbar itself. **Enter** closes the selected session and moves its linked
task to Done. **Esc** keeps both open. No changes are approved or pushed.
If you expected a diff, cancel and retry once ACC has refreshed its session
list. Missing or stale session data can also leave the list of edits empty.

The background review worker publishes pending F3 totals in
`session_review_stats.json` beside ACC’s status snapshot. Hover a taskbar tile
to see the unreviewed commit count and lines added and deleted across that
terminal’s prepared ranges. Approved deliveries awaiting publication and
**review only** ranges whose files are all checked in `code-review.json` count
as zero, and the worker refreshes stats when saved review progress changes.
After a queued push, published worktrees can still appear in F3 as read-only
context without adding to the totals, and published worktrees with a verified
Git review approval stay checked in **WORKTREES**. A background scan can lag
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

When the session's workflow plan names the feature a worktree was made for, the
box shows `Feature: app/export` under that worktree. A session with one worktree
shows the same line under its name in the **REVIEW MAP**. Worktrees without a named
feature look the same as before.

- **Right** visits the next unseen page. Once you have seen every page,
  **Right** checks the file and moves on. When all files have a **✓**, the
  checkout gets a **✓** too. In **F4**, checking the last file of a clean
  checkout takes you straight to the next pending worktree. F4 loads upcoming
  diffs in the background. If a diff is still loading, it opens when ready.
  Changes made after preloading are checked before approval. If local changes
  need a commit, press **Right** or **Enter** at the prompt to commit and
  continue. On the final worktree, **Enter** finishes the review.
- **Ctrl+Right** skips to the next worktree without checking the current file,
  approving changes or submitting a patch. It saves your place and wraps from
  the last worktree to the first. **F4** returns to skipped work after you
  finish the later worktrees. With just one worktree, this shortcut does nothing.
- **Ctrl+↑** selects the previous checkout and **Ctrl+↓** selects the next.
  Both wrap around. With only one checkout, Ctrl+↑/↓ still scrolls ten lines.
- **Ctrl+mouse wheel** scrolls the **WORKTREES** list without changing the
  selected checkout or file. A scroll bar on the right edge shows your position
  when the list is too long to fit. Selecting another checkout or file brings
  the list back to it. With only one checkout, Ctrl+wheel scrolls the diff.
  The review window and **WORKTREES** box stay open while the next diff loads.
  In **F4**, a checkout you already finished stays selected when you return to
  it. Press **Right** or **Enter** to continue to one that still needs review.
  Checking `README.md` in one checkout leaves the others untouched.
- **F3** can show committed changes marked **review only** when Git can
  verify the branch starting point but the range is ineligible for a push.
  Checking the last file of a **review only** range moves you to the next
  pending worktree without granting approval. Once every remaining worktree is
  reviewed (`Total left · 0 commits · +0 -0`), press **Right** or **Enter**
  (or keypad Enter) to close the review without pushing; **P** and **Enter**
  before checking all files do nothing. For an eligible patch, press **Enter**
  after checking its files to request a push. If another pending worktree
  remains, one more **Right** also requests the push and moves on; when only
  already-reviewed **review only** ranges remain, submitting the last eligible
  patch closes the review immediately. Press **Ctrl+Enter**
  at any time (even while viewing a **review only** range or while the diff is
  loading) to skip this CLI session in one press, approving and requesting pushes
  for its eligible patches, skipping **review only** ranges, and closing the
  review without closing the terminal. **Esc** exits without submitting the
  remaining patches.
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
  Approving one of several related worktrees does not count as a change to the others.

Switching worktrees or sessions, opening the editor, and closing with **Esc**
save the selected file, line, visited pages and checked files for each checkout.
Reopen **F3** or **F4** to resume the last pending checkout whose saved base
and revision still match, even after an app restart. In **F3**, unreviewed
pushable worktrees take priority over an older saved **review only** checkout,
and when all saved worktrees are already complete or stale, F3 opens on the
first remaining pending worktree (or the first checkout if everything is
reviewed). For example, check a file in one checkout, press **Ctrl+↓**
to read another, then press **Esc**. Reopening shows the second checkout with
the first checkout’s checkmarks still visible in **WORKTREES**.

The reviewer keeps committed ranges, task reviews and **§+Right** working
changes separate in `${XDG_STATE_HOME:-~/.local/state}/phrase-automation/code-review.json`.
A changed branch, revision or diff base starts a fresh checklist for that
checkout. The exception is approving a related worktree: files you already
checked keep their checkmarks, and approved files leave the list. If the page height changes, revisit unfinished pages. Restoring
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

In **F3**, **F4** and taskbar queue reviews, **CLI repositories** lists the
repositories in the current terminal’s review. Multiple worktrees from the
same repository share one name.

In **F3** session review and **right-click** queue review, the header shows
the branch and push destination or **review only**. **Tab** cycles through commit
subjects one line at a time without moving the diff.

The filename and its +/− counts sit immediately above the code. The file,
page and line numbers line up with the top of the right column. Single-worktree
reviews show the active worktree name above the indented file list in the
**Review map**, and add a **✓** once all files are checked; in grouped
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

The **Review map** and **WORKTREES** list show file numbers, lines added
and removed (or `binary`), checkmarks and page coverage for every loaded
checkout. Only the selected checkout and file have a **▶**.
Pending files stay neutral gray. Files marked reviewed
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
tmux session, then closes only that window. Before teardown it asks the
automatic window tiling extension to tile the remaining non-minimized windows
of the closing terminal's application group on that same workspace and monitor
(the plain **Super+T** grid, without changing focus or workspace). If the
extension is unavailable, cleanup still closes the session normally.
Cancelling the confirmation keeps the note and session open.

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
  Checking a file alone never commits, pushes or moves a task to Done.
  Follow the prompt when a commit or push needs confirmation.
- **Ctrl+Right** — skip one worktree and keep its review progress.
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
its tile, then press **Enter** or click **Close and mark Done**.
**Esc** cancels without closing the CLI or moving the task to Done.
If the selected session still needs review, its changes open in the reviewer. If the launcher and the background process scan both
report the same live launch, they appear as one review target. Conflicting
matches stay unselected so completion cannot affect another task.

### Mt_stack session review and ordered pushes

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

Completion review checks every worktree from the latest editing turn.
When all linked worktrees are unchanged and already approved or published,
**F4** shows the green close confirmation. Confirming **Alt+click** on the
taskbar instead requests all eligible pushes and closes that session without
a second prompt. Saved approvals count while a push is queued, even after an app
restart. Git must match the approved revisions, patch and destination.

If you cleared a failed push because the branches diverged, **F4** and the
taskbar’s **Close and mark Done** also skip a clean linked checkout whose
commit is already in the local default branch. The saved dismissal must match
the destination and both branch tips, with no pending push request. Clearing
a failure grants no approval and leaves the remote unchanged.

In **F4**, a small confirmation replaces the file list when nothing remains to review,
even if several worktrees have queued pushes. If you see **No remaining task
diff**, press **Enter** to check for new edits before confirming the close.
Press **Esc** to keep the session open. If **H** is offered, it opens published
history and **Esc** returns to the confirmation.

For example, after approving a feature and its documentation in the queue,
a later executable-bit change brings up just the affected file. New commits,
staged and unstaged edits, and untracked files (including symbolic links)
still count. A queued push covers only the committed changes you approved. Untracked files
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
and a configured destination with a local tracking ref. In the MT stack,
the queue also finds unmerged commits in worktrees that ACC identifies as
edited by one open session, including an interrupted session. Other side
branches need an explicit push request. Closing a terminal leaves saved
requests and unpublished default-branch changes in the queue.
During a runner reload the indicator shows
**Refreshing…** without stale actions until the new app reports its jobs.
It expires after 90 seconds if the replacement never reports.

Tests set `KBW_DISABLE_OVERLAY=1` so a test run does not add a second **Background jobs** indicator beside the running app's. A test that needs a real overlay process must remove the variable for itself.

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
to review pending commits by CLI session. Left-click opens job details.
The review window appears at once and shows **Checking queued reviews…** while
Git is read; reviewing one terminal shows **Checking this terminal's commits…**.
Press **Esc** to cancel either check.

Reviews are prepared in the background, starting 10 seconds after the app does.
Every 15 seconds the app checks each queued project and live ACC session, and
reads Git again only where a commit, branch, checkout or setting changed. Queued
projects are also fetched about every 3 minutes, so a click reuses a remote check
up to 5 minutes old instead of waiting for the network. Prepared answers stay in
memory until the app restarts. A click rechecks the queued commits. If a
worktree changes during that check, review it after the next scan. A push
is refused if the remote branch has moved.
Moving to the next worktree with **Enter** reuses the same prepared answers, and
background preparation pauses while the review window is loading.

An approved worktree can show **Waiting for worktree merge** in the jobs list.
Its approved commits drop out of the review totals and **F4** skips them.
If its reviewed base is already on the remote default branch and merging its
non-empty change onto the remote tip leaves that tree unchanged, the request
drops out of the jobs list and is deleted on the next queue advance; empty
commits stay queued. A non-diverged **Worktree merge conflict** marks the row
failed when no reviewable blockers or unmerged open-session worktrees remain,
stays queued with a warning when unreviewed work remains, and can be cleared
with **Alt+Right-click** without removing approvals, merged requests, or
non-conflicting worktree requests.
On a reused branch, the review starts after previously published work.
Use **F4** to review any uncommitted changes separately.

The taskbar counts repositories, so **4 queued** can open as **Queued review 1/1**
when all four belong to one session. To review a specific CLI, use **F4** in
that terminal. Both views list the session’s worktrees and files in the
**WORKTREES** box on the right when there are multiple checkouts.

**Ctrl+Enter** skips the CLI session on screen right away without a
confirmation — both in the taskbar queue (opening the next session) and in an
**F3** / terminal commit-count review (closing the review while leaving the
terminal open). It approves that session's unread eligible patches, requests
their pushes, and skips any **review only** ranges. It also works while the diff
is still loading. If a request cannot be saved, the review stays on that session
and shows the reason.

**Ctrl+Left Alt+Enter** opens a confirmation for every remaining review in
the batch, including other terminals. Both confirmations show the same list of
affected repositories. **1/2** and **2/2** indicate which confirmation you’re on.
Each repository appears once, regardless of how many commits or worktrees
it has. Repositories with the same name show their full paths.
Press **Enter** to continue, then **Enter** again to
approve the entire list unread and request pushes. **Esc** on either screen
returns to review. Failed requests stay queued and appear with the error.
The shortcut works only in the review opened by right-clicking the taskbar count.

In the queue, use **Ctrl+↑** and **Ctrl+↓** to switch worktrees.
**Ctrl+Right** leaves the current patch pending and moves to the next worktree.
**Right** visits pages and checks files. **P** or **Enter** submits the selected patch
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

Queued changes with no files left to review do not open their own page. This
happens when you already skipped a change while closing its task, or when it has
no diff. They still need your approval to be pushed, and Git publishes in
ancestry order, so an unapproved one can hold back newer changes. The batch
therefore ends with one page that lists them all by project. **P** or **Enter**
approves and pushes everything listed. **Esc** leaves them queued. If a request
cannot be saved, the page keeps only that change and shows the reason. A change
Git cannot measure keeps its own page.

**Total left** counts work still to review. Requests waiting for a merge stay
queued.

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

## Find a line of code with F1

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
