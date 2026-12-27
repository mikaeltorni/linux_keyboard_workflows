//! Converge marked notes against their current sorted positions.
use super::*;
use pyo3::types::PySet;

/// Select a store mutation, checking the current value and any project override.
/// Parameters: c - controller; row - target note; kind - attribute; value - requested state.
/// Returns: method and whether to pass the requested state, or no change.
pub(super) fn mutation(
    c: &Obj,
    row: &Obj,
    kind: &str,
    value: &Obj,
) -> PyResult<Option<(&'static str, bool)>> {
    trace!("c=<controller> row=<note> kind={kind} value=<private>");
    let (field, method, set) = match kind {
        "priority" => ("priority", "set_priority_at", true),
        "chronotype" => ("chronotype", "set_chronotype_at", true),
        "project" => ("project", "set_project_at", true),
        "bell" => ("notify", "toggle_notification_at", false),
        "pin" => ("pinned", "toggle_pin_at", false),
        "night_mode" => ("night_mode", "toggle_night_mode_at", false),
        "cannot_one_agent" => ("cannot_one_agent", "toggle_cannot_one_agent_at", false),
        "bench" => ("benched", "toggle_benched_at", false),
        _ => {
            trace!("result=None");
            return Ok(None);
        }
    };
    let result = (!row.getattr(field)?.eq(value)?
        && !(kind == "cannot_one_agent" && blocked(c, row)?))
    .then_some((method, set));
    trace!("result={result:?}");
    Ok(result)
}

/// Update the selected store at a resolved index.
/// Parameters: source - owner; index - sorted position; action - store method and setter flag; value - attribute value.
/// Returns: None.
pub(super) fn write(source: &Obj, index: usize, action: (&str, bool), value: &Obj) -> PyResult<()> {
    trace!("source=<store> index={index} action={action:?} value=<private>");
    if action.1 {
        source.call_method1(action.0, (index, value))?;
    } else {
        source.call_method1(action.0, (index,))?;
    }
    trace!("result=()");
    Ok(())
}

/// Preserve unrelated note metadata when applying a harness or reasoning override.
/// Parameters: c - controller; source - owner; row - entry; index - sorted position; kind - agent or effort; value - requested settings.
/// Returns: whether settings changed.
fn agent(
    c: &Obj,
    source: &Obj,
    row: &Obj,
    index: usize,
    kind: &str,
    value: &Obj,
) -> PyResult<bool> {
    trace!("c=<controller> source=<store> row=<note> index={index} kind={kind} value=<private>");
    let (h, m, e) = if kind == "agent" {
        (value.get_item(0)?, value.get_item(1)?, value.get_item(2)?)
    } else {
        (
            row.getattr("agent_harness")?,
            row.getattr("agent_model")?,
            value.clone(),
        )
    };
    let effort = c.call_method1("_closest_effort_for_model", (&m, &h, e))?;
    let changed = !row.getattr("agent_harness")?.eq(&h)?
        || !row.getattr("agent_model")?.eq(&m)?
        || !row.getattr("agent_effort")?.eq(&effort)?;
    if changed {
        let kw = PyDict::new(c.py());
        for key in [
            "deadline",
            "event_date",
            "notify_before",
            "notify",
            "priority",
            "project",
            "daily",
        ] {
            kw.set_item(key, row.getattr(key)?)?;
        }
        kw.set_item("tags", row.getattr("tags")?.extract::<Vec<String>>()?)?;
        kw.set_item("agent_harness", h)?;
        kw.set_item("agent_model", m)?;
        kw.set_item("agent_effort", effort)?;
        source.call_method(
            "update_text_and_metadata_at",
            (index, row.getattr("text")?),
            Some(&kw),
        )?;
    }
    trace!("result={changed}");
    Ok(changed)
}

