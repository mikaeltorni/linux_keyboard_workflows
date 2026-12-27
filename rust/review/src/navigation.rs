//! Review navigation under the controller lock. No routine I/O
//! on this keyboard path. The Python controller still schedules its workers.
use keyboard_workflows::trace;
use pyo3::prelude::*;
use pyo3::types::{IntoPyDict, PyDict, PyTuple};

type Object<'py> = Bound<'py, PyAny>;

/// Resolve the currently selected terminal.
/// Parameters: c - locked review controller.
/// Returns: current session.
pub(crate) fn selected<'py>(c: &Object<'py>) -> PyResult<Object<'py>> {
    trace!("selected: c=<c>");
    let result = c
        .getattr("sessions")?
        .get_item(c.getattr("session_index")?)?;
    trace!("result=<redacted>");
    Ok(result)
}

/// Wrap signed movement in a nonempty selection.
/// Parameters: index - current position; offset - relative navigation; count - available items.
/// Returns: a valid Python list index.
fn shifted<'py>(index: &Object<'py>, offset: &Object<'py>, count: usize) -> PyResult<Object<'py>> {
    trace!("shifted: index={index} offset={offset} count={count}");
    let result = index.add(offset)?.rem(count)?;
    trace!("result={result}");
    Ok(result)
}

/// Check whether the CLI has multiple selectable ranges and no pending edits.
/// Parameters: c - locked review controller.
/// Returns: whether Ctrl+arrows select worktrees.
#[pyfunction]
fn multiple_cli_worktrees(c: &Object) -> PyResult<bool> {
    trace!("multiple_cli_worktrees: c=<c>");
    let multiple = if c.getattr("_push_review")?.is_truthy()? {
        let plan = c.getattr("_session_plan")?;
        plan.is_truthy()? && plan.getattr("patches")?.len()? > 1
    } else if c.getattr("_completion_review")?.is_truthy()? && c.getattr("sessions")?.is_truthy()? {
        let paths = selected(c)?.getattr("review_worktrees")?;
        paths.is_truthy()? && paths.len()? > 1
    } else {
        false
    };
    let result = multiple && !c.getattr("_edits")?.is_truthy()?;
    trace!("result={result}");
    Ok(result)
}

/// Prepare an empty reader and show a loading notice before scheduling work.
/// Parameters: c - locked controller; message - next checkout progress text.
/// Returns: None.
fn loading(c: &Object, message: &str) -> PyResult<()> {
    trace!("loading: c=<c> message=<redacted>");
    c.setattr("confirm_accept", false)?;
    c.setattr("workspace", c.py().None())?;
    c.getattr("reader")?.call_method0("clear")?;
    c.setattr("_review_notice", "")?;
    c.setattr("loading", true)?;
    c.setattr("message", message)?;
    c.call_method0("_present")?;
    trace!("result=()");
    Ok(())
}

/// Save the old session before selecting another checkout.
/// Parameters: c - locked controller; offset - signed movement.
/// Returns: None.
#[pyfunction]
fn switch_session(c: &Object, offset: &Object) -> PyResult<()> {
    trace!("switch_session: c=<c> offset={offset}");
    let count = c.getattr("sessions")?.len()?;
    if count > 1 {
        c.call_method0("_stage_current_review")?;
        c.setattr(
            "session_index",
            shifted(&c.getattr("session_index")?, offset, count)?,
        )?;
        loading(c, "Loading session worktree diff…")?;
        c.call_method1("_queue_load", (selected(c)?.getattr("project_path")?,))?;
    }
    trace!("result=()");
    Ok(())
}

