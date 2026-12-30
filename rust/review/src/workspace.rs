//! Install loaded review workspaces and restore progress while the controller is locked.
use crate::acceptance::session_name;
use crate::navigation::{retarget, selected};
use crate::scope::file_paths;
use keyboard_workflows::trace;
use pyo3::prelude::*;
use pyo3::types::{IntoPyDict, PyDict, PyString};

type Object<'py> = Bound<'py, PyAny>;

/// Reject responses belonging to a closed or superseded review.
/// Parameters: c - controller; generation - request identity.
/// Returns: whether the response still belongs to the active review.
fn current(c: &Object, generation: &Object) -> PyResult<bool> {
    trace!("c=<controller> generation={generation}");
    let result = generation.eq(c.getattr("_generation")?)? && c.getattr("active")?.is_truthy()?;
    trace!("result={result}");
    Ok(result)
}

/// Pick the requested checkout, optionally falling back to the workspace root.
/// Parameters: workspace - loaded checkout; requested - selected directory; fallback - consider the workspace root.
/// Returns: first matching index or zero.
fn worktree_index(workspace: &Object, requested: &Object, fallback: bool) -> PyResult<usize> {
    trace!("workspace=<private> requested=<path> fallback={fallback}");
    let mut root = None;
    for (index, item) in workspace.getattr("worktrees")?.try_iter()?.enumerate() {
        let path = item?.getattr("path")?;
        if path.eq(requested)? {
            trace!("result={index}");
            return Ok(index);
        }
        if fallback && root.is_none() && path.eq(workspace.getattr("root")?)? {
            root = Some(index);
        }
    }
    let result = root.unwrap_or(0);
    trace!("result={result}");
    Ok(result)
}

/// Select a checkout and index its file evidence for task review.
/// Parameters: c - controller; facade - session helpers; requested - checkout; workspace - loaded diff; index - optional selected terminal; deltas - file change counter.
/// Returns: workspace with task-specific checkout ordering.
fn install<'py>(
    c: &Object<'py>,
    facade: &Object<'py>,
    requested: &Object<'py>,
    workspace: &Object<'py>,
    index: &Object<'py>,
    deltas: &Object<'py>,
) -> PyResult<Object<'py>> {
    trace!("c=<controller> facade=<module> requested=<path> workspace=<private> index={index} deltas=<callback>");
    if !index.is_none() {
        c.setattr("session_index", index)?;
        let session = selected(c)?;
        let paths = session.getattr("review_worktrees")?;
        if paths.is_truthy()? && paths.contains(requested.str()?)? {
            retarget(c, &session, requested.str()?.as_any(), facade)?;
        }
    }
    let completion = c.getattr("_completion_review")?.is_truthy()?;
    let result = if completion {
        let trees = c.call_method1("_task_review_worktrees", (workspace,))?;
        let opts = [("worktrees", trees)].into_py_dict(c.py())?;
        facade.call_method("replace", (workspace,), Some(&opts))?
    } else {
        workspace.clone()
    };
    c.setattr("workspace", &result)?;
    c.call_method0("_warm_visual_cache")?;
    let scope = c.getattr("_scope")?;
    if completion && !scope.is_none() {
        if scope.getattr("published")?.contains(requested)?
            && result.getattr("files")?.is_truthy()?
        {
            c.getattr("_accepted_worktrees")?
                .call_method1("discard", (requested.str()?,))?;
        }
        scope.call_method1("index", (requested, workspace, deltas.call1((&result,))?))?;
    }
    c.setattr("loading", false)?;
    c.setattr("message", "")?;
    c.setattr("worktree_index", worktree_index(&result, requested, true)?)?;
    c.getattr("reader")?.call_method1("select", (0,))?;
    trace!("result=<private workspace>");
    Ok(result)
}

