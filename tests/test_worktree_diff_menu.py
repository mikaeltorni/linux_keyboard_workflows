"""Tests for the Alt+W per-checkout uncommitted-diff breakdown submenu.

Covers opening the submenu from the browse list, the rows it renders (one per
known checkout — clean ones and not-yet-scanned projects included — grouped by
project, with the green/red +A/-R marker), cursor movement, and returning to
the browse list.
"""

from types import SimpleNamespace

from evdev import ecodes

from src.notes.agent_worktree_sessions import AgentWorktreeSession
from src.notes.notes_store import NotesStore
from src.hotkey.notes_mode import WorktreeBreakdownRow
from src.notes.project_diffstat import DiffStat, ProjectDiffSummary, WorktreeDiff
from src.overlay.notes_display import (
    DIFF_ADD_TEXT_COLOR,
    DIFF_DEL_TEXT_COLOR,
    FULL_WIDTH_RULE_MARKER,
    format_notes_overlay_text,
    notes_overlay_markup,
)
from tests.test_notes_mode import _controller


def _press(controller, code, *, alt=False, ctrl=False, shift=False):
    """Send one key press through the top-level notes-mode router.

    Alt+W and the submenu's own keys are bound in ``handle`` (like the sibling
    Ctrl+W workspace filter), so presses must go through it rather than the
    browse-list handler.
    Parameters: controller - notes router, code - key, alt - Alt state, ctrl - Ctrl state, shift - Shift state.
    Returns: key decision.
    """
    print(f"controller=<notes> code={code} alt={alt} ctrl={ctrl} shift={shift}")
    result = controller.handle(
        SimpleNamespace(type=ecodes.EV_KEY, code=code, value=1),
        {ecodes.KEY_LEFTSHIFT} if shift else set(),
        ctrl_down=ctrl,
        alt_down=alt,
        meta_down=False,
    )
    print("result=<decision>")
    return result


class _StubCache:
    """Stand-in diff cache returning canned summaries, never touching Git."""

    def __init__(self, summaries):
        self._summaries = summaries

    def get(self, repo_path):
        """Return the summed stat for ``repo_path`` (``None`` when absent)."""
        summary = self._summaries.get(str(repo_path))
        return None if summary is None else summary.stat

    def get_summary(self, repo_path):
        """Return the canned per-checkout summary for ``repo_path``."""
        return self._summaries.get(str(repo_path))

    def peek(self, repo_path):
        """Browse footer reads summaries with peek; reuse the canned map."""
        return self.get_summary(repo_path)

    def prime(self, repo_paths):
        """No-op: canned summaries are already warm."""
        return None


def _setup(tmp_path, *, partial=False):
    """Build a controller whose two projects hold known dirty checkouts."""
    alpha_repo = tmp_path / "alpha"
    beta_repo = tmp_path / "beta"
    alpha_repo.mkdir()
    beta_repo.mkdir()
    controller, overlay, store = _controller(tmp_path, notes=("first",))
    alpha = store.add_project("Alpha", (40, 100, 180))
    beta = store.add_project("Beta", (200, 80, 40))
    assert alpha is not None and beta is not None
    store.set_project_path(alpha.id, str(alpha_repo))
    store.set_project_path(beta.id, str(beta_repo))
    summaries = {
        str(alpha_repo): ProjectDiffSummary(
            stat=DiffStat(added=61, removed=25),
            entries=(
                WorktreeDiff(
                    path=str(alpha_repo),
                    label="alpha",
                    branch="master",
                    is_main=True,
                    stat=DiffStat(added=60, removed=24),
                ),
                WorktreeDiff(
                    path=f"{alpha_repo}-wt-feat",
                    label="alpha-wt-feat",
                    branch="feat/x",
                    is_main=False,
                    stat=DiffStat(added=1, removed=1),
                ),
                WorktreeDiff(
                    path=f"{alpha_repo}-wt-clean",
                    label="alpha-wt-clean",
                    branch="chore/y",
                    is_main=False,
                    stat=DiffStat(added=0, removed=0),
                ),
            ),
            partial=partial,
        ),
        str(beta_repo): ProjectDiffSummary(
            stat=DiffStat(added=5, removed=0),
            entries=(
                WorktreeDiff(
                    path=str(beta_repo),
                    label="beta",
                    branch=None,
                    is_main=True,
                    stat=DiffStat(added=5, removed=0),
                ),
            ),
        ),
    }
    controller._project_diff_stat_cache = _StubCache(summaries)
    controller.enter_view(from_top=True, paginated=False)
    return controller, overlay, store


