//! Model and effort selection on the silent keyboard thread.
use super::{dates::selected, input::swallowed, screens::paint, Obj};
use pyo3::{
    exceptions::PyException,
    prelude::*,
    types::{IntoPyDict, PyDict, PySet, PyTuple},
};
mod catalog;
mod effort;

/// Return the next model position, preferring the current harness over a fallback.
/// Parameters: c - controller; cycle - nonempty ordered pairs; harness - current provider; model - stored identifier; direction - cycle direction.
/// Returns: new model and harness pair.
fn next_model<'py>(
    c: &Obj,
    cycle: &Obj<'py>,
    harness: &Obj,
    model: &Obj,
    direction: &str,
) -> PyResult<Obj<'py>> {
    let cli = harness.extract::<Option<String>>()?.unwrap_or_default();
    let option = c.call_method1("_model_option_for_selection", (cli, model))?;
    let mut fallback = None;
    for (index, row) in cycle.try_iter()?.enumerate() {
        let row = row?;
        let id = row.get_item(0)?;
        if id.eq(model)? || (!option.is_none() && id.eq(option.getattr("model_id")?)?) {
            fallback.get_or_insert(index);
            if harness.is_none() || row.get_item(1)?.eq(harness)? {
                fallback = Some(index);
                break;
            }
        }
    }
    let count = cycle.len()?;
    let step = if direction == "forward" { 1 } else { count - 1 };
    cycle.get_item((fallback.unwrap_or(0) + step) % count)
}

/// Select a catalog model for the active note or draft.
/// Parameters: c - controller; direction - cycle direction; compose - edit the draft.
/// Returns: key routing decision.
#[pyfunction]
fn notes_cycle_model<'py>(c: &Obj<'py>, direction: &str, compose: bool) -> PyResult<Obj<'py>> {
    let cycle = c.call_method0("_model_cycle")?;
    if cycle.is_empty()? {
        return swallowed(c);
    }
    if compose {
        let harness = c.getattr("_compose_agent_harness")?;
        let model = c.getattr("_compose_agent_model")?;
        let row = next_model(c, &cycle, &harness, &model, direction)?;
        let id = row.get_item(0)?;
        let cli = row.get_item(1)?;
        let effort = c.call_method1(
            "_closest_effort_for_model",
            (&id, &cli, c.getattr("_compose_agent_effort")?),
        )?;
        c.setattr("_compose_agent_harness", &cli)?;
        c.setattr("_compose_agent_model", &id)?;
        c.setattr("_compose_agent_effort", &effort)?;
        event!(c,"notes_mode.py__compose_cycle_model","direction"=>direction,"from_harness"=>harness,"to_harness"=>cli,"from_model"=>model,"to_model"=>&id,"to_effort"=>&effort);
        paint(c, "compose")?;
        c.call_method1(
            "_show_model_cycle_toast",
            ("compose", id, effort, direction),
        )?;
    } else if let Some((target, index)) = selected(c)? {
        let row = next_model(
            c,
            &cycle,
            &target.getattr("agent_harness")?,
            &target.getattr("agent_model")?,
            direction,
        )?;
        let fields = [("action", "cycle_model")].into_py_dict(c.py())?;
        return c.call_method(
            "_persist_model_selection",
            (index, target, row.get_item(0)?, row.get_item(1)?, direction),
            Some(&fields),
        );
    }
    swallowed(c)
}

/// Compare all three saved agent fields.
/// Parameters: entry - stored note; preset - candidate configuration.
/// Returns: whether all settings match.
#[pyfunction]
fn notes_note_matches_agent_preset(entry: &Obj, preset: &Obj) -> PyResult<bool> {
    for field in ["harness", "model", "effort"] {
        if !entry
            .getattr(format!("agent_{field}"))?
            .eq(preset.getattr(field)?)?
        {
            return Ok(false);
        }
    }
    Ok(true)
}

