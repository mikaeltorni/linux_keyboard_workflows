//! Review decisions under the controller lock. Git verification and publication remain on workers.
use crate::navigation::selected;
use keyboard_workflows::trace;
use pyo3::prelude::*;
use pyo3::types::{IntoPyDict, PyDict, PySet, PyTuple};

type Object<'py> = Bound<'py, PyAny>;

/// Decide whether a summary must remain on screen before the review advances.
/// Parameters: c - locked controller; session - current terminal; workspace - verified checkout; explicit - user selection; continuing - summary was rechecked.
/// Returns: whether to preserve the summary.
fn keep_summary(
    c: &Object,
    session: &Object,
    workspace: &Object,
    explicit: bool,
    continuing: bool,
) -> PyResult<bool> {
    trace!("c=<controller> session=<private> workspace=<private> explicit={explicit} continuing={continuing}");
    let keep = if explicit && c.call_method0("_remaining_worktrees")?.is_truthy()? {
        true
    } else if continuing {
        false
    } else if workspace.getattr("external_delta")?.is_truthy()?
        && c.call_method0("_multiple_cli_worktrees")?.is_truthy()?
    {
        true
    } else {
        let scope = c.getattr("_scope")?;
        if scope.is_truthy()? {
            let paths = session.getattr("review_worktrees")?;
            let accepted = c.getattr("_accepted_worktrees")?;
            let paths = if paths.is_truthy()? {
                paths
            } else {
                PyTuple::empty(c.py()).into_any()
            };
            let accepted = if accepted.is_truthy()? {
                accepted
            } else {
                PySet::empty(c.py())?.into_any()
            };
            scope
                .call_method1(
                    "offer_history",
                    (workspace.getattr("root")?, paths, accepted),
                )?
                .is_truthy()?
        } else {
            false
        }
    };
    trace!("result={keep}");
    Ok(keep)
}

/// Advance a settled checkout or show its terminal completion choice.
/// Parameters: c - controller; facade - label and action helpers; workspace - clean checkout; candidate - approved delivery; continuing - rechecked summary; explicit - chosen checkout.
/// Returns: whether another checkout began loading.
#[pyfunction]
fn advance_settled(
    c: &Object,
    facade: &Object,
    workspace: &Object,
    candidate: &Object,
    continuing: bool,
    explicit: bool,
) -> PyResult<bool> {
    trace!("c=<controller> facade=<module> workspace=<private> candidate=<private> continuing={continuing} explicit={explicit}");
    let session = selected(c)?;
    if keep_summary(c, &session, workspace, explicit, continuing)? {
        trace!("result=false");
        return Ok(false);
    }
    let advanced = c
        .call_method1("_continue_scoped_worktree_review", (&session,))?
        .is_truthy()?;
    if !advanced {
        let label = facade.call_method1("completion_label", (workspace,))?;
        c.setattr(
            "pending_completion",
            (
                session.getattr("note_id")?,
                workspace.getattr("review_base")?,
                "",
                label,
            ),
        )?;
        if c.getattr("_window_action")?
            .eq(facade.getattr("WINDOW_ACTION_COMPLETE")?)?
        {
            c.setattr("_close_push_candidate", candidate)?;
            c.setattr("_close_push_reviewed", !candidate.is_none())?;
        }
        c.setattr(
            "message",
            c.call_method1("_close_confirmation_text", (session,))?,
        )?;
    }
    trace!("result={advanced}");
    Ok(advanced)
}

/// Continue a checked worktree without granting implicit publication rights.
/// Parameters: c - controller; facade - local range type; automatic - final file was just checked.
/// Returns: whether a transition started.
#[pyfunction]
fn advance_completed(c: &Object, facade: &Object, automatic: bool) -> PyResult<bool> {
    trace!("c=<controller> facade=<module> automatic={automatic}");
    let mut started = false;
    let push_review = c.getattr("_push_review")?.is_truthy()?;
    let local_type = facade.getattr("LocalRange")?;
    if push_review && c.getattr("_push_candidate")?.is_instance(&local_type)? {
        let plan = c.getattr("_session_plan")?;
        let next = if plan.is_truthy()? && plan.getattr("patches")?.len()? > 1 {
            crate::session::next_pending_offset(&plan, &local_type)?
        } else {
            None
        };
        if let Some(step) = next {
            c.call_method1("_switch_worktree", (step,))?;
            started = true;
        } else if !automatic {
            c.call_method0("close")?;
            started = true;
        }
    } else if c.call_method0("_multiple_cli_worktrees")?.is_truthy()? {
        if push_review {
            if !automatic {
                let opts = [("push", true)].into_py_dict(c.py())?;
                c.call_method("_check_push_approval", (), Some(&opts))?;
                started = true;
            }
        } else if c.call_method0("_remaining_worktrees")?.is_truthy()?
            && !c.call_method0("_session_delivery")?.is_truthy()?
        {
            let opts = [("advance_only", automatic)].into_py_dict(c.py())?;
            c.call_method("_accept", (), Some(&opts))?;
            started = true;
        }
    }
    trace!("result={started}");
    Ok(started)
}

