"""Tests for test_notes_mode: dispatch scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_dispatch_skill_launch_prepends_invocation(tmp_path):
    """A note with a dispatch skill sends the skill invocation before the task.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _store, launcher = _dispatch_ready_note(
        tmp_path, skills=["github-seo-outreach"]
    )
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True)

    launcher.assert_called_once()
    prompt = launcher.call_args.args[0][-1]
    assert prompt.startswith(skill_invocation("github-seo-outreach", "ca"))
    assert prompt.endswith("ship it" + STARTUP_SUFFIX)
    print(None)




def test_dispatch_skill_launch_keeps_night_mode_suffix(tmp_path):
    """Skill invocation leads and the night-mode suffix still trails the prompt.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _store, launcher = _dispatch_ready_note(
        tmp_path, skills=["github-seo-outreach"], night_mode=True
    )
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True)

    prompt = launcher.call_args.args[0][-1]
    assert prompt.startswith(skill_invocation("github-seo-outreach", "ca"))
    assert prompt.endswith(STARTUP_SUFFIX + NIGHT_MODE_PROMPT_SUFFIX)
    assert prompt.count(NIGHT_MODE_PROMPT_SUFFIX) == 1
    assert "ship it" in prompt
    print(None)




def test_dispatch_skill_launch_lists_every_picked_skill_in_order(tmp_path):
    """Multi-select order is preserved in the prompt preamble."""
    controller, _store, launcher = _dispatch_ready_note(
        tmp_path, skills=["github-seo-outreach", "refactoring"]
    )
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True)

    prompt = launcher.call_args.args[0][-1]
    first = prompt.index(skill_invocation("github-seo-outreach", "ca"))
    second = prompt.index(skill_invocation("refactoring", "ca"))
    assert first < second < prompt.index("ship it")




def test_dispatch_skill_picker_opens_with_z(tmp_path, monkeypatch):
    """z on a browse row opens the picker listing every catalog skill."""
    controller, overlay, _store = _picker_controller(tmp_path, monkeypatch)
    controller.handle(_event(ecodes.KEY_Z), shift_down=set())

    assert controller.mode == "dispatch_skills"
    rendered = overlay.last_update()
    assert "alpha" in rendered and "beta" in rendered and "gamma" in rendered




def test_dispatch_skill_picker_space_persists_pick_order(tmp_path, monkeypatch):
    """Space checks rows and Enter stores the picks in the order they were made."""
    controller, _overlay, store = _picker_controller(tmp_path, monkeypatch)
    controller.handle(_event(ecodes.KEY_Z), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].dispatch_skills == ["beta", "alpha"]




def test_dispatch_skill_picker_reopens_with_current_picks(tmp_path, monkeypatch):
    """Reopening the picker seeds the checked set from the note's stored skills."""
    controller, overlay, store = _picker_controller(tmp_path, monkeypatch)
    store.set_dispatch_skills_at(0, ["gamma"])
    controller.handle(_event(ecodes.KEY_Z), shift_down=set())

    assert controller._dispatch_skill_picked == ["gamma"]
    assert "1" in overlay.last_update()




def test_dispatch_skill_picker_escape_discards_changes(tmp_path, monkeypatch):
    """Esc leaves the picker without writing the toggled skills to the note."""
    controller, _overlay, store = _picker_controller(tmp_path, monkeypatch)
    controller.handle(_event(ecodes.KEY_Z), shift_down=set())
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].dispatch_skills == []




def test_dispatch_skill_picker_space_toggles_off(tmp_path, monkeypatch):
    """A second Space on the same row unchecks it instead of duplicating it."""
    controller, _overlay, store = _picker_controller(tmp_path, monkeypatch)
    controller.handle(_event(ecodes.KEY_Z), shift_down=set())
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert store.read_entries_sorted()[0].dispatch_skills == []




def test_dispatch_skill_picker_without_catalog_stays_in_browse(
    tmp_path, monkeypatch
):
    """An empty catalog folder leaves the browse list untouched."""
    controller, _overlay, _store = _picker_controller(
        tmp_path, monkeypatch, names=()
    )
    controller.handle(_event(ecodes.KEY_Z), shift_down=set())

    assert controller.mode == "view"




def test_dispatch_run_opens_without_a_note(tmp_path, monkeypatch):
    """Shift+Z opens the skill stage of the note-less dispatch picker."""
    controller, overlay, _store, _launcher = _dispatch_run_controller(
        tmp_path, monkeypatch
    )
    controller.handle(_event(ecodes.KEY_Z), shift_down={ecodes.KEY_LEFTSHIFT})

    assert controller.mode == "dispatch_prompt"
    rendered = overlay.last_update()
    assert "alpha" in rendered and "beta" in rendered




