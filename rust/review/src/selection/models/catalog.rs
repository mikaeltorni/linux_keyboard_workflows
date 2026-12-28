//! Silent hotkey-thread catalog access and discovery completion.
use super::*;

/// Build the ordered provider groups or flat model cycle.
/// Parameters: api - model facade; c - controller; grouped - omit the clear row and group by harness.
/// Returns: immutable menu rows.
#[pyfunction]
pub(super) fn notes_model_rows<'py>(
    api: &Obj<'py>,
    c: &Obj<'py>,
    grouped: bool,
) -> PyResult<Bound<'py, PyTuple>> {
    let py = c.py();
    let mut rows = Vec::new();
    if !grouped {
        rows.push((py.None(), py.None()).into_pyobject(py)?.into_any());
    }
    for pair in api.getattr("_AGENT_CLIS")?.try_iter()? {
        let cli = pair?.get_item(1)?;
        let mut group = vec![];
        for option in c
            .call_method1("_enabled_catalog_options", (&cli,))?
            .try_iter()?
        {
            let row = (option?.getattr("model_id")?, &cli)
                .into_pyobject(py)?
                .into_any();
            if grouped {
                group.push(row)
            } else {
                rows.push(row)
            }
        }
        if !group.is_empty() {
            rows.push(
                (cli, PyTuple::new(py, group)?)
                    .into_pyobject(py)?
                    .into_any(),
            );
        }
    }
    PyTuple::new(py, rows)
}

/// Resolve model identifiers, launch flags and legacy aliases.
/// Parameters: api - model facade; c - controller; cli - provider; selection - optional stored value.
/// Returns: matching option or None.
#[pyfunction]
pub(super) fn notes_model_option_for_selection<'py>(
    api: &Obj<'py>,
    c: &Obj<'py>,
    cli: &str,
    selection: Option<&str>,
) -> PyResult<Option<Obj<'py>>> {
    let wanted = selection.unwrap_or_default().trim();
    if wanted.is_empty() {
        return Ok(None);
    }
    for option in c.call_method1("_catalog_options_for", (cli,))?.try_iter()? {
        let option = option?;
        if option.getattr("model_id")?.eq(wanted)?
            || option.getattr("launch_value")?.eq(wanted)?
            || option.getattr("aliases")?.contains(wanted)?
        {
            return Ok(Some(option));
        }
    }
    Ok(Some(api.call_method1("model_option_for", (cli, wanted))?))
}

/// Get the ordered harness list.
/// Parameters: api - model facade.
/// Returns: all harness rows.
#[pyfunction]
pub(super) fn notes_model_catalog_harness_rows<'py>(api: &Obj<'py>) -> PyResult<Obj<'py>> {
    api.getattr("_AGENT_CLIS")
}

/// Load the selected harness including disabled models.
/// Parameters: c - controller.
/// Returns: all catalog rows.
#[pyfunction]
pub(super) fn notes_model_catalog_model_rows<'py>(c: &Obj<'py>) -> PyResult<Obj<'py>> {
    let cli = c
        .getattr("_model_catalog_harness")?
        .extract::<Option<String>>()?
        .unwrap_or_default();
    c.call_method1("_catalog_options_for", (cli,))
}

/// Apply catalog preferences to a single provider.
/// Parameters: c - controller; cli - harness.
/// Returns: enabled options in display order.
#[pyfunction]
pub(super) fn notes_enabled_catalog_options<'py>(c: &Obj<'py>, cli: &str) -> PyResult<Obj<'py>> {
    c.getattr("model_catalog_preferences")?.call_method1(
        "enabled_options",
        (cli, c.call_method1("_catalog_options_for", (cli,))?),
    )
}

/// Redirect legacy NVIDIA entries that belong to Codex.
/// Parameters: api - model facade; cli - harness; model - optional model identifier.
/// Returns: launch harness.
#[pyfunction]
pub(super) fn notes_launch_harness_for_model(
    api: &Obj,
    cli: String,
    model: Option<&str>,
) -> PyResult<String> {
    if cli == "na"
        && !api
            .call_method1(
                "model_option_for",
                ("ca", model.unwrap_or_default().trim_start_matches('-')),
            )?
            .is_none()
    {
        return Ok("ca".into());
    }
    Ok(cli)
}

/// Merge only previously unseen models into preferences.
/// Parameters: c - controller; cli - harness; rows - discovered options.
/// Returns: None.
fn merge(c: &Obj, cli: &Obj, rows: &Obj) -> PyResult<()> {
    let old = PySet::empty(c.py())?;
    for option in c.call_method1("_catalog_options_for", (cli,))?.try_iter()? {
        old.add(option?.getattr("model_id")?)?;
    }
    c.getattr("_model_catalog_discovered")?
        .set_item(cli, rows)?;
    let mut fresh = vec![];
    for row in rows.try_iter()? {
        let row = row?;
        if !old.contains(row.getattr("model_id")?)? {
            fresh.push(row);
        }
    }
    c.getattr("model_catalog_preferences")?
        .call_method1("include_new_models", (cli, PyTuple::new(c.py(), fresh)?))?;
    event!(c,"notes_mode.py__model_catalog_refresh_complete","harness"=>cli,"discovered"=>rows.len()?);
    Ok(())
}

/// Apply discovery after the adapter releases its result lock.
/// Parameters: c - controller; result - optional worker result.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_drain_model_catalog_refresh(c: &Obj, result: &Obj) -> PyResult<()> {
    if result.is_none() {
        return Ok(());
    }
    let cli = result.get_item(0)?;
    let error = result.get_item(2)?;
    c.setattr("_model_catalog_refresh_pending", false)?;
    if error.is_truthy()? {
        let fields = [("harness", cli), ("error", error)].into_py_dict(c.py())?;
        c.getattr("logger")?.call_method(
            "warn",
            ("notes_mode.py:model_catalog_refresh_failed",),
            Some(&fields),
        )?;
    } else {
        merge(c, &cli, &result.get_item(1)?)?;
    }
    if c.getattr("mode")?.eq("model_catalog")? {
        let cursor = c
            .getattr("_model_catalog_model_cursor")?
            .extract::<isize>()?;
        let last = c
            .call_method0("_model_catalog_model_rows")?
            .len()?
            .saturating_sub(1);
        c.setattr("_model_catalog_model_cursor", cursor.min(last as isize))?;
        paint(c, "model_catalog")?;
    }
    Ok(())
}
