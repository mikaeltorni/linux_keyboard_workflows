//! Prepare refinement workers and check every original before applying accepted edits.
use super::*;

/// Open refinement and preserve existing workers if already running.
/// Parameters: c - controller; target - optional review entry; color - refinement color.
/// Returns: None.
#[pyfunction]
pub(super) fn start_refinement<'py>(c: &Obj<'py>, target: &Obj<'py>, color: &Obj) -> PyResult<()> {
    trace!("c=<notes> target=<private> color={color:?}");
    let rows = targets(c, target)?;
    if rows.is_truthy()? {
        mode(c, "goal_refinement", color)?;
        if c.getattr("_goal_refinement_running")?.is_truthy()? {
            paint(c, "goal_refinement")?;
        } else {
            c.setattr("_goal_refinement_targets", &rows)?;
            let owners = PyDict::new(c.py());
            for row in rows.try_iter()? {
                let row = row?;
                let owner = source(c, &row)?;
                if !owner.is_none() {
                    owners.set_item(row.getattr("id")?, owner)?;
                }
            }
            c.setattr("_goal_refinement_stores", owners)?;
            c.setattr("_goal_questions", PyTuple::empty(c.py()))?;
            c.getattr("_goal_answer_editor")?
                .call_method1("reset", ("",))?;
            c.call_method0("_queue_goal_generation")?;
        }
    }
    trace!("result=()");
    Ok(())
}

/// Capture generation inputs or original and accepted text before starting a worker.
/// Parameters: c - controller; applying - persist a ready proposal; progress - progress type.
/// Returns: request and worker arguments or None for an unavailable proposal.
#[pyfunction]
pub(super) fn prepare_refinement<'py>(
    c: &Obj<'py>,
    applying: bool,
    progress: &Obj<'py>,
) -> PyResult<Option<(u64, Obj<'py>, Obj<'py>, Obj<'py>)>> {
    trace!("c=<notes> applying={applying} progress=<type>");
    let proposal = c.getattr("_goal_refinement_result")?;
    if applying && !ready(&proposal)? {
        trace!("result=None");
        return Ok(None);
    }
    let (id, message) = if applying {
        (
            c.getattr("_goal_refinement_request_id")?.extract::<u64>()?,
            "Backing up notes…",
        )
    } else {
        c.setattr("_goal_refinement_result", c.py().None())?;
        (next_request(c, "_goal_refinement_request_id")?, "Queued…")
    };
    c.setattr("_goal_refinement_running", true)?;
    c.setattr("_goal_refinement_applying", applying)?;
    c.setattr("_goal_refinement_progress", progress.call1((0, message))?)?;
    paint(c, "goal_refinement")?;
    let targets = c.getattr("_goal_refinement_targets")?;
    let result = if applying {
        (
            id,
            index_by(&targets, "id", true)?.into_any(),
            index_by(&proposal.getattr("refined_notes")?, "note_id", true)?.into_any(),
            c.py().None().into_bound(c.py()),
        )
    } else {
        (
            id,
            targets,
            c.getattr("_goal_questions")?,
            notes_project_export_stores(c, true)?.into_any(),
        )
    };
    trace!("result=({id},<private>,<private>,<stores>)");
    Ok(Some(result))
}

/// Submit a refinement request using the captured questions and original answers.
/// Parameters: c - controller; notes - original entries; questions - clarification questions; context - workflow stores; answers - unmodified response; callback - progress sink.
/// Returns: service response.
#[pyfunction]
pub(super) fn generate_refinement<'py>(
    c: &Obj<'py>,
    notes: &Obj<'py>,
    questions: &Obj<'py>,
    context: &Obj<'py>,
    answers: &Obj<'py>,
    callback: &Obj<'py>,
) -> PyResult<Obj<'py>> {
    trace!("c=<notes> notes=<private> questions=<private> context=<stores> answers=<private> callback=<sink>");
    let projects = index_by(
        &c.getattr("store")?.call_method0("read_projects")?,
        "id",
        false,
    )?;
    let log = PyDict::new(c.py());
    log.set_item("note_ids", snapshot(notes, Some("id"))?.to_list())?;
    log.set_item("questions", questions.len()?)?;
    log.set_item("answers", answers.call_method0("strip")?.is_truthy()?)?;
    c.getattr("logger")?.call_method(
        "info",
        ("notes_mode.py:goal_refinement_start",),
        Some(&log),
    )?;
    let args = PyDict::new(c.py());
    args.set_item("projects", projects)?;
    for (key, value) in [
        ("notes", notes),
        ("stores", context),
        ("clarification_questions", questions),
        ("clarification_answers", answers),
        ("progress_callback", callback),
    ] {
        args.set_item(key, value)?;
    }
    let result = c
        .getattr("goal_refinement_service")?
        .call_method("generate", (), Some(&args))?;
    trace!("result=<private>");
    Ok(result)
}

