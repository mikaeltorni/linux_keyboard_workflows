"""Unit tests for In Progress Kitty edge-outline color + sync helpers.

Drives the shipped builders and sync planner — not a reimplementation.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from src.notes.kitty_outline import (
    ALL_DESKTOPS,
    MIN_VISIBLE_OPACITY,
    OUTLINE_OPACITY,
    OUTLINE_THICKNESS,
    OutlineColor,
    OutlineFrameController,
    OutlineNoteInput,
    OutlineSpec,
    build_frame_remove_line,
    build_frame_upsert_line,
    build_outline_commands,
    build_outline_spec,
    edge_strip_rects,
    opacity_is_visibly_present,
    outline_visible_on_workspace,
    plan_outline_sync,
    resolve_outline_color,
    sync_kitty_outlines,
)
from src.overlay.notes_display import AGENT_PHASE_BADGE_COLORS


def test_resolve_outline_color_status_phase_beats_project():
    """Border must track agent status, not stay locked to project color."""
    color = resolve_outline_color(project_color=(10, 20, 30), phase="RUNNING")
    assert isinstance(color, OutlineColor)
    assert color.source == "phase"
    assert color.hex_rgb == AGENT_PHASE_BADGE_COLORS["RUNNING"]
    assert color.rgb != (10, 20, 30)
    assert opacity_is_visibly_present(color.opacity)
    assert color.opacity >= MIN_VISIBLE_OPACITY
    assert OUTLINE_THICKNESS >= 4


def test_resolve_outline_color_changes_with_each_status_phase():
    seen: set[str] = set()
    for phase, expected_hex in AGENT_PHASE_BADGE_COLORS.items():
        color = resolve_outline_color(project_color=(1, 2, 3), phase=phase)
        assert color.source == "phase"
        assert color.hex_rgb == expected_hex
        seen.add(color.hex_rgb)
    # Distinct phases produce distinct border colors (except intentional dupes).
    assert AGENT_PHASE_BADGE_COLORS["RUNNING"] in seen
    assert AGENT_PHASE_BADGE_COLORS["DONE"] in seen
    assert AGENT_PHASE_BADGE_COLORS["ATTN"] in seen
    assert color.opacity == pytest.approx(OUTLINE_OPACITY, abs=0.05)


def test_resolve_outline_color_uses_project_when_phase_missing():
    color = resolve_outline_color(project_color=(10, 20, 30), phase=None)
    assert color.source == "project"
    assert color.rgb == (10, 20, 30)


def test_resolve_outline_color_unknown_phase_uses_unknown_palette():
    color = resolve_outline_color(project_color=None, phase="NOT_A_REAL_PHASE")
    assert color.hex_rgb == AGENT_PHASE_BADGE_COLORS["UNKNOWN"]
    assert color.source == "phase"


def test_build_outline_spec_is_edge_only_semi_transparent_no_geometry():
    color = resolve_outline_color(project_color=(255, 0, 0), phase=None)
    spec = build_outline_spec("note-1", color)
    assert isinstance(spec, OutlineSpec)
    assert spec.note_id == "note-1"
    assert spec.edge_only is True
    assert opacity_is_visibly_present(spec.opacity)
    assert spec.changes_geometry is False
    assert spec.action == "apply"
    assert "resize" not in spec.as_dict()
    assert "move" not in spec.as_dict()
    assert spec.color is not None
    # Full identity RGB for secondary kitty borders; true alpha is the
    # GTK edge-frame helper (see build_frame_upsert_line).
    assert spec.color.hex_rgb == "ff0000"
    assert spec.color.css_hex.lower() == "#ff0000"


def test_build_outline_commands_edge_only_no_resize_or_move():
    color = resolve_outline_color(project_color=(0, 128, 255), phase="RUNNING")
    spec = build_outline_spec("note-abc", color)
    commands = build_outline_commands(spec, listen_on="unix:@test-kitty")
    assert commands, "expected at least one kitty remote-control command"
    joined = "\n".join(" ".join(cmd.argv) for cmd in commands)
    assert "resize-os-window" not in joined
    assert "resize-window" not in joined
    assert "set_desktop" not in joined
    assert "windowmove" not in joined
    assert "windowsize" not in joined
    assert "move-window" not in joined
    assert "set-colors" in joined
    # Without --configured, kitty accepts border args with rc=0 but does not
    # apply them (get-colors stays at defaults). Require the shipped flag.
    assert "--configured" in joined
    assert "active_border_color=" in joined
    assert "inactive_border_color=" in joined
    assert "set-spacing" in joined
    assert "margin=" in joined
    assert "env:PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID=note-abc" in joined
    assert "--to" in joined
    assert "unix:@test-kitty" in joined
    color_cmds = [c for c in commands if c.action in {"apply_colors", "clear_colors"}]
    assert color_cmds
    for c in color_cmds:
        assert "--configured" in c.argv
    # No geometry-changing verbs in structured action tags either.
    for cmd in commands:
        assert cmd.changes_geometry is False
        assert cmd.action in {"apply_colors", "apply_margin", "clear_colors", "clear_margin"}


def test_build_clear_outline_commands_reset_edge_only():
    spec = build_outline_spec("note-gone", color=None)
    assert spec.action == "clear"
    commands = build_outline_commands(spec, listen_on="unix:@test-kitty")
    joined = "\n".join(" ".join(cmd.argv) for cmd in commands)
    assert "set-spacing" in joined
    assert "margin=0" in joined or "margin=default" in joined
    assert "resize" not in joined
    assert "env:PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID=note-gone" in joined
    clear_color = [c for c in commands if c.action == "clear_colors"]
    assert clear_color and "--configured" in clear_color[0].argv


def test_build_outline_commands_include_configured_flag_for_real_apply():
    """Shipped set-colors argv must include --configured or borders are a no-op."""
    color = resolve_outline_color(project_color=(0xD6, 0x6A, 0x4B), phase="RUNNING")
    spec = build_outline_spec("live-note", color)
    commands = build_outline_commands(
        spec,
        kitty="/usr/bin/kitty",
        listen_on="unix:@agent-command-center-kitty-1",
        window_id="1",
    )
    apply = next(c for c in commands if c.action == "apply_colors")
    assert apply.argv[:3] == ["/usr/bin/kitty", "@", "--to"]
    assert "--configured" in apply.argv
    # Position: set-colors then --configured before color assignments.
    sc = apply.argv.index("set-colors")
    conf = apply.argv.index("--configured")
    color_idx = next(i for i, a in enumerate(apply.argv) if a.startswith("active_border_color="))
    assert sc < conf < color_idx
    assert apply.argv[color_idx] == f"active_border_color={color.css_hex}"


def test_plan_outline_sync_updates_color_and_clears_unlinked():
    running = resolve_outline_color(None, "RUNNING")
    done = resolve_outline_color(None, "DONE")
    project = resolve_outline_color((1, 2, 3), "RUNNING")

    # Initial apply for two notes.
    plan = plan_outline_sync(
        desired={"n1": running, "n2": project},
        applied={},
    )
    assert set(plan.to_apply) == {"n1", "n2"}
    assert plan.to_clear == []

    # Phase change updates n1; n2 unchanged; n3 gone → clear.
    plan2 = plan_outline_sync(
        desired={"n1": done, "n2": project},
        applied={"n1": running.fingerprint(), "n2": project.fingerprint(), "n3": running.fingerprint()},
    )
    assert plan2.to_apply == {"n1": done}
    assert plan2.to_clear == ["n3"]
    assert "n2" not in plan2.to_apply


def test_sync_kitty_outlines_applies_updates_and_clears_via_injectable_runner():
    calls: list[list[str]] = []
    logger = MagicMock()

    def run(argv, **_kwargs):
        calls.append(list(argv))
        result = MagicMock()
        result.returncode = 0
        result.stdout = ""
        result.stderr = ""
        return result

    state: dict[str, str] = {}
    notes = [
        OutlineNoteInput(note_id="live", project_color=(200, 100, 50)),
        OutlineNoteInput(note_id="phase-only", project_color=None),
    ]
    phases = {"live": "RUNNING", "phase-only": "ATTN"}

    applied = sync_kitty_outlines(
        notes=notes,
        phases=phases,
        applied=state,
        run=run,
        which=lambda name: "/usr/bin/kitty" if name == "kitty" else None,
        listen_on="unix:@outline-test",
        logger=logger,
    )
    assert "live" in applied
    assert "phase-only" in applied
    assert calls, "expected remote-control invocations"
    assert all("resize" not in " ".join(c) for c in calls)

    # Phase change for phase-only → re-apply that note only.
    calls.clear()
    phases2 = {"live": "RUNNING", "phase-only": "DONE"}
    applied2 = sync_kitty_outlines(
        notes=notes,
        phases=phases2,
        applied=applied,
        run=run,
        which=lambda name: "/usr/bin/kitty" if name == "kitty" else None,
        listen_on="unix:@outline-test",
        logger=logger,
    )
    assert applied2["phase-only"] != applied["phase-only"]
    assert any("note-only" in " ".join(c) or "phase-only" in " ".join(c) for c in calls)

    # Unlink / leave In Progress → clear.
    calls.clear()
    applied3 = sync_kitty_outlines(
        notes=[],
        phases={},
        applied=applied2,
        run=run,
        which=lambda name: "/usr/bin/kitty" if name == "kitty" else None,
        listen_on="unix:@outline-test",
        logger=logger,
    )
    assert applied3 == {}
    clear_joined = "\n".join(" ".join(c) for c in calls)
    assert "margin=0" in clear_joined or "margin=default" in clear_joined


def test_sync_kitty_outlines_logs_failures_without_raising():
    logger = MagicMock()

    def run(_argv, **_kwargs):
        raise OSError("connection refused")

    applied = sync_kitty_outlines(
        notes=[OutlineNoteInput(note_id="x", project_color=None)],
        phases={"x": "RUNNING"},
        applied={},
        run=run,
        which=lambda name: "/usr/bin/kitty" if name == "kitty" else None,
        listen_on="unix:@missing",
        logger=logger,
    )
    # Fingerprint still recorded only on success — failure leaves state unchanged
    # so the next poll retries, and logger was used.
    assert applied == {}
    assert logger.warn.called or logger.error.called


def test_sync_clear_treats_no_matching_window_as_success():
    """When the Kitty is already gone, clear must drop the applied fingerprint."""
    logger = MagicMock()

    def run(_argv, **_kwargs):
        result = MagicMock()
        result.returncode = 1
        result.stdout = ""
        result.stderr = "No matches for the specified match criteria"
        return result

    previous = {"gone-note": "phase:e6c200:0.50:#737100"}
    applied = sync_kitty_outlines(
        notes=[],
        phases={},
        applied=previous,
        run=run,
        which=lambda name: "/usr/bin/kitty" if name == "kitty" else None,
        listen_on="unix:@outline-test",
        logger=logger,
    )
    assert applied == {}


def test_sync_live_targets_skips_dead_default_listen_without_spam():
    """When targets=[] (live resolve found nothing), never hit the dead default socket."""
    calls: list[list[str]] = []

    def run(argv, **_kwargs):
        calls.append(list(argv))
        result = MagicMock()
        result.returncode = 1
        result.stderr = "Error: dial unix @agent-command-center-kitty: connect: connection refused"
        result.stdout = ""
        return result

    applied = sync_kitty_outlines(
        notes=[OutlineNoteInput(note_id="lonely", project_color=(1, 2, 3))],
        phases={"lonely": "RUNNING"},
        applied={},
        targets=[],  # live path: resolved empty
        run=run,
        which=lambda name: "/usr/bin/kitty" if name == "kitty" else None,
        listen_on="unix:@agent-command-center-kitty",
        logger=MagicMock(),
    )
    assert applied == {}
    assert calls == [], "must not dial the shared dead default listen socket"


def test_sync_kitty_outlines_skips_when_kitty_missing():
    logger = MagicMock()
    calls: list[list[str]] = []

    applied = sync_kitty_outlines(
        notes=[OutlineNoteInput(note_id="x", project_color=(1, 1, 1))],
        phases={"x": "RUNNING"},
        applied={},
        run=lambda *a, **k: calls.append(a) or MagicMock(returncode=0),
        which=lambda _name: None,
        logger=logger,
    )
    assert applied == {}
    assert calls == []


def test_sync_skips_in_progress_notes_without_linked_phase():
    """Unlinked In Progress notes must not get outline commands."""
    calls: list[list[str]] = []

    def run(argv, **_kwargs):
        calls.append(list(argv))
        result = MagicMock()
        result.returncode = 0
        result.stdout = ""
        result.stderr = ""
        return result

    applied = sync_kitty_outlines(
        notes=[
            OutlineNoteInput(note_id="linked", project_color=(1, 2, 3)),
            OutlineNoteInput(note_id="unlinked", project_color=(9, 9, 9)),
        ],
        phases={"linked": "RUNNING"},
        applied={},
        run=run,
        which=lambda name: "/usr/bin/kitty" if name == "kitty" else None,
        listen_on="unix:@outline-test",
        logger=MagicMock(),
    )
    assert "linked" in applied
    assert "unlinked" not in applied
    joined = "\n".join(" ".join(c) for c in calls)
    assert "linked" in joined
    assert "unlinked" not in joined


def test_outline_notes_from_stores_uses_project_color():
    from src.notes.kitty_outline import outline_notes_from_stores

    class _Project:
        def __init__(self, id_, color):
            self.id = id_
            self.color = color

    class _Entry:
        def __init__(self, id_, project):
            self.id = id_
            self.project = project

    class _Notes:
        def read_projects(self):
            return [_Project("p1", (11, 22, 33))]

    class _InProgress:
        def read_entries_sorted(self):
            return [_Entry("n1", "p1"), _Entry("n2", None)]

    notes = outline_notes_from_stores(_Notes(), _InProgress())
    assert notes == [
        OutlineNoteInput(note_id="n1", project_color=(11, 22, 33)),
        OutlineNoteInput(note_id="n2", project_color=None),
    ]


def test_agent_monitor_runner_does_not_own_outline_sync_io():
    """poll_once must not apply Kitty outlines — ACC owns outline lifecycle."""
    from datetime import datetime, timezone

    from src.agent_monitor.runner import AgentMonitorRunner

    class _Outline:
        def __init__(self):
            self.calls: list[dict] = []

        def sync(self, **kwargs):
            self.calls.append(kwargs)

    outline = _Outline()
    runner = AgentMonitorRunner(
        list_tmux_sessions=lambda: [],
        read_state=lambda: {"agents": {}},
        read_registry=lambda: [],
        read_handoff_notes=lambda: [],
        outline_sync=outline,
        logger=MagicMock(),
    )
    runner.poll_once(now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    assert outline.calls == [], "PA must not drive outline I/O after ACC ownership"


def test_resolve_kitty_targets_for_tmux_uses_client_environ():
    from src.notes.kitty_outline import resolve_kitty_targets_for_tmux

    def run(argv, **_kwargs):
        result = MagicMock()
        result.returncode = 0
        # list-clients for session acc-x returns pid 42
        if "list-clients" in argv:
            result.stdout = "42\n"
        else:
            result.stdout = ""
        result.stderr = ""
        return result

    targets = resolve_kitty_targets_for_tmux(
        {"note-1": "acc-x"},
        run=run,
        which=lambda name: f"/bin/{name}",
        environ_for=lambda pid: {
            "KITTY_WINDOW_ID": "7",
            "KITTY_LISTEN_ON": "unix:@agent-command-center-kitty-99",
        }
        if pid == 42
        else {},
    )
    assert len(targets) == 1
    assert targets[0].note_id == "note-1"
    assert targets[0].window_id == "7"
    assert targets[0].listen_on == "unix:@agent-command-center-kitty-99"


def test_build_outline_commands_prefer_window_id_match():
    color = resolve_outline_color((10, 20, 30), "RUNNING")
    spec = build_outline_spec("note-x", color)
    commands = build_outline_commands(
        spec,
        listen_on="unix:@agent-command-center-kitty-1",
        window_id="3",
    )
    joined = "\n".join(" ".join(c.argv) for c in commands)
    assert "id:3" in joined
    assert "env:PHRASE_AUTOMATION" not in joined
    assert "resize" not in joined


def test_edge_strip_rects_default_inside_for_super_t_tiles():
    """Default inside strips stay within the frame (no spill into neighbors)."""
    rects = edge_strip_rects(100, 200, 400, 300, thickness=8)
    assert set(rects) == {"top", "bottom", "left", "right"}
    assert rects["top"] == (100, 200, 400, 8)
    assert rects["bottom"] == (100, 200 + 300 - 8, 400, 8)
    assert rects["left"] == (100, 208, 8, 300 - 16)
    assert rects["right"] == (100 + 400 - 8, 208, 8, 300 - 16)
    # Fully inside frame — Super+T edge-to-edge tiles won't double-border.
    for name, (x, y, w, h) in rects.items():
        assert x >= 100 and y >= 200
        assert x + w <= 500 and y + h <= 500, name


def test_edge_strip_rects_outside_mode_still_available():
    rects = edge_strip_rects(100, 200, 400, 300, thickness=8, outside=True)
    assert rects["top"] == (100 - 8, 200 - 8, 400 + 16, 8)


def test_edge_strip_rects_inside_mode_fits_client():
    rects = edge_strip_rects(100, 200, 400, 300, thickness=3, outside=False)
    assert rects["top"] == (100, 200, 400, 3)
    for _name, (x, y, w, h) in rects.items():
        assert x >= 100
        assert y >= 200
        assert x + w <= 500
        assert y + h <= 500


def test_post_tile_client_extents_strips_hug_visible_window():
    """Post-Super+T: outline uses client+titlebar, not shadow parent box."""
    from src.notes.kitty_outline import frame_geometry_from_client_and_extents

    # Live: client abs (1280, 2197) size 1280x1019, extents top=37 only.
    # Parent shadow box was (1266, 2148, 1308, 1085) — too loose.
    frame = frame_geometry_from_client_and_extents(
        1280, 2197, 1280, 1019, left=0, right=0, top=37, bottom=0
    )
    assert frame == (1280, 2160, 1280, 1056)
    assert frame != (1266, 2148, 1308, 1085)
    rects = edge_strip_rects(*frame, thickness=8, outside=False)
    assert rects["top"] == (1280, 2160, 1280, 8)
    assert rects["right"][0] == 1280 + 1280 - 8
    # Inside: no spill past the visible box into the neighbor tile.
    outside = edge_strip_rects(*frame, thickness=8, outside=True)
    assert rects["right"][0] < outside["right"][0]


def test_geometry_delta_large_detects_super_t_jump():
    from src.notes.kitty_outline import geometry_delta_large

    pre = (4350, 4001, 1308, 1085)
    post = (1266, 2148, 1308, 1085)  # Super+T re-grid
    assert geometry_delta_large(pre, post) is True
    assert geometry_delta_large(post, post) is False
    assert geometry_delta_large(post, (1266, 2148, 1308, 1090), threshold_px=8) is False
    assert geometry_delta_large(None, post) is True


def test_create_strip_source_does_not_map_before_place():
    """Regression: early mapping left 1×1 weird dots during Super+T."""
    from pathlib import Path

    src = Path("src/notes/kitty_outline_helper.py").read_text(encoding="utf-8")
    # create_strip must not map; only place() may map (via XMapWindow).
    create_fn = src.split("def create_strip", 1)[1].split("\n    def ", 1)[0]
    assert "XMapWindow" not in create_fn
    assert "XMapRaised" not in create_fn
    # OutlineFrameHost.place uses inside strips (outside=False) for Super+T.
    host_place = src.split("class OutlineFrameHost", 1)[1]
    assert "outside=False" in host_place


def test_strips_are_not_globally_raised_above_other_windows():
    """Outlines must not show through windows covering the terminal.

    Regression: strips were XMapRaised with _NET_WM_STATE_ABOVE, painting
    them over *every* window. A later sibling-restack fix still bled through
    because mutter restacks toplevels independently. Strips must instead be
    reparented *into* the terminal's frame so they clip and stack with it.
    """
    from pathlib import Path

    src = Path("src/notes/kitty_outline_helper.py").read_text(encoding="utf-8")
    # No global raise anywhere and no always-on-top EWMH state (the atom is
    # interned from a bytes literal; prose may still mention it).
    assert "XMapRaised" not in src
    assert 'b"_NET_WM_STATE_ABOVE"' not in src
    # No sibling-restack machinery either — that approach was insufficient.
    assert "restack_above" not in src
    assert "XConfigureWindow" not in src
    # place() reparents into the frame, then maps.
    place_fn = src.split("def place(\n        self,\n        win: int", 1)[1]
    place_fn = place_fn.split("\n    def ", 1)[0]
    assert "XMapWindow" in place_fn
    assert "self.reparent(win, parent" in place_fn
    # OutlineFrameHost.place resolves the terminal's frame as the parent and
    # converts strip coordinates to frame-relative before placing.
    host_place = src.split("class OutlineFrameHost", 1)[1]
    assert "toplevel_ancestor" in host_place
    assert "window_geometry(parent)" in host_place
    assert "sx - offset[0], sy - offset[1]" in host_place


def test_resolve_toplevel_ancestor_walks_to_child_of_root():
    """Client → frame chain resolves to the child-of-root frame window."""
    from src.notes.kitty_outline import resolve_toplevel_ancestor

    root = 0x1
    # Mutter-style reparenting: client 0x3e0000e under frame 0x800031.
    parents = {0x3E0000E: 0x800031, 0x800031: root}
    assert (
        resolve_toplevel_ancestor(0x3E0000E, root, parents.get) == 0x800031
    )
    # A direct root child is its own top-level ancestor.
    assert resolve_toplevel_ancestor(0x800031, root, parents.get) == 0x800031


def test_resolve_toplevel_ancestor_handles_failures_and_cycles():
    from src.notes.kitty_outline import resolve_toplevel_ancestor

    root = 0x1
    # Failed / missing parent lookups resolve to None (map-only fallback).
    assert resolve_toplevel_ancestor(0x5, root, lambda _w: None) is None
    assert resolve_toplevel_ancestor(0x5, root, lambda _w: 0) is None
    assert resolve_toplevel_ancestor(0, root, {}.get) is None
    assert resolve_toplevel_ancestor(root, root, {}.get) is None
    # Cycle in the parent chain terminates via the depth guard.
    cyclic = {0x5: 0x6, 0x6: 0x5}
    assert resolve_toplevel_ancestor(0x5, root, cyclic.get) is None


def test_edge_strip_rects_zero_size_returns_empty():
    assert edge_strip_rects(0, 0, 0, 0, thickness=8) == {}


def test_outline_visible_only_on_terminal_workspace():
    """Strips must not follow the user across virtual desktops."""
    assert outline_visible_on_workspace(3, 3) is True
    assert outline_visible_on_workspace(3, 0) is False
    assert outline_visible_on_workspace(0, 3) is False
    # Sticky / all-desktops terminals keep their outline everywhere.
    assert outline_visible_on_workspace(ALL_DESKTOPS, 2) is True
    # Unknown desktop degrades to show (missing xdotool must not blank outlines).
    assert outline_visible_on_workspace(None, 1) is True
    assert outline_visible_on_workspace(1, None) is True
    assert outline_visible_on_workspace(None, None) is True


def test_frame_geometry_from_parent_matches_wm_frame():
    """Parent Absolute/Width/Height is the true OS frame box."""
    from src.notes.kitty_outline import frame_geometry_from_parent

    # Live Mutter sample for Kitty client 0x3e0000e → parent 0x800031
    assert frame_geometry_from_parent(4350, 4001, 1308, 1085) == (
        4350,
        4001,
        1308,
        1085,
    )


def test_frame_geometry_from_xwininfo_uses_abs_minus_rel_origin():
    """On this WM Absolute is *client* root pos; frame origin is abs − rel."""
    from src.notes.kitty_outline import frame_geometry_from_xwininfo

    # Live sample: client abs (4364, 4050) rel (14, 49) size 1280x1019
    # parent frame: (4350, 4001, 1308, 1085)
    x, y, w, h = frame_geometry_from_xwininfo(
        absolute_x=4364,
        absolute_y=4050,
        relative_x=14,
        relative_y=49,
        width=1280,
        height=1019,
        right_extent=14,  # parent_w - (w + left) = 1308 - 1294
        bottom_extent=17,  # parent_h - (h + top) = 1085 - 1068
    )
    assert (x, y) == (4350, 4001)
    assert (w, h) == (1308, 1085)
    # Must NOT treat Absolute as frame origin (the previous bug).
    wrong = (4364, 4050, 1280 + 14, 1019 + 49)
    assert (x, y, w, h) != wrong


def test_frame_geometry_from_client_and_extents():
    from src.notes.kitty_outline import frame_geometry_from_client_and_extents

    assert frame_geometry_from_client_and_extents(
        100, 200, 400, 300, left=0, right=0, top=37, bottom=0
    ) == (100, 163, 400, 337)


def test_outline_poll_seconds_tracks_highest_refresh():
    from src.notes.kitty_outline import (
        outline_poll_seconds,
        parse_xrandr_max_refresh_hz,
    )

    sample = """
