//! Generate and apply task proposals without blocking the input thread.
use super::*;

/// Require a single todo before opening a split proposal.
/// Parameters: c - controller; rows - selected entries.
/// Returns: accepted todo or None.
fn todo<'py>(c: &Obj<'py>, rows: &Obj<'py>) -> PyResult<Option<Obj<'py>>> {
    trace!("c=<notes> rows=<private>");
    if rows.len()? != 1 {
        c.getattr("logger")?
            .call_method1("info", ("notes_mode.py:task_split_requires_one_task",))?;
    } else {
        let row = rows.get_item(0)?;
        let owner = source(c, &row)?;
        if !owner.is_none() && owner.getattr("collection")?.eq("current_notes")? {
            trace!("result=<note>");
            return Ok(Some(row));
        }
        c.getattr("logger")?.call_method(
            "info",
            ("notes_mode.py:task_split_requires_todo",),
            Some(&[("note_id", row.getattr("id")?)].into_py_dict(c.py())?),
        )?;
    }
    trace!("result=None");
    Ok(None)
}

/// Open a split and schedule generation for an eligible task.
/// Parameters: c - controller; target - optional review entry; color - task overlay color.
/// Returns: None.
#[pyfunction]
pub(super) fn start_split<'py>(c: &Obj<'py>, target: &Obj<'py>, color: &Obj) -> PyResult<()> {
    trace!("c=<notes> target=<private> color={color:?}");
    if let Some(row) = todo(c, &targets(c, target)?)? {
        c.setattr("_task_split_target", &row)?;
        mode(c, "task_split", color)?;
        c.call_method1("_queue_task_split_generation", (row,))?;
    }
    trace!("result=()");
    Ok(())
}

/// Open or refresh the existing split revision editor.
/// Parameters: c - controller; opening - reset the editor; color - popup color.
/// Returns: None.
#[pyfunction]
pub(super) fn split_prompt(c: &Obj, opening: bool, color: &Obj) -> PyResult<()> {
    trace!("c=<notes> opening={opening} color={color:?}");
    if opening {
        c.getattr("_task_split_prompt_editor")?
            .call_method1("reset", ("",))?;
        c.setattr("mode", "task_split_prompt")?;
    }
    let body = c.call_method0("_render_task_split_prompt")?;
    let popup = c.getattr("confirm_overlay")?;
    if opening && !popup.is_none() {
        c.call_method(
            "_show_confirmation_popup",
            (body,),
            Some(&[("color", color)].into_py_dict(c.py())?),
        )?;
    } else {
        let surface = if popup.is_none() {
            c.getattr("overlay")?
        } else {
            popup
        };
        surface.call_method1("update", (body,))?;
    }
    if opening {
        c.getattr("logger")?
            .call_method1("info", ("notes_mode.py:task_split_reprompt_opened",))?;
    }
    trace!("result=()");
    Ok(())
}

/// Prepare a generation or accepted proposal for the split worker.
/// Parameters: c - controller; target - generation target or None on apply; instructions - private revision text.
/// Returns: request, task, optional children, context flag and revision or None.
#[pyfunction]
pub(super) fn prepare_split<'py>(
    c: &Obj<'py>,
    target: &Obj<'py>,
    instructions: &Obj<'py>,
) -> PyResult<Option<(u64, Obj<'py>, Obj<'py>, bool, Obj<'py>)>> {
    trace!("c=<notes> target=<private> instructions=<private>");
    let applying = target.is_none();
    let revision = instructions.call_method0("strip")?;
    let (request, row, tasks, context) = if applying {
        let proposal = c.getattr("_task_split_result")?;
        let row = c.getattr("_task_split_target")?;
        if !ready(&proposal)? || row.is_none() {
            trace!("result=None");
            return Ok(None);
        }
        (
            c.getattr("_task_split_request_id")?.extract::<u64>()?,
            row,
            proposal.getattr("tasks")?,
            false,
        )
    } else {
        let request = next_request(c, "_task_split_request_id")?;
        let context = c.getattr("_backlog_review_active")?.is_truthy()?
            && target.getattr("project")?.is_truthy()?;
        c.setattr("_task_split_result", c.py().None())?;
        (
            request,
            target.clone(),
            c.py().None().into_bound(c.py()),
            context,
        )
    };
    c.setattr("_task_split_running", true)?;
    c.setattr("_task_split_applying", applying)?;
    paint(c, "task_split")?;
    if !applying {
        let fields = PyDict::new(c.py());
        fields.set_item("note_id", row.getattr("id")?)?;
        fields.set_item("reprompt", revision.is_truthy()?)?;
        c.getattr("logger")?.call_method(
            "info",
            ("notes_mode.py:task_split_started",),
            Some(&fields),
        )?;
    }
    trace!("result=({request},<note>,<tasks>,{context},<private>)");
    Ok(Some((request, row, tasks, context, revision)))
}