/// Carry the current baseline and checklist over to a different pinned patch.
/// Parameters: c - locked controller; offset - signed movement.
/// Returns: None.
fn switch_patch(c: &Object, offset: &Object) -> PyResult<()> {
    trace!("switch_patch: c=<c> offset={offset}");
    if c.call_method0("_multiple_cli_worktrees")?.is_truthy()? {
        let position = c.call_method0("_stage_current_review")?;
        let plan = c.getattr("_session_plan")?;
        let workspace = c.getattr("workspace")?;
        if !workspace.is_none() {
            let patch = plan.getattr("patches")?.get_item(plan.getattr("index")?)?;
            patch.setattr("baseline", c.getattr("_baseline")?)?;
            plan.call_method1(
                "remember",
                (
                    c.getattr("_push_candidate")?,
                    workspace,
                    position,
                    c.getattr("confirm_accept")?,
                    c.getattr("_push_review_notified")?,
                ),
            )?;
        }
        let target = plan.call_method1("select", (offset,))?;
        let kwargs = [("reopen", false)].into_py_dict(c.py())?;
        c.call_method(
            "_load_push_candidate",
            target.downcast::<PyTuple>()?,
            Some(&kwargs),
        )?;
    }
    trace!("result=()");
    Ok(())
}

/// Replace only the selected session's project path.
/// Parameters: c - locked controller; session - original session; path - new checkout; facade - Python controller module.
/// Returns: None.
pub(crate) fn retarget(c: &Object, session: &Object, path: &Object, facade: &Object) -> PyResult<()> {
    trace!("retarget: c=<c> session=<redacted> path=<redacted> facade=<facade>");
    let kwargs = [("project_path", path)].into_py_dict(c.py())?;
    let updated = facade.call_method("replace", (session,), Some(&kwargs))?;
    let result = c
        .getattr("sessions")?
        .set_item(c.getattr("session_index")?, updated)?;
    trace!("result=()");
    Ok(result)
}

/// Schedule initial review traversal without restoring a different selection.
/// Parameters: c - locked controller; action - browse or continue.
/// Returns: None.
fn traverse(c: &Object, action: &str) -> PyResult<()> {
    trace!("traverse: c=<c> action={action}");
    let opts = [("resume", false)].into_py_dict(c.py())?;
    opts.set_item("summary_action", action)?;
    c.call_method("_queue_initial_load", (), Some(&opts))?;
    trace!("result=()");
    Ok(())
}

/// Switch scoped sessions, pinned ranges or ordinary linked working trees.
/// Parameters: c - locked controller; offset - signed movement; facade - Python controller module.
/// Returns: None.
#[pyfunction]
fn switch_worktree(c: &Object, offset: &Object, facade: &Object) -> PyResult<()> {
    trace!("switch_worktree: c=<c> offset={offset} facade=<facade>");
    if c.getattr("_push_review")?.is_truthy()? {
        switch_patch(c, offset)?;
        trace!("result=()");
        return Ok(());
    }
    let scoped = c.call_method0("_multiple_cli_worktrees")?.is_truthy()?;
    let target = if scoped {
        c.call_method1(
            "_remember_scoped_review",
            (c.call_method0("_stage_current_review")?,),
        )?;
        let session = selected(c)?;
        let paths = session.getattr("review_worktrees")?;
        let current = paths.call_method1("index", (session.getattr("project_path")?,))?;
        let index = shifted(&current, offset, paths.len()?)?;
        c.setattr("worktree_index", &index)?;
        let target = paths.get_item(index)?;
        retarget(c, &session, &target, facade)?;
        target
    } else {
        let workspace = c.getattr("workspace")?;
        if !workspace.is_truthy()? {
            trace!("result=()");
            return Ok(());
        }
        let trees = workspace.getattr("worktrees")?;
        if trees.len()? < 2 {
            trace!("result=()");
            return Ok(());
        }
        c.call_method0("_stage_current_review")?;
        let index = shifted(&c.getattr("worktree_index")?, offset, trees.len()?)?;
        c.setattr("worktree_index", &index)?;
        trees.get_item(index)?.getattr("path")?
    };
    loading(c, "Loading linked worktree diff…")?;
    if scoped && c.getattr("_required_close")?.is_truthy()? {
        traverse(c, "browse")?;
    } else {
        c.call_method1("_queue_load", (target,))?;
    }
    trace!("result=()");
    Ok(())
}