/// Apply tag membership without reordering unaffected tags.
/// Parameters: source - owner; row - note; index - store position; kind - tags or tag_toggle; value - requested tags or membership action.
/// Returns: whether the tag set changed.
fn tags(source: &Obj, row: &Obj, index: usize, kind: &str, value: &Obj) -> PyResult<bool> {
    trace!("source=<store> row=<note> index={index} kind={kind} value=<private>");
    let before = row.getattr("tags")?.extract::<Vec<String>>()?;
    let mut after = before.clone();
    if kind == "tags" {
        after = if value.is_truthy()? {
            value.extract()?
        } else {
            vec![]
        };
        if PySet::new(row.py(), &before)?.eq(PySet::new(row.py(), &after)?)? {
            trace!("result=false");
            return Ok(false);
        }
    } else {
        let (tag, remove): (String, bool) = value.extract()?;
        if remove {
            after.retain(|t| t != &tag);
        } else if !after.contains(&tag) {
            after.push(tag);
        }
    }
    let changed = after != before;
    if changed {
        source.call_method1("set_tags_at", (index, after))?;
    }
    trace!("result={changed}");
    Ok(changed)
}

/// Resolve each marked identifier after edits that may have changed the sort order.
/// Parameters: c - controller; kind - attribute; value - requested state; skip - already updated cursor note.
/// Returns: None.
#[pyfunction]
pub(super) fn apply_marked(c: &Obj, kind: &str, value: &Obj, skip: &Obj) -> PyResult<()> {
    trace!("c=<notes> kind={kind} value=<private> skip=<private>");
    for id in c.getattr("_marked_ids")?.try_iter()? {
        let id = id?;
        if id.eq(skip)? {
            continue;
        }
        let source = c.call_method1("_store_for_note_id", (&id,))?;
        if source.is_none() {
            continue;
        }
        let Some((index, row)) = find(&source.call_method0("read_entries_sorted")?, &id)? else {
            continue;
        };
        match kind {
            "tags" | "tag_toggle" => {
                if !tags(&source, &row, index, kind, value)? && kind == "tag_toggle" {
                    continue;
                }
            }
            "agent" | "effort" => {
                if !agent(c, &source, &row, index, kind, value)? {
                    continue;
                }
            }
            "project" | "bench" => {}
            _ => {
                if let Some(action) = mutation(c, &row, kind, value)? {
                    write(&source, index, action, value)?;
                } else if kind == "cannot_one_agent" && !row.getattr(kind)?.eq(value)? {
                    continue;
                }
            }
        }
        log_change(c, "notes_mode.py__apply_to_marked", &id, kind, value)?;
    }
    trace!("result=()");
    Ok(())
}

/// Apply an armed sweep at the cursor and preserve the selected identity unless pinning.
/// Parameters: c - controller; history - whether viewing a secondary list.
/// Returns: None.
#[pyfunction]
pub(super) fn sweep_attribute(c: &Obj, history: bool) -> PyResult<()> {
    trace!("c=<notes> history={history}");
    let action = c.getattr("_sweep_action")?;
    if !history && !action.is_none() {
        if let Some((row, i)) = selected(c)? {
            let source = c.call_method0("_active_store_for_cursor")?;
            let kind = action.get_item(0)?.extract::<String>()?;
            let value = action.get_item(1)?;
            if matches!(
                kind.as_str(),
                "priority" | "bell" | "project" | "pin" | "night_mode" | "cannot_one_agent"
            ) {
                if let Some(change) = mutation(c, &row, &kind, &value)? {
                    write(
                        &source,
                        c.call_method1("_store_index", (i,))?.extract()?,
                        change,
                        &value,
                    )?;
                    let id = row.getattr("id")?;
                    log_change(c, "notes_mode.py__apply_sweep", &id, &kind, &value)?;
                    if kind == "pin" {
                        c.call_method0("_reload_active_keeping_cursor")?;
                    } else {
                        c.call_method1("_reload_active_selection", (id,))?;
                    }
                }
            }
        }
    }
    trace!("result=()");
    Ok(())
}

/// Report an applied sweep or group action to the controller.
/// Parameters: c - controller; event - action name; id - target; kind - attribute; value - new state.
/// Returns: None.
fn log_change(c: &Obj, event: &str, id: &Obj, kind: &str, value: &Obj) -> PyResult<()> {
    trace!("c=<notes> event={event} id=<private> kind={kind} value=<private>");
    let kw = PyDict::new(c.py());
    kw.set_item("note_id", id)?;
    kw.set_item("kind", kind)?;
    kw.set_item("value", value)?;
    c.call_method("log_entry", (event,), Some(&kw))?;
    trace!("result=()");
    Ok(())
}