/// Consult only the cached model provider.
/// Parameters: c - controller; entry - optional note.
/// Returns: observed model or None when unavailable.
#[pyfunction]
fn notes_live_agent_model_for_entry<'py>(
    c: &Obj<'py>,
    entry: &Obj<'py>,
) -> PyResult<Option<Obj<'py>>> {
    if entry.is_none() {
        return Ok(None);
    }
    let provider = c.getattr("_agent_model_provider")?;
    if provider.is_none() {
        return Ok(None);
    }
    let id = entry.getattr("id")?;
    match provider.call1((&id,)) {
        Ok(model) => Ok(Some(model)),
        Err(e) if e.is_instance_of::<PyException>(c.py()) => {
            let fields = PyDict::new(c.py());
            fields.set_item("note_id", id)?;
            fields.set_item("error", e.value(c.py()).str()?)?;
            c.getattr("logger")?.call_method(
                "warn",
                ("notes_mode.py:live_agent_model_provider_failed",),
                Some(&fields),
            )?;
            Ok(None)
        }
        Err(e) => Err(e),
    }
}

/// Resolve configuration by unified row.
/// Parameters: c - controller; index - display row.
/// Returns: whether the entry is ready.
#[pyfunction]
fn notes_note_has_full_agent_config(c: &Obj, index: isize) -> PyResult<bool> {
    c.call_method1(
        "_entry_has_full_agent_config",
        (c.call_method1("_entry_at_unified_index", (index,))?,),
    )?
    .is_truthy()
}

/// Check harness-specific requirements for a complete configuration.
/// Parameters: api - model facade; entry - optional note.
/// Returns: whether configuration is sufficient for launch.
#[pyfunction]
fn notes_entry_has_full_agent_config(api: &Obj, entry: &Obj) -> PyResult<bool> {
    if entry.is_none() {
        return Ok(false);
    }
    let cli = entry.getattr("agent_harness")?;
    if !cli.is_truthy()? {
        return Ok(false);
    }
    if matches!(cli.extract::<String>()?.as_str(), "ga" | "oa" | "qa" | "na")
        && entry.getattr("agent_model")?.is_none()
    {
        return Ok(true);
    }
    Ok((!api.getattr("_AGENT_MODELS")?.contains(&cli)?
        && !api.getattr("_AGENT_EFFORT_CLIS")?.contains(&cli)?)
        || entry.getattr("agent_model")?.is_truthy()?
        || entry.getattr("agent_effort")?.is_truthy()?)
}

/// Complete the current note, preset, or launch flow.
/// Parameters: c - controller.
/// Returns: key routing decision from the chosen action.
#[pyfunction]
fn notes_finish_agent_stage<'py>(c: &Obj<'py>) -> PyResult<Obj<'py>> {
    let method = if !c.getattr("_agent_config_store")?.is_none() {
        "_save_note_agent_config"
    } else if c.getattr("_agent_preset_mode")?.is_truthy()? {
        "_save_agent_preset"
    } else {
        "_launch_agent"
    };
    c.call_method0(method)
}

/// Bind model selection operations to the review extension.
/// Parameters: module - Python extension.
/// Returns: None.
pub(super) fn register(module: &Bound<PyModule>) -> PyResult<()> {
    keyboard_workflows::trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(notes_cycle_model, module)?)?;
    module.add_function(wrap_pyfunction!(notes_note_matches_agent_preset, module)?)?;
    module.add_function(wrap_pyfunction!(notes_live_agent_model_for_entry, module)?)?;
    module.add_function(wrap_pyfunction!(notes_note_has_full_agent_config, module)?)?;
    module.add_function(wrap_pyfunction!(notes_entry_has_full_agent_config, module)?)?;
    module.add_function(wrap_pyfunction!(notes_finish_agent_stage, module)?)?;
    module.add_function(wrap_pyfunction!(effort::notes_nudge_effort, module)?)?;
    module.add_function(wrap_pyfunction!(catalog::notes_model_rows, module)?)?;
    module.add_function(wrap_pyfunction!(
        catalog::notes_model_option_for_selection,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        catalog::notes_model_catalog_harness_rows,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        catalog::notes_model_catalog_model_rows,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        catalog::notes_drain_model_catalog_refresh,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        catalog::notes_launch_harness_for_model,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        catalog::notes_enabled_catalog_options,
        module
    )?)?;
    keyboard_workflows::trace!("result=()");
    Ok(())
}