DP-1 connected 3840x2160+0+0
   3840x2160     59.98*+
DP-3 connected primary 3840x2160+0+2160
   3840x2160    119.98*+
"""
    hz = parse_xrandr_max_refresh_hz(sample)
    assert hz == pytest.approx(119.98, abs=0.01)
    interval = outline_poll_seconds(hz)
    assert interval == pytest.approx(1.0 / 119.98, abs=1e-4)
    # Clamped band.
    assert outline_poll_seconds(1000) == pytest.approx(1.0 / 144.0)
    assert outline_poll_seconds(10) == pytest.approx(1.0 / 30.0)


def test_geometry_uses_client_plus_extents_not_shadow_parent(monkeypatch):
    """Injected xwininfo + xprop extents: hug visible window, ignore parent."""
    import subprocess
    from types import SimpleNamespace

    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(stdout=""),
    )
    from src.notes import kitty_outline_helper as helper

    client = (
        "Absolute upper-left X:  1280\n"
        "Absolute upper-left Y:  2197\n"
        "Relative upper-left X:  14\n"
        "Relative upper-left Y:  49\n"
        "Width: 1280\n"
        "Height: 1019\n"
    )
    extents = "_NET_FRAME_EXTENTS(CARDINAL) = 0, 0, 37, 0\n"
    # Shadow parent would be (1266, 2148, 1308, 1085) — must not win.
    parent = (
        "Absolute upper-left X:  1266\n"
        "Absolute upper-left Y:  2148\n"
        "Width: 1308\n"
        "Height: 1085\n"
    )
    tree = '  Parent window id: 0xabc "Kitty"\n'

    def fake_run(argv, **kwargs):
        cmd = " ".join(str(a) for a in argv)
        result = type("R", (), {})()
        result.returncode = 0
        result.stderr = ""
        if "_NET_FRAME_EXTENTS" in cmd:
            result.stdout = extents
        elif "-tree" in cmd:
            result.stdout = tree
        elif "0xabc" in cmd:
            result.stdout = parent
        else:
            result.stdout = client
        return result

    monkeypatch.setattr(helper.subprocess, "run", fake_run)
    monkeypatch.setattr(helper.shutil, "which", lambda name: f"/bin/{name}")
    geom = helper.read_window_geometry(99)
    assert geom == (1280, 2160, 1280, 1056)
    assert geom != (1266, 2148, 1308, 1085)
    assert geom != (1280, 2197, 1280, 1019)


def test_outline_select_timeout_never_exceeds_poll_interval():
    """Idle select wait must not impose a 50ms floor over a ~8ms poll."""
    from src.notes.kitty_outline import (
        OUTLINE_SELECT_MIN_TIMEOUT,
        outline_poll_seconds,
        outline_select_timeout,
    )

    poll = outline_poll_seconds(119.98)
    assert poll < 0.05  # otherwise this regression test is vacuous
    # Just after a poll: wait almost a full interval.
    just_polled = outline_select_timeout(poll, 0.0)
    assert just_polled <= poll
    assert just_polled == pytest.approx(poll, abs=1e-6)
    # Mid-interval.
    mid = outline_select_timeout(poll, poll * 0.5)
    assert 0 < mid <= poll
    assert mid == pytest.approx(poll * 0.5, abs=1e-6)
    # Poll already due: tiny floor only, still ≤ poll.
    due = outline_select_timeout(poll, poll + 0.01)
    assert due <= poll
    assert due <= OUTLINE_SELECT_MIN_TIMEOUT
    # Explicitly forbid the old bug.
    assert outline_select_timeout(poll, 0.0) < 0.05


def test_build_frame_upsert_line_encodes_rgba_and_thickness():
    # No phase → project RGB is encoded; with phase, status RGB would win.
    color = resolve_outline_color((214, 106, 75), None)
    line = build_frame_upsert_line("note-1", 62914574, color, thickness=OUTLINE_THICKNESS)
    parts = line.split()
    assert parts[0] == "UPSERT"
    assert parts[1] == "note-1"
    assert parts[2] == "62914574"
    assert parts[3:6] == ["214", "106", "75"]
    assert float(parts[6]) == pytest.approx(OUTLINE_OPACITY, abs=0.05)
    assert opacity_is_visibly_present(float(parts[6]))
    assert parts[7] == str(OUTLINE_THICKNESS)
    assert int(parts[7]) >= 4
    assert "resize" not in line
    # Status path encodes phase badge RGB (RUNNING = e6c200).
    status = resolve_outline_color((214, 106, 75), "RUNNING")
    status_line = build_frame_upsert_line("note-1", 1, status)
    assert status_line.split()[3:6] == ["230", "194", "0"]


def test_build_frame_remove_line():
    assert build_frame_remove_line("abc") == "REMOVE abc"


def test_outline_frame_controller_sync_desired_writes_protocol():
    writes: list[str] = []

    class _Stdin:
        def write(self, data: str) -> int:
            writes.append(data)
            return len(data)

        def flush(self) -> None:
            return None

    class _Proc:
        def __init__(self):
            self.stdin = _Stdin()
            self.pid = 1

        def poll(self):
            return None

    controller = OutlineFrameController(spawn=lambda: _Proc(), logger=MagicMock())
    color = resolve_outline_color((10, 20, 30), "RUNNING")
    controller.sync_desired({"n1": (42, color)})
    assert any(w.startswith("UPSERT n1 42") for w in writes)
    writes.clear()
    controller.sync_desired({})
    assert any(w.startswith("REMOVE n1") for w in writes)


def test_kitty_outline_sync_drives_frame_controller():
    from src.notes.kitty_outline import KittyOutlineSync, KittyOutlineTarget

    class _Frames:
        def __init__(self):
            self.desired = None

        def sync_desired(self, desired):
            self.desired = dict(desired)

    frames = _Frames()
    syncer = KittyOutlineSync(
        frame_controller=frames,  # type: ignore[arg-type]
        run=lambda *a, **k: MagicMock(returncode=0, stdout="", stderr=""),
        which=lambda name: "/usr/bin/kitty" if name == "kitty" else None,
        logger=MagicMock(),
    )
    color_note = OutlineNoteInput(note_id="n1", project_color=(1, 2, 3))
    targets = [
        KittyOutlineTarget(
            note_id="n1",
            listen_on="unix:@t",
            window_id="1",
            platform_window_id=99,
        )
    ]
    syncer.sync(
        notes=[color_note],
        phases={"n1": "RUNNING"},
        targets=targets,
    )
    assert frames.desired is not None
    assert "n1" in frames.desired
    x11_id, color = frames.desired["n1"]
    assert x11_id == 99
    # Status phase wins over project RGB.
    assert color.hex_rgb == AGENT_PHASE_BADGE_COLORS["RUNNING"]
    assert color.source == "phase"

    # Phase change recolors the border.
    frames.desired = None
    syncer.sync(
        notes=[color_note],
        phases={"n1": "DONE"},
        targets=targets,
    )
    assert frames.desired is not None
    _, color2 = frames.desired["n1"]
    assert color2.hex_rgb == AGENT_PHASE_BADGE_COLORS["DONE"]