/// Handle an empty completion page without accepting published files.
/// Parameters: c - locked controller; code - pressed key; plain - no modifiers; codes - evdev constants.
/// Returns: None.
#[pyfunction]
fn handle_empty_review(c: &Object, code: i32, plain: bool, codes: &Object) -> PyResult<()> {
    trace!("handle_empty_review: c=<c> code={code} plain={plain} codes=<codes>");
    if !c.getattr("workspace")?.is_none() && c.getattr("_completion_review")?.is_truthy()? {
        let enter =
            codes.getattr("KEY_ENTER")?.eq(code)? || codes.getattr("KEY_KPENTER")?.eq(code)?;
        if c.call_method0("_summary_step")?.is_truthy()? {
            if plain && (enter || codes.getattr("KEY_RIGHT")?.eq(code)?) {
                c.setattr("loading", true)?;
                traverse(c, "continue")?;
            }
        } else if enter {
            let note = selected(c)?.getattr("note_id")?;
            if note.is_truthy()? || c.getattr("_required_close")?.is_truthy()? {
                let kwargs = [("note_id", note)].into_py_dict(c.py())?;
                c.call_method("_log", ("empty_completion_requested",), Some(&kwargs))?;
                c.call_method0("_accept")?;
            }
        }
    }
    trace!("result=()");
    Ok(())
}

/// Skip the walkthrough and offer explicit close confirmation without Git I/O.
/// Parameters: c - locked controller; facade - controller module.
/// Returns: None.
#[pyfunction]
fn skip_review(c: &Object, facade: &Object) -> PyResult<()> {
    trace!("skip_review: c=<c> facade=<facade>");
    let session = selected(c)?;
    let workspace = c.getattr("workspace")?;
    if !workspace.is_none() {
        retarget(
            c,
            &session,
            workspace.getattr("root")?.str()?.as_any(),
            facade,
        )?;
    }
    let note = session.getattr("note_id")?;
    c.setattr("_generation", c.getattr("_generation")?.add(1)?)?;
    c.setattr("_completion_without_review", true)?;
    c.setattr(
        "pending_completion",
        (&note, "", "No Git review performed", "Review skipped"),
    )?;
    c.setattr("workspace", c.py().None())?;
    c.setattr("confirm_accept", false)?;
    c.setattr("accepting", false)?;
    c.setattr("loading", false)?;
    let confirmation = c.call_method1("_close_confirmation_text", (session,))?;
    c.setattr("message",format!("Review skipped; nothing committed or pushed.\nExisting checkout changes are left in place.\n{confirmation}"))?;
    c.call_method0("_present")?;
    let kwargs = [("note_id", note)].into_py_dict(c.py())?;
    kwargs.set_item("git_work", false)?;
    c.call_method("_log", ("review_skipped",), Some(&kwargs))?;
    trace!("result=()");
    Ok(())
}