/// Recover the saved cursor and any still-valid Git approval for a loaded range.
/// Parameters: c - controller; facade - progress helpers; requested - checkout; workspace - displayed range; saved - optional cursor; deltas - file change counter.
/// Returns: None.
fn restore(
    c: &Object,
    facade: &Object,
    requested: &Object,
    workspace: &Object,
    saved: &Object,
    deltas: &Object,
) -> PyResult<()> {
    trace!("c=<controller> facade=<module> requested=<path> workspace=<private> saved=<cursor> deltas=<callback>");
    let mut position = saved.clone();
    let push = c.getattr("_push_review")?.is_truthy()?;
    if push && c.getattr("_session_plan")?.is_truthy()? {
        let plan = c.getattr("_session_plan")?;
        let patch = plan.getattr("patches")?.get_item(plan.getattr("index")?)?;
        if patch
            .getattr("candidate")?
            .eq(c.getattr("_push_candidate")?)?
        {
            patch.setattr("changes", deltas.call1((workspace,))?)?;
            let cursor = patch.getattr("position")?;
            if cursor.is_truthy()? {
                position = facade.call_method1("matching_position", ((cursor,), workspace))?;
            }
            c.setattr(
                "confirm_accept",
                patch.getattr("ready")?.is_truthy()? && !position.is_none(),
            )?;
            c.setattr("_push_review_notified", patch.getattr("notified")?)?;
            let baseline = patch.getattr("baseline")?;
            if baseline.is_truthy()? {
                c.setattr("_baseline", baseline)?;
            }
        }
    }
    if c.getattr("_completion_review")?.is_truthy()?
        && c.call_method0("_multiple_cli_worktrees")?.is_truthy()?
        && !c.getattr("_scope_progress")?.is_none()
    {
        let cursor = c
            .getattr("_scope_progress")?
            .call_method1("pop", (requested, c.py().None()))?;
        if cursor.is_truthy()? {
            position = facade.call_method1("matching_position", ((cursor,), workspace))?;
            if position.is_none() && !c.getattr("_accepted_worktrees")?.is_none() {
                c.getattr("_accepted_worktrees")?
                    .call_method1("discard", (requested.str()?,))?;
            }
        }
    }
    if position.is_truthy()?
        && position
            .getattr("worktree_path")?
            .eq(workspace.getattr("root")?.str()?)?
    {
        c.call_method1("_restore_file_position", (workspace, position))?;
    }
    if push
        && facade
            .call_method1("already_reviewed", (c.getattr("_push_candidate")?,))?
            .is_truthy()?
    {
        let paths = file_paths(&workspace.getattr("files")?)?;
        c.getattr("reader")?
            .call_method1("approve_only", (paths,))?;
        c.setattr("confirm_accept", true)?;
        let local = c
            .getattr("_push_candidate")?
            .is_instance(&facade.getattr("LocalRange")?)?;
        c.setattr(
            "message",
            if local {
                "Already reviewed · review only"
            } else {
                "Already reviewed · confirm publication"
            },
        )?;
    }
    trace!("result=()");
    Ok(())
}

/// Apply a loaded workspace and render it unless a settled summary advanced.
/// Parameters: c - locked controller; facade - review helpers; generation - request id; requested - checkout; workspace - diff; baseline - editor state; saved - cursor; index - terminal; continuing - verified summary; explicit - user selection; deltas - file change counter.
/// Returns: whether this workspace was displayed.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn apply_workspace(
    c: &Object,
    facade: &Object,
    generation: &Object,
    requested: &Object,
    workspace: &Object,
    baseline: &Object,
    saved: &Object,
    index: &Object,
    continuing: bool,
    explicit: bool,
    deltas: &Object,
) -> PyResult<bool> {
    trace!("c=<controller> facade=<module> generation={generation} requested=<path> workspace=<private> baseline=<snapshot> saved=<cursor> index={index} continuing={continuing} explicit={explicit} deltas=<callback>");
    if !current(c, generation)? {
        trace!("result=false");
        return Ok(false);
    }
    c.setattr("_baseline", baseline)?;
    c.setattr("_edits", c.py().None())?;
    let candidate = workspace.getattr("close_delivery")?;
    let shown = install(c, facade, requested, workspace, index, deltas)?;
    if c.getattr("_required_close")?.is_truthy()?
        && c.getattr("_completion_review")?.is_truthy()?
        && facade.call_method1("settled", (&shown,))?.is_truthy()?
        && c.call_method1(
            "_advance_settled_workspace",
            (&shown, candidate, continuing, explicit),
        )?
        .is_truthy()?
    {
        trace!("result=false");
        return Ok(false);
    }
    restore(c, facade, requested, &shown, saved, deltas)?;
    c.call_method0("_mark_current_page_visited")?;
    c.call_method0("_present")?;
    trace!("result=true");
    Ok(true)
}