/// Reject unresolved or changed targets before backups and writes.
/// Parameters: owners - target stores; originals - original text by identity.
/// Returns: None.
fn validate(owners: &Obj, originals: &Obj) -> PyResult<()> {
    trace!("owners=<stores> originals=<private>");
    if !owners
        .call_method0("keys")?
        .eq(originals.call_method0("keys")?)?
    {
        return Err(PyRuntimeError::new_err(
            "A selected note could not be resolved; nothing was applied",
        ));
    }
    for id in owners.try_iter()? {
        let id = id?;
        let rows = owners.get_item(&id)?.call_method0("read_entries_sorted")?;
        if let Some((_, row)) = find(&rows, &id)? {
            if row.getattr("text")?.eq(originals.get_item(&id)?)? {
                continue;
            }
        }
        return Err(PyRuntimeError::new_err(
            "A selected note changed while Qwen was working; nothing was applied",
        ));
    }
    trace!("result=()");
    Ok(())
}

/// Preserve the original wording for later restoration while updating by identity.
/// Parameters: owners - target stores; refined - accepted text by identity.
/// Returns: None.
fn write_notes(owners: &Obj, refined: &Obj) -> PyResult<()> {
    trace!("owners=<stores> refined=<private>");
    let args = [("record_original", true)].into_py_dict(owners.py())?;
    for id in owners.try_iter()? {
        let id = id?;
        if owners
            .get_item(&id)?
            .call_method(
                "update_text_by_id",
                (&id, refined.get_item(&id)?),
                Some(&args),
            )?
            .is_none()
        {
            return Err(PyRuntimeError::new_err(format!(
                "Could not update selected note {}",
                id.str()?
            )));
        }
    }
    trace!("result=()");
    Ok(())
}

/// Back up all notes and close the sync batch even when a write fails.
/// Parameters: c - controller; originals - expected text; refined - replacement text; callback - backup progress callback.
/// Returns: accepted note count.
#[pyfunction]
pub(super) fn apply_refinement(
    c: &Obj,
    originals: &Obj,
    refined: &Obj,
    callback: &Obj,
) -> PyResult<usize> {
    trace!("c=<notes> originals=<private> refined=<private> callback=<sink>");
    let owners = c.getattr("_goal_refinement_stores")?;
    validate(&owners, originals)?;
    callback.call0()?;
    let store = c.getattr("store")?;
    let backup = c.call_method1("_notes_backup", (store.getattr("path")?,))?;
    let fields = PyDict::new(c.py());
    let count = refined.len()?;
    fields.set_item("path", backup.str()?)?;
    fields.set_item("notes", count)?;
    c.getattr("logger")?.call_method(
        "info",
        ("notes_mode.py:goal_refinement_backup_created",),
        Some(&fields),
    )?;
    store.call_method0("begin_sync_batch")?;
    let result = write_notes(&owners, refined);
    store.call_method0("end_sync_batch")?;
    result?;
    trace!("result={count}");
    Ok(count)
}

/// Apply progress on the input thread and resume backlog review after a save.
/// Parameters: c - controller; pending - most recent progress and optional result.
/// Returns: None.
#[pyfunction]
pub(super) fn drain_refinement(c: &Obj, pending: &Obj) -> PyResult<()> {
    trace!("c=<notes> pending=<private>");
    if pending.is_none() {
        trace!("result=()");
        return Ok(());
    }
    c.setattr("_goal_refinement_progress", pending.get_item(0)?)?;
    let result = pending.get_item(1)?;
    if !result.is_none() {
        c.setattr("_goal_refinement_result", &result)?;
        c.setattr("_goal_refinement_running", false)?;
        c.setattr("_goal_refinement_applying", false)?;
        let status = result.getattr("status")?;
        let logger = c.getattr("logger")?;
        if status.eq("questions")? {
            c.setattr("_goal_questions", result.getattr("questions")?)?;
            c.getattr("_goal_answer_editor")?
                .call_method1("reset", ("",))?;
        } else if status.eq("ready")? || status.eq("applied")? {
            let saved = status.eq("applied")?;
            let (event, ids) = if saved {
                (
                    "notes_mode.py:goal_refinement_applied",
                    snapshot(&c.getattr("_goal_refinement_targets")?, Some("id"))?,
                )
            } else {
                (
                    "notes_mode.py:goal_refinement_text_ready",
                    snapshot(&result.getattr("refined_notes")?, Some("note_id"))?,
                )
            };
            logger.call_method(
                "info",
                (event,),
                Some(&[("note_ids", ids.to_list())].into_py_dict(c.py())?),
            )?;
            if saved {
                applied(c)?;
                trace!("result=()");
                return Ok(());
            }
        }
        let fields = PyDict::new(c.py());
        fields.set_item("status", status)?;
        fields.set_item("questions", result.getattr("questions")?.len()?)?;
        fields.set_item("notes", result.getattr("refined_notes")?.len()?)?;
        logger.call_method(
            "info",
            ("notes_mode.py:goal_refinement_complete",),
            Some(&fields),
        )?;
    }
    if c.getattr("active")?.is_truthy()? && c.getattr("mode")?.eq("goal_refinement")? {
        paint(c, "goal_refinement")?;
    }
    trace!("result=()");
    Ok(())
}