/// Save current coverage precisely, preserving Python path strings and ordering.
/// Parameters: c - locked controller; record - ReviewPosition constructor.
/// Returns: current selection or None for a non-reviewable page.
#[pyfunction]
fn review_position<'py>(c: &Object<'py>, record: &Object<'py>) -> PyResult<Object<'py>> {
    trace!("review_position: c=<c> record=<record>");
    let py = c.py();
    let workspace = c.getattr("workspace")?;
    if !c.getattr("sessions")?.is_truthy()?
        || !workspace.is_truthy()?
        || !workspace.getattr("files")?.is_truthy()?
        || workspace.getattr("viewing_published")?.is_truthy()?
    {
        trace!("result=None");
        return Ok(py.None().into_bound(py));
    }
    let push = c.getattr("_push_review")?.is_truthy()?;
    let session = selected(c)?;
    let fields = PyDict::new(py);
    fields.set_item("session_token", session.getattr("token")?)?;
    fields.set_item("worktree_path", workspace.getattr("root")?.str()?)?;
    fields.set_item("session_path", session.getattr("project_path")?)?;
    fields.set_item(
        "mode",
        if push {
            "push"
        } else if c.getattr("_completion_review")?.is_truthy()? {
            "task"
        } else {
            "working"
        },
    )?;
    for name in ["branch", "snapshot", "review_base"] {
        fields.set_item(name, workspace.getattr(name)?)?;
    }
    fields.set_item("page_size", c.call_method0("_visible_diff_rows")?)?;
    let mut added = 0_i32.into_pyobject(py)?.into_any();
    let mut removed = added.clone();
    if push {
        let reader = c.getattr("reader")?;
        for entry in workspace.getattr("files")?.try_iter()? {
            let file = entry?;
            if !reader
                .call_method1("is_reviewed", (file.getattr("path")?,))?
                .is_truthy()?
            {
                added = added.add(file.getattr("additions")?)?;
                removed = removed.add(file.getattr("deletions")?)?;
            }
        }
    }
    fields.set_item("remaining_additions", added)?;
    fields.set_item("remaining_deletions", removed)?;
    fields.set_item("file_path", c.call_method0("_file")?.getattr("path")?)?;
    fields.set_item("line_index", c.getattr("line_index")?)?;
    let sorted = py.import("builtins")?.getattr("sorted")?;
    let ordered = |values: Object<'py>| py.get_type::<PyTuple>().call1((sorted.call1((values,))?,));
    fields.set_item("reviewed_files", ordered(c.getattr("reviewed_files")?)?)?;
    let visits = c.getattr("visited_pages")?.call_method0("items")?;
    let mut pages = Vec::new();
    for entry in ordered(visits)?.try_iter()? {
        let pair = entry?;
        pages.push((pair.get_item(0)?, ordered(pair.get_item(1)?)?));
    }
    fields.set_item("visited_pages", PyTuple::new(py, pages)?)?;
    let result = record.call((), Some(&fields))?;
    trace!("result=<redacted>");
    Ok(result)
}

/// Install the navigation operations in the native review extension.
/// Parameters: module - Python review module.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("register: module=<module>");
    module.add_function(wrap_pyfunction!(multiple_cli_worktrees, module)?)?;
    module.add_function(wrap_pyfunction!(switch_session, module)?)?;
    module.add_function(wrap_pyfunction!(switch_worktree, module)?)?;
    module.add_function(wrap_pyfunction!(handle_empty_review, module)?)?;
    module.add_function(wrap_pyfunction!(skip_review, module)?)?;
    module.add_function(wrap_pyfunction!(review_position, module)?)?;
    module.add_function(wrap_pyfunction!(summary_step, module)?)?;
    module.add_function(wrap_pyfunction!(stage_review, module)?)?;
    module.add_function(wrap_pyfunction!(show_edits, module)?)?;
    module.add_function(wrap_pyfunction!(next_unvisited_page, module)?)?;
    module.add_function(wrap_pyfunction!(next_subject, module)?)?;
    trace!("result=()");
    Ok(())
}

/// Check if the current summary has a continue action.
/// Parameters: c - locked controller; settled - checkout status predicate.
/// Returns: whether Enter can advance to the next checkout.
#[pyfunction]
fn summary_step(c: &Object, settled: &Object) -> PyResult<bool> {
    trace!("summary_step: c=<c> settled=<settled>");
    let workspace = c.getattr("workspace")?;
    let result = c.getattr("_required_close")?.is_truthy()?
        && workspace.is_truthy()?
        && settled.call1((workspace,))?.is_truthy()?
        && c.getattr("pending_completion")?.is_none()
        && c.call_method0("_multiple_cli_worktrees")?.is_truthy()?;
    trace!("result={result}");
    Ok(result)
}