def test_alt_w_opens_breakdown_with_one_row_per_checkout(tmp_path):
    controller, _overlay, _store = _setup(tmp_path)

    _press(controller, ecodes.KEY_W, alt=True)

    assert controller.mode == "worktree_diff"
    body = controller._render_worktree_diff()
    plain, markup = notes_overlay_markup(body)
    # Two projects, four checkouts, three of them dirty; the clean worktree
    # is listed too so the breakdown mirrors the projects menu.
    assert "3 dirty of 4 checkouts in 2 projects" in plain
    assert "alpha-wt-clean" in plain and "clean" in plain
    assert "alpha-wt-feat" in plain and "[feat/x]" in plain
    # Detached/unknown branches still render a row.
    assert "[detached]" in plain
    # Rows carry the same colored +A/-R marker as the projects menu.
    assert "+60/-24" in plain
    assert f'<span foreground="{DIFF_ADD_TEXT_COLOR}">+60</span>' in markup
    assert f'<span foreground="{DIFF_DEL_TEXT_COLOR}">-24</span>' in markup
    # The header totals the visible rows: 60+1+5 added, 24+1+0 removed.
    assert "+66/-25" in plain
    # Project headers group the rows.
    assert "  Alpha" in plain.splitlines()[1:][0] or "Alpha" in plain


def test_breakdown_scrolls_and_returns_to_browse(tmp_path):
    controller, _overlay, _store = _setup(tmp_path)
    _press(controller, ecodes.KEY_W, alt=True)

    assert controller._worktree_diff_cursor == 0
    controller._handle_worktree_diff(SimpleNamespace(code=ecodes.KEY_DOWN, value=1))
    assert controller._worktree_diff_cursor == 1
    # Up from the top wraps to the last row (4 checkouts across 2 projects).
    controller._worktree_diff_cursor = 0
    controller._handle_worktree_diff(SimpleNamespace(code=ecodes.KEY_UP, value=1))
    assert controller._worktree_diff_cursor == 3

    controller._handle_worktree_diff(SimpleNamespace(code=ecodes.KEY_ESC, value=1))
    assert controller.mode == "view"
    assert controller._worktree_diff_rows == []


def test_partial_scan_is_disclosed(tmp_path):
    controller, _overlay, _store = _setup(tmp_path, partial=True)
    _press(controller, ecodes.KEY_W, alt=True)

    plain, _markup = notes_overlay_markup(controller._render_worktree_diff())
    assert "partial scan: Alpha" in plain


def test_unscanned_projects_still_listed_as_pending(tmp_path):
    controller, _overlay, _store = _setup(tmp_path)
    controller._project_diff_stat_cache = _StubCache({})
    _press(controller, ecodes.KEY_W, alt=True)

    plain, _markup = notes_overlay_markup(controller._render_worktree_diff())
    # No summary cached yet: both projects stay visible as pending rows.
    assert "0 dirty of 0 checkouts in 2 projects" in plain
    assert plain.count("scanning") == 2
    assert "Alpha" in plain and "Beta" in plain


def test_project_without_repo_tag_gets_a_placeholder_row(tmp_path):
    controller, _overlay, store = _setup(tmp_path)
    gamma = store.add_project("Gamma", (10, 20, 30))
    assert gamma is not None
    _press(controller, ecodes.KEY_W, alt=True)

    plain, _markup = notes_overlay_markup(controller._render_worktree_diff())
    assert "Gamma" in plain
    assert "no repo tagged" in plain