def test_dispatch_run_launches_one_agent_per_picked_project(
    tmp_path, monkeypatch
):
    """Each picked project gets its own launch in its own repository."""
    controller, _overlay, _store, launcher = _dispatch_run_controller(
        tmp_path, monkeypatch
    )
    controller.handle(_event(ecodes.KEY_Z), shift_down={ecodes.KEY_LEFTSHIFT})
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # pick alpha
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # → projects
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # → agent menu

    assert controller.mode == "agent"
    _settle_dispatch_run(controller)

    assert launcher.call_count == 2
    cwds = {call.args[1] for call in launcher.call_args_list}
    assert cwds == {
        str(tmp_path / "projects_root" / "api/svc"),
        str(tmp_path / "projects_root" / "web"),
    }
    for call in launcher.call_args_list:
        prompt = call.args[0][-1]
        assert prompt.startswith(skill_invocation("alpha", call.args[0][0]))
    assert controller.mode == "view"




def test_dispatch_run_prompt_carries_repo_and_typed_context(
    tmp_path, monkeypatch
):
    """The prompt names the target repository and appends the typed context.

    Parameters: tmp_path - isolated notes directory; monkeypatch - dependency fixture.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    controller, _overlay, _store, launcher = _dispatch_run_controller(
        tmp_path, monkeypatch
    )
    controller.handle(_event(ecodes.KEY_Z), shift_down={ecodes.KEY_LEFTSHIFT})
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # → projects
    for code in (ecodes.KEY_H, ecodes.KEY_I):  # typed into the context line
        controller.handle(_event(code), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # → agent menu
    _settle_dispatch_run(controller)

    launcher.assert_called_once()
    prompt = launcher.call_args.args[0][-1]
    assert str(tmp_path / "projects_root" / "web") in prompt
    assert prompt.endswith("hi" + STARTUP_SUFFIX)
    print(None)




def test_dispatch_run_enter_picks_the_highlighted_rows(tmp_path, monkeypatch):
    """Enter with nothing checked falls back to the row under the cursor."""
    controller, _overlay, _store, launcher = _dispatch_run_controller(
        tmp_path, monkeypatch
    )
    controller.handle(_event(ecodes.KEY_Z), shift_down={ecodes.KEY_LEFTSHIFT})
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    _settle_dispatch_run(controller)

    launcher.assert_called_once()
    assert launcher.call_args.args[0][-1].startswith(
        skill_invocation("alpha", launcher.call_args.args[0][0])
    )




def test_dispatch_run_escape_steps_back_then_leaves(tmp_path, monkeypatch):
    """Esc walks projects → skills → browse without launching anything."""
    controller, _overlay, _store, launcher = _dispatch_run_controller(
        tmp_path, monkeypatch
    )
    controller.handle(_event(ecodes.KEY_Z), shift_down={ecodes.KEY_LEFTSHIFT})
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller.mode == "dispatch_prompt"
    assert controller._dispatch_prompt_stage == "skills"

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller.mode == "view"
    assert controller._dispatch_prompt_stage is None
    launcher.assert_not_called()




def test_dispatch_run_abandoned_in_agent_menu_frees_the_next_launch(
    tmp_path, monkeypatch
):
    """Esc out of the agent menu drops the run instead of hijacking a note send.

    The pending run is flagged by ``_dispatch_prompt_stage``; leaving it set
    would make the next ordinary note launch fan out over the stale project
    picks.
    """
    controller, _overlay, _store, launcher = _dispatch_run_controller(
        tmp_path, monkeypatch
    )
    controller.handle(_event(ecodes.KEY_Z), shift_down={ecodes.KEY_LEFTSHIFT})
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # → projects
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # → agent menu

    assert controller.mode == "agent"
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller.mode == "view"
    assert controller._dispatch_prompt_stage is None
    launcher.assert_not_called()




def test_dispatch_run_without_repo_backed_projects_stays_in_browse(
    tmp_path, monkeypatch
):
    """No project carries a repository path, so there is nothing to run in."""
    skills_dir = tmp_path / "dispatchable-skills"
    (skills_dir / "alpha").mkdir(parents=True)
    (skills_dir / "alpha" / "SKILL.md").write_text(
        "---\nname: alpha\ndescription: v1.0.0 — alpha skill.\n---\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PHRASE_AUTOMATION_DISPATCH_SKILLS_DIR", str(skills_dir))
    controller, _overlay, store, _launcher, _root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    store.add_project("web", (10, 20, 30))  # tagged with no repo path
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_Z), shift_down={ecodes.KEY_LEFTSHIFT})

    assert controller.mode == "view"