/// Generate a split with optional project context on the worker thread.
/// Parameters: c - controller; row - target entry; context - include project; revision - private instructions.
/// Returns: service proposal.
#[pyfunction]
pub(super) fn generate_split<'py>(
    c: &Obj<'py>,
    row: &Obj<'py>,
    context: bool,
    revision: &Obj<'py>,
) -> PyResult<Obj<'py>> {
    trace!("c=<notes> row=<note> context={context} revision=<private>");
    let args = PyDict::new(c.py());
    if context || revision.is_truthy()? {
        args.set_item("instructions", revision)?;
    }
    if context {
        let projects = c.getattr("store")?.call_method0("read_projects")?;
        args.set_item(
            "project",
            find(&projects, &row.getattr("project")?)?.map(|(_, project)| project),
        )?;
        args.set_item("stores", notes_project_export_stores(c, true)?)?;
        args.set_item(
            "project_prompt_service",
            c.getattr("project_prompt_service")?,
        )?;
    }
    let result = c
        .getattr("task_split_service")?
        .call_method("generate", (row,), Some(&args))?;
    trace!("result=<private>");
    Ok(result)
}

/// Replace the parent using the store's atomic backup-aware operation.
/// Parameters: c - controller; row - original parent; tasks - accepted children; factory - result type.
/// Returns: applied result or changed-parent failure.
#[pyfunction]
pub(super) fn apply_split<'py>(
    c: &Obj<'py>,
    row: &Obj<'py>,
    tasks: &Obj<'py>,
    factory: &Obj<'py>,
) -> PyResult<Obj<'py>> {
    trace!("c=<notes> row=<note> tasks=<private> factory=<result>");
    let args = [("backup", c.getattr("_notes_backup")?)].into_py_dict(c.py())?;
    let children = c.getattr("store")?.call_method(
        "replace_with_children_by_id",
        (row, tasks),
        Some(&args),
    )?;
    let result = if children.is_none() {
        factory.call(
            ("apply_failed",),
            Some(
                &[(
                    "detail",
                    "The parent task changed while the model was working",
                )]
                .into_py_dict(c.py())?,
            ),
        )?
    } else {
        factory.call1(("applied", snapshot(&children, Some("text"))?))?
    };
    trace!("result=<private>");
    Ok(result)
}

/// Publish the latest split result on the input thread.
/// Parameters: c - controller; pending - request and result or None.
/// Returns: None.
#[pyfunction]
pub(super) fn drain_split(c: &Obj, pending: &Obj) -> PyResult<()> {
    trace!("c=<notes> pending=<private>");
    if !pending.is_none()
        && pending
            .get_item(0)?
            .eq(c.getattr("_task_split_request_id")?)?
    {
        let result = pending.get_item(1)?;
        c.setattr("_task_split_result", &result)?;
        c.setattr("_task_split_running", false)?;
        c.setattr("_task_split_applying", false)?;
        let status = result.getattr("status")?;
        let fields = PyDict::new(c.py());
        fields.set_item("status", &status)?;
        fields.set_item("count", result.getattr("tasks")?.len()?)?;
        c.getattr("logger")?.call_method(
            "info",
            ("notes_mode.py:task_split_complete",),
            Some(&fields),
        )?;
        if status.eq("applied")? {
            applied(c)?;
        } else if c.getattr("active")?.is_truthy()? && c.getattr("mode")?.eq("task_split")? {
            paint(c, "task_split")?;
        }
    }
    trace!("result=()");
    Ok(())
}