/// Show a load error without bypassing a required stack review.
/// Parameters: c - locked controller; facade - exception types; generation - request id; error - worker error.
/// Returns: whether this failure was displayed.
#[pyfunction]
fn load_error(c: &Object, facade: &Object, generation: &Object, error: &Object) -> PyResult<bool> {
    trace!("c=<controller> facade=<module> generation={generation} error=<private>");
    if !current(c, generation)? {
        trace!("result=false");
        return Ok(false);
    }
    let py = c.py();
    c.setattr("loading", false)?;
    c.setattr("workspace", py.None())?;
    c.setattr(
        "message",
        PyString::new(py, "Could not load worktree: {}").call_method1("format", (error,))?,
    )?;
    if error.is_instance(&facade.getattr("CompletionReviewUnavailableError")?)? {
        c.setattr("_completion_without_review", true)?;
        if c.getattr("_completion_review")?.is_truthy()?
            && !c.getattr("_required_close")?.is_truthy()?
            && c.getattr("sessions")?.is_truthy()?
        {
            let session = selected(c)?;
            if !session.is_none() && session.getattr("note_id")?.is_truthy()? {
                let note = session.getattr("note_id")?;
                c.setattr(
                    "pending_completion",
                    (&note, "", "No Git review performed", "Not reviewed"),
                )?;
                let text=PyString::new(py,"{}\nNo Git review performed; nothing committed or pushed.\nMove “{}” to Done anyway?\nEnter = move to Done (closes its tmux session) · Esc = cancel");
                c.setattr(
                    "message",
                    text.call_method1("format", (error, session_name(&session)?))?,
                )?;
                let opts = PyDict::new(py);
                opts.set_item("note_id", note)?;
                opts.set_item("reason", error.str()?)?;
                c.call_method("_log", ("completion_without_review_offered",), Some(&opts))?;
            }
        }
    }
    c.call_method0("_present")?;
    trace!("result=true");
    Ok(true)
}

/// Restart at the first page after an intervening edit.
/// Parameters: c - locked controller; root - selected checkout; workspace - latest diff; message - change notice.
/// Returns: whether the review was refreshed.
#[pyfunction]
fn refresh_workspace(
    c: &Object,
    root: &Object,
    workspace: &Object,
    message: &Object,
) -> PyResult<bool> {
    trace!("c=<controller> root=<path> workspace=<private> message=<private>");
    let active = c.getattr("active")?.is_truthy()?;
    if active {
        c.setattr("workspace", workspace)?;
        c.call_method0("_warm_visual_cache")?;
        c.setattr("accepting", false)?;
        c.setattr("loading", false)?;
        c.setattr("confirm_accept", false)?;
        let reader = c.getattr("reader")?;
        reader.call_method0("clear")?;
        c.setattr("_review_notice", "")?;
        reader.call_method1("select", (0,))?;
        c.setattr("worktree_index", worktree_index(workspace, root, false)?)?;
        c.call_method0("_mark_current_page_visited")?;
        c.setattr("message", message)?;
        c.call_method0("_present")?;
    }
    trace!("result={active}");
    Ok(active)
}

/// Export workspace lifecycle operations.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(apply_workspace, module)?)?;
    module.add_function(wrap_pyfunction!(load_error, module)?)?;
    module.add_function(wrap_pyfunction!(refresh_workspace, module)?)?;
    trace!("result=()");
    Ok(())
}