/// Find the next unchecked file, wrapping once at the end.
/// Parameters: files - loaded diff files; reader - checklist state; current - file just approved.
/// Returns: next index or None.
fn unchecked(files: &Object, reader: &Object, current: usize) -> PyResult<Option<usize>> {
    trace!("files=<private> reader=<checklist> current={current}");
    for index in (current + 1..files.len()?).chain(0..current) {
        let path = files.get_item(index)?.getattr("path")?;
        if !reader.call_method1("is_reviewed", (path,))?.is_truthy()? {
            trace!("result={index}");
            return Ok(Some(index));
        }
    }
    trace!("result=None");
    Ok(None)
}

/// Mark the selected file only after all pages were visible.
/// Parameters: c - controller holding the selected workspace.
/// Returns: None.
#[pyfunction]
fn advance_or_accept(c: &Object) -> PyResult<()> {
    trace!("c=<controller>");
    let workspace = c.getattr("workspace")?;
    if workspace.is_none() {
        trace!("result=()");
        return Ok(());
    }
    if !workspace.getattr("files")?.is_truthy()? {
        if c.getattr("_push_review")?.is_truthy()? {
            c.call_method0("_advance_completed_worktree")?;
        }
        trace!("result=()");
        return Ok(());
    }
    if c.getattr("confirm_accept")?.is_truthy()? {
        c.call_method0("_advance_completed_worktree")?;
    } else if !c
        .call_method0("_current_file_pages_complete")?
        .is_truthy()?
    {
        c.call_method0("_show_next_unvisited_page")?;
    } else {
        let path = c.call_method0("_file")?.getattr("path")?;
        let reader = c.getattr("reader")?;
        reader.call_method1("approve", (&path,))?;
        let fields = PyDict::new(c.py());
        fields.set_item("path", path)?;
        fields.set_item("push_review", c.getattr("_push_review")?)?;
        c.call_method("_log", ("file_reviewed",), Some(&fields))?;
        let files = workspace.getattr("files")?;
        if let Some(index) = unchecked(&files, &reader, c.getattr("file_index")?.extract()?)? {
            reader.call_method1("select", (index,))?;
            c.call_method0("_mark_current_page_visited")?;
        } else {
            c.setattr("confirm_accept", true)?;
            let opts = [("automatic", true)].into_py_dict(c.py())?;
            if c.call_method("_advance_completed_worktree", (), Some(&opts))?
                .is_truthy()?
            {
                trace!("result=()");
                return Ok(());
            }
            if c.getattr("_push_review")?.is_truthy()? && !c.getattr("_edits")?.is_truthy()? {
                let opts = [("push", false)].into_py_dict(c.py())?;
                c.call_method("_check_push_approval", (), Some(&opts))?;
            }
        }
        c.call_method0("_present")?;
    }
    trace!("result=()");
    Ok(())
}

/// Submit the selected push and advance only the applicable batch or session.
/// Parameters: c - controller; facade - partial callback builder.
/// Returns: None.
#[pyfunction]
fn request_push(c: &Object, facade: &Object) -> PyResult<()> {
    trace!("c=<controller> facade=<module>");
    c.call_method0("_notify_unpushed_reviewed")?;
    let candidate = c.getattr("_push_candidate")?;
    let callback = c.getattr("_push_on_project")?;
    let available = !candidate.is_none() && !callback.is_none();
    let plan = c.getattr("_session_plan")?;
    let next_pending = if available && plan.is_truthy()? && plan.getattr("patches")?.len()? > 1 {
        crate::session::next_pending_offset(&plan, &facade.getattr("LocalRange")?)?
    } else {
        None
    };
    if available && c.getattr("_batch_position")?.is_truthy()? {
        c.setattr("accepting", true)?;
        let work = facade.call_method1(
            "partial",
            (
                c.getattr("_save_batch_request")?,
                c.getattr("_generation")?,
                &candidate,
                c.getattr("_save_submission")?,
                &callback,
            ),
        )?;
        let opts = [("name", "review-save-request")].into_py_dict(c.py())?;
        c.call_method("_submit", (work,), Some(&opts))?;
    } else if let Some(step) = next_pending {
        callback.call1((&candidate,))?;
        let submitted = [("submitted", true)].into_py_dict(c.py())?;
        let next = c
            .getattr("_session_plan")?
            .call_method("select", (step - 1,), Some(&submitted))?;
        let opts = [("reopen", false)].into_py_dict(c.py())?;
        c.call_method(
            "_load_push_candidate",
            (next.get_item(0)?, next.get_item(1)?),
            Some(&opts),
        )?;
    } else {
        let on_close = if available {
            facade.call_method1("partial", (&callback, &candidate))?
        } else {
            c.py().None().into_bound(c.py())
        };
        c.setattr("_push_on_close", on_close)?;
        c.call_method0("close")?;
    }
    if available {
        let fields = [
            ("project", candidate.getattr("project_name")?),
            ("path", candidate.getattr("repo_path")?),
        ]
        .into_py_dict(c.py())?;
        c.call_method("_log", ("unpushed_push_project_requested",), Some(&fields))?;
    }
    trace!("result=()");
    Ok(())
}

/// Register review transitions.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(advance_settled, module)?)?;
    module.add_function(wrap_pyfunction!(advance_completed, module)?)?;
    module.add_function(wrap_pyfunction!(advance_or_accept, module)?)?;
    module.add_function(wrap_pyfunction!(request_push, module)?)?;
    trace!("result=()");
    Ok(())
}