/// Stage an in-memory position for the next load worker.
/// Parameters: c - locked controller; store_type - native-compatible state storage class.
/// Returns: selected position, or None without a savable review.
#[pyfunction]
fn stage_review<'py>(c: &Object<'py>, store_type: &Object<'py>) -> PyResult<Object<'py>> {
    trace!("stage_review: c=<c> store_type=<store_type>");
    let position = if c.getattr("_edits")?.is_truthy()? {
        c.py().None().into_bound(c.py())
    } else {
        c.call_method0("_position")?
    };
    if position.is_truthy()? {
        let store = c.getattr("state_store")?;
        if store.is_instance(store_type)? {
            store.call_method1("stage", (&position,))?;
        }
    }
    let result = position;
    trace!("result=<redacted>");
    Ok(result)
}

/// Begin a fresh walkthrough of the changes returned by the editor.
/// Parameters: c - locked controller; combined - include conflicting earlier work; replace - dataclass copier.
/// Returns: None.
#[pyfunction]
fn show_edits(c: &Object, combined: bool, replace: &Object) -> PyResult<()> {
    trace!("show_edits: c=<c> combined={combined} replace=<replace>");
    c.setattr("_combined", combined)?;
    let files = c
        .getattr("_edits")?
        .getattr(if combined { "combined" } else { "files" })?;
    let kwargs = [("files", files)].into_py_dict(c.py())?;
    c.setattr(
        "workspace",
        replace.call((c.getattr("workspace")?,), Some(&kwargs))?,
    )?;
    c.call_method0("_warm_visual_cache")?;
    let reader = c.getattr("reader")?;
    reader.call_method0("clear")?;
    reader.call_method1("select", (0,))?;
    c.setattr("confirm_accept", false)?;
    c.setattr("_review_notice", "")?;
    c.setattr("message", "")?;
    c.call_method0("_mark_current_page_visited")?;
    let options = [("reopen", !combined)].into_py_dict(c.py())?;
    c.call_method("_present", (), Some(&options))?;
    trace!("result=()");
    Ok(())
}

/// Visit the first unseen page before allowing the current file to be checked.
/// Parameters: c - locked controller.
/// Returns: None.
#[pyfunction]
fn next_unvisited_page(c: &Object) -> PyResult<()> {
    trace!("next_unvisited_page: c=<c>");
    let file = c.call_method0("_file")?;
    let path = file.getattr("path")?;
    let reader = c.getattr("reader")?;
    let visited = reader.call_method1("visited", (&path,))?;
    let count = c
        .call_method1("_page_count", (&file,))?
        .extract::<usize>()?;
    for page in 0..count {
        if visited.contains(page)? {
            continue;
        }
        c.call_method1("_open_page", (page,))?;
        c.call_method0("_mark_current_page_visited")?;
        let seen = reader.call_method1("visited", (&path,))?.len()?;
        let total = c
            .call_method1("_page_count", (&file,))?
            .extract::<usize>()?;
        let notice = if c
            .call_method0("_current_file_pages_complete")?
            .is_truthy()?
        {
            String::new()
        } else {
            format!("⚠ Visit every page before review ({seen}/{total} seen).")
        };
        c.setattr("_review_notice", notice)?;
        c.call_method0("_present")?;
        let kwargs = [("seen", seen), ("pages", total)].into_py_dict(c.py())?;
        kwargs.set_item("path", path)?;
        c.call_method("_log", ("file_review_blocked_unseen_pages",), Some(&kwargs))?;
        break;
    }
    trace!("result=()");
    Ok(())
}

/// Cycle only the compact commit preview.
/// Parameters: c - locked controller.
/// Returns: None.
#[pyfunction]
fn next_subject(c: &Object) -> PyResult<()> {
    trace!("next_subject: c=<c>");
    let count = c.getattr("_subject_pages")?.len()?;
    if count > 1 {
        c.setattr(
            "_subject_page",
            c.getattr("_subject_page")?.add(1)?.rem(count)?,
        )?;
        c.call_method0("_present")?;
    }
    trace!("result=()");
    Ok(())
}
