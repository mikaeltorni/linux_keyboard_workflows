"""Tests for test_notes_mode: project_rename scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_project_rename_screen_accepts_a_new_name_and_preserves_identity(tmp_path):
    """Repository work uses its folder name without changing the Notes tag."""
    repo = tmp_path / "oldname"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-b", "main"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.name", "Rename Test"], check=True
    )
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.email", "rename@example.invalid"],
        check=True,
    )
    (repo / "README.md").write_text("oldname project\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "README.md"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "commit", "-m", "chore: baseline"], check=True
    )
    workers = []
    controller, overlay, store = _controller(
        tmp_path,
        notes=["task"],
        project_rename_thread_runner=workers.append,
        notes_backup=lambda path: create_notes_backup(
            path, backup_dir=tmp_path / "backups"
        ),
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "unrelated label")
    project = store.read_projects()[0]
    store.set_project_path(project.id, str(repo))
    controller._projects = store.read_projects()

    controller._enter_project_rename(project.id)

    assert controller.mode == "project_rename"
    assert "rename repository" in overlay.last_update().lower()
    assert "notes tag: unrelated label (unchanged)" in overlay.last_update()
    assert "oldname" in overlay.last_update()
    assert str(repo) in overlay.last_update()
    _type(controller, "newname")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert len(workers) == 1
    assert store.read_projects()[0].name == "unrelated label"
    assert (repo / "README.md").read_text(encoding="utf-8") == "oldname project\n"

    workers.pop()()
    controller.handle(_event(ecodes.KEY_F5), shift_down=set())

    renamed = store.read_projects()[0]
    assert renamed.id == project.id
    assert renamed.name == "unrelated label"
    assert renamed.path == str(tmp_path / "newname")
    backups = list((tmp_path / "backups").glob("notes-*.json"))
    assert len(backups) == 1
    assert json.loads(backups[0].read_text(encoding="utf-8"))["projects"][0]["path"] == str(repo)
    assert controller.mode == "project"
    assert not repo.exists()
    assert (tmp_path / "newname" / "README.md").read_text(encoding="utf-8") == "newname project\n"
    assert subprocess.run(
        ["git", "-C", str(tmp_path / "newname"), "rev-list", "--count", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip() == "2"




def test_project_rename_screen_rejects_blank_and_esc_cancels(tmp_path):
    """Blank Enter stays in the editor, while Esc leaves without mutation."""
    workers = []
    controller, overlay, store = _controller(
        tmp_path,
        notes=["task"],
        project_rename_thread_runner=workers.append,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "oldname")
    project = store.read_projects()[0]

    controller._enter_project_rename(project.id)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "project_rename"
    assert store.read_projects()[0].name == "oldname"
    assert workers == []

    _type(controller, "discardedname")
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "project"
    assert store.read_projects()[0].name == "oldname"
    assert "oldname" in overlay.last_update()
