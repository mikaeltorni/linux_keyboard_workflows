"""Tests for test_notes_mode: resolve scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_resolve_default_project_checkout_maps_shared_worktree_to_main(tmp_path):
    """A path under ``.worktrees`` resolves to the repository main checkout."""
    main, worktree, _projects = _git_repo_with_shared_worktree(tmp_path)
    assert resolve_default_project_checkout(str(main)) == str(main)
    assert resolve_default_project_checkout(str(worktree)) == str(main)
    assert main_checkout_for_path(str(worktree)) == str(main)




def test_resolve_agent_path_prefers_main_checkout_without_agent_worktree(tmp_path):
    """Tagged project path launches at the main checkout when no WIP is set."""
    main, _worktree, projects = _git_repo_with_shared_worktree(tmp_path)
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("launch me")
    project = store.add_project("Demo", (10, 20, 30))
    store.set_project_path(project.id, str(main))
    store.set_project_at(0, project.id)
    translator = MagicMock()
    translator.keycode_to_char.side_effect = _TYPING_KEYS.get
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    controller = NotesModeController(
        store=store,
        translator=translator,
        overlay=RecordingOverlay(),
        projects_root=str(projects),
        agent_launcher=MagicMock(),
    )
    entry = store.read_entries_sorted()[0]
    assert entry.agent_worktree is None
    assert controller._resolve_agent_path_for_note(entry) == str(main)




def test_resolve_agent_path_normalizes_project_path_under_worktrees(tmp_path):
    """A project tagged with a ``.worktrees`` path still launches at main."""
    main, worktree, projects = _git_repo_with_shared_worktree(tmp_path)
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("normalize me")
    project = store.add_project("Demo", (10, 20, 30))
    # Simulate a mistaken tag pointing at a linked worktree under the store.
    store.set_project_path(project.id, str(worktree))
    store.set_project_at(0, project.id)
    translator = MagicMock()
    translator.keycode_to_char.side_effect = _TYPING_KEYS.get
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    controller = NotesModeController(
        store=store,
        translator=translator,
        overlay=RecordingOverlay(),
        projects_root=str(projects),
        agent_launcher=MagicMock(),
    )
    entry = store.read_entries_sorted()[0]
    assert controller._resolve_agent_path_for_note(entry) == str(main)




def test_resolve_agent_path_keeps_explicit_agent_worktree(tmp_path):
    """Shift+W ``agent_worktree`` still overrides the project main checkout."""
    main, worktree, projects = _git_repo_with_shared_worktree(tmp_path)
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("continue wip")
    project = store.add_project("Demo", (10, 20, 30))
    store.set_project_path(project.id, str(main))
    store.set_project_at(0, project.id)
    store.set_agent_worktree_at(0, str(worktree))
    translator = MagicMock()
    translator.keycode_to_char.side_effect = _TYPING_KEYS.get
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    controller = NotesModeController(
        store=store,
        translator=translator,
        overlay=RecordingOverlay(),
        projects_root=str(projects),
        agent_launcher=MagicMock(),
    )
    entry = store.read_entries_sorted()[0]
    assert entry.agent_worktree == str(worktree)
    assert controller._resolve_agent_path_for_note(entry) == str(worktree)
