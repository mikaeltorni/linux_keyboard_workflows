//! Coordinate editor handoffs, file decline and verification of saved changes.
use keyboard_workflows::trace;
use pyo3::prelude::*;
use pyo3::types::IntoPyDict;
type Object<'py> = Bound<'py, PyAny>;

/// Recognize a read-only local range.
/// Parameters: c - review controller; facade - local range type.
/// Returns: whether the current candidate is local only.
fn local(c: &Object, facade: &Object) -> PyResult<bool> {
    trace!("c=<controller> facade=<module>");
    let result = c
        .getattr("_push_candidate")?
        .is_instance(&facade.getattr("LocalRange")?)?;
    trace!("result={result}");
    Ok(result)
}

/// Check whether the displayed commit has a matching, distinct base.
/// Parameters: workspace - selected diff; baseline - editor snapshot.
/// Returns: whether decline may create a corrective commit.
fn committed(workspace: &Object, baseline: &Object) -> PyResult<bool> {
    trace!("workspace=<private> baseline=<snapshot>");
    let base = workspace.getattr("review_base")?;
    let result = base.is_truthy()?
        && baseline.is_truthy()?
        && workspace
            .getattr("branch")?
            .eq(baseline.getattr("branch")?)?
        && base.ne(baseline.getattr("head")?)?;
    trace!("result={result}");
    Ok(result)
}

/// Guard both editor suspension and the decline control against read-only or busy state.
/// Parameters: c - locked controller; facade - local range type; copy - push copy predicate; decline - require a committed change.
/// Returns: whether the requested action is available.
#[pyfunction]
fn editable_review(c: &Object, facade: &Object, copy: &Object, decline: bool) -> PyResult<bool> {
    trace!("c=<controller> facade=<module> copy=<predicate> decline={decline}");
    let mut allowed = c.getattr("active")?.is_truthy()?;
    if allowed && !decline {
        allowed = c
            .getattr("_decline_generation")?
            .ne(c.getattr("_generation")?)?;
    }
    if allowed && !c.getattr("_edits")?.is_truthy()? {
        let workspace = c.getattr("workspace")?;
        allowed = workspace.is_truthy()?
            && workspace.getattr("files")?.is_truthy()?
            && (!decline || committed(&workspace, &c.getattr("_baseline")?)?)
            && !local(c, facade)?
            && !copy
                .call1((&workspace, c.getattr("file_index")?))?
                .is_truthy()?
            && !workspace.getattr("viewing_published")?.is_truthy()?
            && !c.getattr("loading")?.is_truthy()?
            && !c.getattr("accepting")?.is_truthy()?
            && !c.getattr("pending_completion")?.is_truthy()?
            && (!decline || !c.getattr("preparing_open")?.is_truthy()?)
            && !c.getattr("_vibe_confirm_ui")?.is_truthy()?;
    } else {
        allowed = false;
    }
    trace!("result={allowed}");
    Ok(allowed)
}

/// Bind an editor operation to the current generation and its immutable input.
/// Parameters: c - controller; facade - callback builder; worker - method name; snapshot - saved changes or baseline; name - thread label.
/// Returns: None.
fn schedule(
    c: &Object,
    facade: &Object,
    worker: &str,
    snapshot: &Object,
    name: &str,
) -> PyResult<()> {
    trace!("c=<controller> facade=<module> worker={worker} snapshot=<private> name={name}");
    let work = facade.call_method1(
        "partial",
        (c.getattr(worker)?, c.getattr("_generation")?, snapshot),
    )?;
    let opts = [("name", name)].into_py_dict(c.py())?;
    c.call_method("_submit", (work,), Some(&opts))?;
    trace!("result=()");
    Ok(())
}

/// Coalesce publication requests while verifying the saved checkout.
/// Parameters: c - controller; facade - local range and callback helpers; push - request publication after verification.
/// Returns: None.
#[pyfunction]
fn check_approval(c: &Object, facade: &Object, push: bool) -> PyResult<()> {
    trace!("c=<controller> facade=<module> push={push}");
    if !local(c, facade)? {
        if c.getattr("accepting")?.is_truthy()? {
            c.setattr(
                "_push_after_check",
                c.getattr("_push_after_check")?.is_truthy()? || push,
            )?;
        } else if c.getattr("_baseline")?.is_truthy()? {
            c.setattr("_push_after_check", push)?;
            c.setattr("accepting", true)?;
            schedule(
                c,
                facade,
                "_verify_push",
                &c.getattr("_baseline")?,
                "review-verify-saves",
            )?;
        } else if push {
            c.call_method0("_request_unpushed_push")?;
        } else {
            c.call_method0("_notify_unpushed_reviewed")?;
        }
    }
    trace!("result=()");
    Ok(())
}

/// Require a combined preview for overlapping changes before submitting a commit.
/// Parameters: c - controller; facade - callback builder.
/// Returns: None.
#[pyfunction]
fn approve_edits(c: &Object, facade: &Object) -> PyResult<()> {
    trace!("c=<controller> facade=<module>");
    if c.getattr("_edits")?.getattr("combined")?.is_truthy()?
        && !c.getattr("_combined")?.is_truthy()?
    {
        let opts = [("combined", true)].into_py_dict(c.py())?;
        c.call_method("_show_edits", (), Some(&opts))?;
    } else {
        c.setattr("accepting", true)?;
        c.setattr("message", "Checking saved changes…")?;
        c.call_method0("_present")?;
        schedule(
            c,
            facade,
            "_commit_edits",
            &c.getattr("_edits")?,
            "review-commit-edits",
        )?;
    }
    trace!("result=()");
    Ok(())
}

/// Register editor operations.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(editable_review, module)?)?;
    module.add_function(wrap_pyfunction!(check_approval, module)?)?;
    module.add_function(wrap_pyfunction!(approve_edits, module)?)?;
    trace!("result=()");
    Ok(())
}