def test_ctrl_w_still_toggles_workspace_filter(tmp_path):
    controller, _overlay, _store = _setup(tmp_path)

    _press(controller, ecodes.KEY_W, ctrl=True)

    assert controller.mode == "view"


def test_breakdown_lists_every_project_with_digit_slots(tmp_path):
    controller, _overlay, _store = _setup(tmp_path)

    _press(controller, ecodes.KEY_W, alt=True)

    plain, _markup = notes_overlay_markup(controller._render_worktree_diff())
    # The footer's horizontal project bar is restacked vertically, one digit
    # per project, and nothing is filtered out until a digit is pressed.
    assert "filter: all projects" in plain
    assert "1 - Alpha" in plain
    assert "2 - Beta" in plain
    assert "1-9,0-filter project" in plain


def test_right_ctrl_digit_selects_the_second_bank_of_projects(tmp_path):
    """Right Ctrl+digit reaches projects 11–20 like the browse-list banks.
    Parameters: tmp_path - isolated store directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store = _setup(tmp_path)
    # Pad the list out past the first ten slots; project 11 is the target.
    for index in range(9):
        store.add_project(f"Pad {index}", (10, 10, 10))
    eleventh = store.add_project("Eleventh", (30, 30, 30))
    assert eleventh is not None
    controller.enter_view(from_top=True, paginated=False)
    _press(controller, ecodes.KEY_W, alt=True)
    assert len(controller._worktree_diff_projects) >= 11

    # Right Ctrl + "1" toggles the eleventh project without paging first.
    controller.handle(
        SimpleNamespace(type=ecodes.EV_KEY, code=ecodes.KEY_1, value=1),
        set(),
        ctrl_down=True,
        alt_down=False,
        meta_down=False,
        left_ctrl_down=False,
        right_ctrl_down=True,
    )

    target = controller._worktree_diff_projects[10]
    assert controller._worktree_diff_filter == {target.id}

    # Left Ctrl + "1" stays on the first bank (project 1).
    controller.handle(
        SimpleNamespace(type=ecodes.EV_KEY, code=ecodes.KEY_1, value=1),
        set(),
        ctrl_down=True,
        alt_down=False,
        meta_down=False,
        left_ctrl_down=True,
        right_ctrl_down=False,
    )
    first = controller._worktree_diff_projects[0]
    assert controller._worktree_diff_filter == {target.id, first.id}
    print(None)


def test_digit_filters_breakdown_to_one_project(tmp_path):
    controller, _overlay, _store = _setup(tmp_path)
    _press(controller, ecodes.KEY_W, alt=True)

    _press(controller, ecodes.KEY_2)

    plain, _markup = notes_overlay_markup(controller._render_worktree_diff())
    assert "filter: 1/2 projects" in plain
    # Only Beta's single checkout contributes rows now.
    assert "1 dirty of 1 checkout in 1 project" in plain
    assert "alpha-wt-feat" not in plain
    assert "+5/-0" in plain
    # The project list keeps showing both so the filter can be widened.
    assert "1 - Alpha" in plain and "2 - Beta" in plain


def test_digits_accumulate_and_toggle_off(tmp_path):
    controller, _overlay, _store = _setup(tmp_path)
    _press(controller, ecodes.KEY_W, alt=True)

    _press(controller, ecodes.KEY_2)
    _press(controller, ecodes.KEY_1)
    plain, _markup = notes_overlay_markup(controller._render_worktree_diff())
    assert "filter: 2/2 projects" in plain
    assert "alpha-wt-feat" in plain and "beta" in plain

    # Pressing the same digit again removes that project from the selection.
    _press(controller, ecodes.KEY_1)
    plain, _markup = notes_overlay_markup(controller._render_worktree_diff())
    assert "filter: 1/2 projects" in plain
    assert "alpha-wt-feat" not in plain


def test_r_resets_the_filter_to_every_project(tmp_path):
    controller, _overlay, _store = _setup(tmp_path)
    _press(controller, ecodes.KEY_W, alt=True)
    _press(controller, ecodes.KEY_2)

    _press(controller, ecodes.KEY_R)

    plain, _markup = notes_overlay_markup(controller._render_worktree_diff())
    assert "filter: all projects" in plain
    assert "3 dirty of 4 checkouts in 2 projects" in plain
    assert controller._worktree_diff_filter == set()


def test_ctrl_r_refreshes_without_clearing_the_filter(tmp_path):
    controller, _overlay, _store = _setup(tmp_path)
    _press(controller, ecodes.KEY_W, alt=True)
    _press(controller, ecodes.KEY_2)

    _press(controller, ecodes.KEY_R, ctrl=True)

    plain, _markup = notes_overlay_markup(controller._render_worktree_diff())
    assert "filter: 1/2 projects" in plain
    assert "1 dirty of 1 checkout in 1 project" in plain


def test_pressing_a_opens_the_agent_menu_for_the_selected_checkout(tmp_path):
    controller, _overlay, _store = _setup(tmp_path)
    _press(controller, ecodes.KEY_W, alt=True)
    rows = controller._worktree_diff_rows
    row = next(r for r in rows if r.entry is not None)
    controller._worktree_diff_cursor = rows.index(row)

    _press(controller, ecodes.KEY_A)

    assert controller.mode == "agent"
    assert controller._agent_stage == "cli"
    assert controller._agent_worktree_launch == row.entry.path
    assert controller._agent_note_id is None
    assert controller._agent_note


def test_pressing_a_on_a_placeholder_row_keeps_the_breakdown(tmp_path):
    controller, _overlay, store = _setup(tmp_path)
    # A project without a tagged repo renders an entry-less placeholder row.
    assert store.add_project("Gamma", (10, 20, 30)) is not None
    _press(controller, ecodes.KEY_W, alt=True)
    rows = controller._worktree_diff_rows
    controller._worktree_diff_cursor = next(
        i for i, r in enumerate(rows) if r.entry is None
    )

    _press(controller, ecodes.KEY_A)

    assert controller.mode == "worktree_diff"


def test_leaving_the_submenu_clears_the_filter(tmp_path):
    controller, _overlay, _store = _setup(tmp_path)
    _press(controller, ecodes.KEY_W, alt=True)
    _press(controller, ecodes.KEY_2)

    _press(controller, ecodes.KEY_ESC)
    assert controller.mode == "view"
    assert controller._worktree_diff_filter == set()

    _press(controller, ecodes.KEY_W, alt=True)
    plain, _markup = notes_overlay_markup(controller._render_worktree_diff())
    assert "filter: all projects" in plain


class _StubSessionCache:
    """Stand-in session cache returning canned tmux-derived assignments."""

    def __init__(self, grouped):
        self._grouped = grouped

    def by_worktree(self):
        """Return the canned worktree-name -> sessions mapping."""
        return self._grouped


def _session(harness, description, worktree):
    """Build one canned agent session record."""
    return AgentWorktreeSession(
        session=f"acc-{harness}-1",
        harness=harness,
        description=description,
        project="Alpha",
        worktree=worktree,
    )


def test_rows_tag_the_agent_running_in_each_worktree(tmp_path):
    controller, _overlay, _store = _setup(tmp_path)
    controller._worktree_session_cache = _StubSessionCache(
        {
            "alpha-wt-feat": (
                _session("claude", "Add worktree session rows", "alpha-wt-feat"),
            )
        }
    )

    _press(controller, ecodes.KEY_W, alt=True)
    plain, _markup = notes_overlay_markup(controller._render_worktree_diff())

    # The tagged checkout names its harness inline; the header counts agents.
    feat_row = next(line for line in plain.splitlines() if "alpha-wt-feat" in line)
    assert "⟳ claude" in feat_row
    assert "⟳ 1 agent" in plain.splitlines()[0]
    # Untagged checkouts stay unchanged.
    beta_row = next(line for line in plain.splitlines() if "beta" in line)
    assert "⟳" not in beta_row


def test_selected_row_shows_the_agent_task_description(tmp_path):
    controller, _overlay, _store = _setup(tmp_path)
    controller._worktree_session_cache = _StubSessionCache(
        {"alpha": (_session("codex", "Fix the digit filter", "alpha"),)}
    )

    _press(controller, ecodes.KEY_W, alt=True)
    plain, _markup = notes_overlay_markup(controller._render_worktree_diff())

    # The cursor starts on the first checkout ("alpha"), so its task shows.
    assert "↳ codex: Fix the digit filter" in plain

    # Moving off it hides the detail line again.
    _press(controller, ecodes.KEY_DOWN)
    plain_after, _ = notes_overlay_markup(controller._render_worktree_diff())
    assert "↳ codex: Fix the digit filter" not in plain_after
    assert "⟳ codex" in plain_after


def test_long_descriptions_are_clipped(tmp_path):
    controller, _overlay, _store = _setup(tmp_path)
    controller._worktree_session_cache = _StubSessionCache(
        {"alpha": (_session("claude", "x" * 200, "alpha"),)}
    )

    _press(controller, ecodes.KEY_W, alt=True)
    plain, _markup = notes_overlay_markup(controller._render_worktree_diff())

    detail = next(line for line in plain.splitlines() if "↳" in line)
    assert detail.endswith("…")
    # Clipped, but allowed to run wide now that the menu holds the full screen.
    assert 80 < len(detail) < 140


def _many_rows(count):
    """Return ``count`` synthetic dirty checkout rows in 20-row project groups."""
    rows = []
    for index in range(count):
        project = f"P{index // 20}"
        rows.append(
            WorktreeBreakdownRow(
                project_name=project,
                project_id=project,
                sessions=(),
                entry=WorktreeDiff(
                    path=f"/repo/{index}",
                    label=f"wt-{index}",
                    branch="master",
                    is_main=index % 3 == 0,
                    stat=DiffStat(added=index, removed=1),
                ),
            )
        )
    return rows


def test_breakdown_fills_the_screen_height(tmp_path):
    controller, _overlay, _store = _setup(tmp_path)
    _press(controller, ecodes.KEY_W, alt=True)
    controller._max_visible_rows = 40
    controller._worktree_diff_rows = _many_rows(60)

    plain, _markup = notes_overlay_markup(controller._render_worktree_diff())
    checkouts = [line for line in plain.splitlines() if " wt-" in line]

    # Far more than the old fixed 10-row window, and still within the screen.
    assert len(checkouts) > 20
    assert len(plain.splitlines()) <= 40


def test_breakdown_keeps_the_hint_row_on_a_short_screen(tmp_path):
    controller, _overlay, _store = _setup(tmp_path)
    _press(controller, ecodes.KEY_W, alt=True)
    controller._max_visible_rows = 14
    controller._worktree_diff_rows = _many_rows(60)

    plain, _markup = notes_overlay_markup(controller._render_worktree_diff())
    lines = plain.splitlines()

    assert "↑↓" in lines[-1]
    assert len(lines) <= 14


def test_breakdown_emits_the_full_width_rule(tmp_path):
    """The breakdown ships a rule payload so it renders screen-wide."""
    controller, _overlay, _store = _setup(tmp_path)
    _press(controller, ecodes.KEY_W, alt=True)
    controller._worktree_diff_rows = _many_rows(3)

    body = controller._render_worktree_diff()

    assert body.split("\n")[1] == FULL_WIDTH_RULE_MARKER


def test_full_width_rule_expands_to_the_measured_width():
    """The helper turns the marker into a rule exactly the budget wide."""
    rendered = format_notes_overlay_text(f"head\n{FULL_WIDTH_RULE_MARKER}\ntail", 120)
    rule = rendered.split("\n")[1]

    assert rule == "─" * 120
    assert rendered.split("\n")[0] == "head"
