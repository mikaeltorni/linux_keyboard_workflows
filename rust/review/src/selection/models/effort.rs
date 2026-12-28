//! Silent reasoning effort adjustments for drafting and browsing.
use super::*;

/// Select a supported effort or clear the setting below the first rung.
/// Parameters: ladder - ordered effort labels; current - normalized effort; direction - requested adjustment.
/// Returns: replacement value or no operation.
fn step(ladder: &[String], current: Option<String>, direction: &str) -> Option<Option<String>> {
    let pos = ladder.iter().position(|v| Some(v) == current.as_ref());
    if direction == "up" {
        return Some(
            ladder
                .get(pos.map_or(0, |i| i + 1).min(ladder.len() - 1))
                .cloned(),
        );
    }
    current?;
    Some(
        pos.and_then(|i| i.checked_sub(1))
            .map(|i| ladder[i].clone()),
    )
}

/// Update the selected note without changing unrelated metadata.
/// Parameters: c - controller; target - selected note; index - display row; effort - replacement level.
/// Returns: None.
fn persist(c: &Obj, target: &Obj, index: isize, effort: &Option<String>) -> PyResult<()> {
    let fields = PyDict::new(c.py());
    for key in [
        "deadline",
        "event_date",
        "notify_before",
        "notify",
        "priority",
        "project",
        "daily",
        "agent_harness",
        "agent_model",
    ] {
        fields.set_item(key, target.getattr(key)?)?;
    }
    fields.set_item(
        "tags",
        c.py()
            .import("builtins")?
            .call_method1("list", (target.getattr("tags")?,))?,
    )?;
    fields.set_item("agent_effort", effort)?;
    c.call_method0("_active_store_for_cursor")?.call_method(
        "update_text_and_metadata_at",
        (
            c.call_method1("_store_index", (index,))?,
            target.getattr("text")?,
        ),
        Some(&fields),
    )?;
    Ok(())
}

/// Resolve the canonical or provider-specific effort ladder.
/// Parameters: api - model facade; c - controller; cli - provider; model - stored identifier.
/// Returns: resolved model and ordered effort labels.
fn levels<'py>(
    api: &Obj,
    c: &Obj<'py>,
    cli: &str,
    model: &Obj<'py>,
) -> PyResult<(Obj<'py>, Vec<String>)> {
    if cli.is_empty() {
        return Ok((
            c.py().None().into_bound(c.py()),
            api.getattr("_REASONING_EFFORT_LEVELS")?.extract()?,
        ));
    }
    let id = c
        .call_method1("_resolved_agent_metadata", (cli, model, c.py().None()))?
        .get_item(0)?;
    let mut ladder = vec![];
    for row in c
        .call_method1("_catalog_effort_rows", (cli, &id))?
        .try_iter()?
    {
        ladder.push(row?.get_item(0)?.extract()?);
    }
    Ok((id, ladder))
}

/// Apply one effort adjustment and repaint the affected screen.
/// Parameters: api - model facade; c - controller; direction - requested adjustment; compose - edit draft.
/// Returns: consumed key.
#[pyfunction]
pub(super) fn notes_nudge_effort<'py>(
    api: &Obj,
    c: &Obj<'py>,
    direction: &str,
    compose: bool,
) -> PyResult<Obj<'py>> {
    let (target, index, prefix, action) = if compose {
        (
            c.clone(),
            0,
            "_compose_agent_",
            "notes_mode.py__compose_nudge_reasoning_effort",
        )
    } else if let Some((note, index)) = selected(c)? {
        (
            note,
            index,
            "agent_",
            "notes_mode.py__nudge_reasoning_effort",
        )
    } else {
        return swallowed(c);
    };
    let current = target.getattr(format!("{prefix}effort"))?;
    let cli = target
        .getattr(format!("{prefix}harness"))?
        .extract::<Option<String>>()?
        .unwrap_or_default();
    let (model, ladder) = levels(api, c, &cli, &target.getattr(format!("{prefix}model"))?)?;
    let fields = PyDict::new(c.py());
    fields.set_item("direction", direction)?;
    if !compose {
        fields.set_item("note_id", target.getattr("id")?)?;
    }
    if ladder.is_empty() {
        fields.set_item("harness", (!cli.is_empty()).then_some(cli))?;
        fields.set_item("model", model)?;
        fields.set_item("reason", "model_has_no_reasoning_control")?;
        c.call_method("log_entry", (format!("{action}_ignored"),), Some(&fields))?;
    } else {
        let normalized = if !cli.is_empty() && !current.is_none() {
            c.call_method1("_closest_effort_for_model", (model, cli, &current))?
                .extract()?
        } else {
            current.extract()?
        };
        if let Some(value) = step(&ladder, normalized, direction) {
            if compose {
                c.setattr("_compose_agent_effort", &value)?;
            } else {
                persist(c, &target, index, &value)?;
            }
            fields.set_item("from_effort", current)?;
            fields.set_item("to_effort", &value)?;
            c.call_method("log_entry", (action,), Some(&fields))?;
            if compose {
                paint(c, "compose")?;
            } else {
                let skip = [("skip_id", target.getattr("id")?)].into_py_dict(c.py())?;
                c.call_method("_apply_to_marked", ("effort", value), Some(&skip))?;
            }
        }
    }
    if !compose {
        c.call_method1("_reload_active_selection", (target.getattr("id")?,))?;
        paint(c, "view")?;
    }
    swallowed(c)
}
