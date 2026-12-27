//! Browse filtering, ordering, search and dimension labels.
use super::{filters::FIELDS, Obj};
use keyboard_workflows::trace;
use pyo3::{
    prelude::*,
    types::{IntoPyDict, PyDict, PyList, PySet},
};
use std::collections::{HashMap, HashSet};

/// Build the existing filter API keyword arguments.
/// Parameters: c - controller; workspace - use the workspace project set only.
/// Returns: dimension filters.
fn dimensions<'py>(c: &Obj<'py>, workspace: bool) -> PyResult<Bound<'py, PyDict>> {
    trace!("c=<notes> workspace={workspace}");
    let fields = PyDict::new(c.py());
    for (category, field) in FIELDS {
        let key = &field[1..];
        if !workspace {
            fields.set_item(key, c.getattr(field)?)?;
        } else if category == "projects" {
            fields.set_item(key, c.getattr("_workspace_filter")?)?;
        } else {
            fields.set_item(key, PySet::empty(c.py())?)?;
        }
    }
    trace!("result=<filters>");
    Ok(fields)
}

/// Ask the existing filter engine whether any dimension is enabled.
/// Parameters: c - controller; api - browse module.
/// Returns: true when filters are enabled.
#[pyfunction]
fn filters_active(c: &Obj, api: &Obj) -> PyResult<bool> {
    trace!("c=<notes> api=<browse>");
    let result = api
        .call_method("any_filter_active", (), Some(&dimensions(c, false)?))?
        .is_truthy()?;
    trace!("result={result}");
    Ok(result)
}

/// Reinsert due reminders in their original positions.
/// Parameters: c - controller; api - browse module; rows - workspace rows; filtered - matched rows.
/// Returns: matches plus due reminders.
fn reminders<'py>(
    c: &Obj<'py>,
    api: &Obj,
    rows: &Obj<'py>,
    filtered: Obj<'py>,
) -> PyResult<Obj<'py>> {
    trace!("c=<notes> api=<browse> rows=<private> filtered=<private>");
    let visible = PySet::empty(c.py())?;
    for row in filtered.try_iter()? {
        visible.add(row?.getattr("id")?)?;
    }
    let now = api
        .getattr("datetime")?
        .call_method1("now", (api.getattr("timezone")?.getattr("utc")?,))?;
    let bypass = PySet::empty(c.py())?;
    let result = PyList::empty(c.py());
    for row in rows.try_iter()? {
        let row = row?;
        if row.getattr("daily")?.is_truthy()? {
            continue;
        }
        let id = row.getattr("id")?;
        if !visible.contains(&id)? {
            if !row
                .call_method1("notification_is_due", (&now,))?
                .is_truthy()?
            {
                continue;
            }
            bypass.add(id)?;
        }
        result.append(row)?;
    }
    if bypass.is_empty() {
        trace!("result=<matches>");
        return Ok(filtered);
    }
    event!(c,"notes_mode.py__due_notification_filter_bypass","note_ids"=>c.py().import("builtins")?.getattr("sorted")?.call1((bypass,))?,"browse_filter"=>c.call_method0("_active_filter_label")?);
    trace!("result=<matches and reminders>");
    Ok(result.into_any())
}

/// Apply either workspace constraints or the complete browse filters.
/// Parameters: c - controller; api - browse module; rows - source entries; workspace - workspace-only pass; due - preserve reminders.
/// Returns: matching notes.
#[pyfunction]
fn filter_notes<'py>(
    c: &Obj<'py>,
    api: &Obj<'py>,
    rows: Obj<'py>,
    workspace: bool,
    due: bool,
) -> PyResult<Obj<'py>> {
    trace!("c=<notes> api=<browse> rows=<private> workspace={workspace} due={due}");
    if workspace
        && (!c.getattr("_workspace_filter_active")?.is_truthy()?
            || !c.getattr("_workspace_filter")?.is_truthy()?)
    {
        trace!("result=<rows>");
        return Ok(rows);
    }
    let rows = if workspace {
        rows
    } else {
        c.call_method1("_apply_workspace_filter", (rows,))?
    };
    if !workspace && c.getattr("_search_query")?.is_truthy()? {
        let searchable = PyList::empty(c.py());
        for row in rows.try_iter()? {
            let row = row?;
            if !row.getattr("daily")?.is_truthy()? {
                searchable.append(row)?;
            }
        }
        let result = c.call_method1("_apply_search", (searchable,))?;
        trace!("result=<search matches>");
        return Ok(result);
    }
    let fields = dimensions(c, workspace)?;
    if workspace {
        fields.set_item("groups", PyList::empty(c.py()))?;
        fields.set_item("exclude_daily", false)?;
    } else {
        fields.set_item("groups", c.getattr("_groups")?)?;
        fields.set_item("agent_defaults", api.getattr("_AGENT_FIXED_DEFAULTS")?)?;
    }
    let filtered = api.call_method("filter_browse_entries", (&rows,), Some(&fields))?;
    let result = if due {
        reminders(c, api, &rows, filtered)?
    } else {
        filtered
    };
    trace!("result=<filtered>");
    Ok(result)
}

/// Order filtered rows using the active sort mode.
/// Parameters: c - controller; api - browse module; rows - source notes; due - preserve due reminders.
/// Returns: ordered matches.
#[pyfunction]
fn ordered_notes<'py>(
    c: &Obj<'py>,
    api: &Obj<'py>,
    rows: &Obj<'py>,
    due: bool,
) -> PyResult<Obj<'py>> {
    trace!("c=<notes> api=<browse> rows=<private> due={due}");
    let filtered = c.call_method(
        "_apply_browse_filters",
        (rows,),
        Some(&[("preserve_due_notifications", due)].into_py_dict(c.py())?),
    )?;
    let result = if c.getattr("_chronotype_sort")?.is_truthy()? {
        api.call_method(
            "sort_by_chronotype",
            (filtered,),
            Some(&[("now", c.call_method0("_chronotype_sort_now")?)].into_py_dict(c.py())?),
        )?
    } else if c.getattr("_last_edited_sort")?.is_truthy()? {
        api.call_method1("sort_by_last_edited", (filtered,))?
    } else {
        filtered
    };
    trace!("result=<ordered matches>");
    Ok(result)
}

/// Toggle text search and restore the caret.
/// Parameters: c - controller.
/// Returns: None.
#[pyfunction]
fn search_mode(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    let mode = c.getattr("mode")?;
    if mode.eq("search")? {
        c.setattr("mode", "view")?;
    } else if mode.eq("view")? {
        c.setattr("mode", "search")?;
        let query = c.getattr("_search_query")?;
        c.setattr("_search_caret", query.len()?)?;
        event!(c,"notes_mode.py__toggle_search","query"=>query,"browse_filter_active"=>c.call_method0("_any_filter_active")?);
    } else {
        trace!("result=()");
        return Ok(());
    }
    c.getattr("overlay")?
        .call_method1("update", (c.call_method0("_render_view")?,))?;
    trace!("result=()");
    Ok(())
}

/// Index note metadata by identity.
/// Parameters: rows - tags or projects.
/// Returns: identity to name mapping.
fn names(rows: &Obj) -> PyResult<HashMap<String, String>> {
    trace!("rows=<private>");
    let mut result = HashMap::new();
    for row in rows.try_iter()? {
        let row = row?;
        result.insert(
            row.getattr("id")?.extract()?,
            row.getattr("name")?.extract()?,
        );
    }
    trace!("result=<names>");
    Ok(result)
}

/// Search note, project and tag text with the shared normalizer.
/// Parameters: c - controller; api - browse module; rows - candidate notes.
/// Returns: matching rows.
#[pyfunction]
fn search_notes<'py>(c: &Obj<'py>, api: &Obj, rows: Obj<'py>) -> PyResult<Obj<'py>> {
    trace!("c=<notes> api=<browse> rows=<private>");
    let query = c.getattr("_search_query")?;
    if !query.is_truthy()? {
        trace!("result=<rows>");
        return Ok(rows);
    }
    let normalize = api.getattr("_normalize")?;
    let query = normalize.call1((query,))?;
    let tags = names(&c.getattr("_tags")?)?;
    let projects = names(&c.getattr("_projects")?)?;
    let result = PyList::empty(c.py());
    for row in rows.try_iter()? {
        let row = row?;
        let id = row
            .getattr("project")?
            .extract::<Option<String>>()?
            .unwrap_or_default();
        let project = projects.get(&id).map_or("", String::as_str);
        let ids = row.getattr("tags")?.extract::<Vec<String>>()?;
        let labels = ids
            .iter()
            .map(|id| tags.get(id).map_or("", String::as_str))
            .collect::<Vec<_>>()
            .join(" ");
        let text = format!("{} {project} {labels}", row.getattr("text")?);
        if normalize.call1((text,))?.contains(&query)? {
            result.append(row)?;
        }
    }
    trace!("result=<matches>");
    Ok(result.into_any())
}

/// Deduplicate model or effort choices while retaining catalog order.
/// Parameters: api - browse module; models - select model choices.
/// Returns: display label and identity pairs.
#[pyfunction]
fn filter_choices(api: &Obj, models: bool) -> PyResult<Vec<(String, String)>> {
    trace!("api=<browse> models={models}");
    let mut groups = Vec::new();
    if !models {
        groups.push(api.getattr("_AGENT_EFFORTS")?);
    }
    let field = if models {
        "MODEL_CATALOGS"
    } else {
        "_AGENT_MODEL_EFFORTS"
    };
    for group in api.getattr(field)?.call_method0("values")?.try_iter()? {
        groups.push(group?);
    }
    let mut seen = HashSet::new();
    let mut choices = Vec::new();
    for group in groups {
        for choice in group.try_iter()? {
            let choice = choice?;
            let (label, id): (String, String) = if models {
                (
                    choice.getattr("label")?.extract()?,
                    choice.getattr("model_id")?.extract()?,
                )
            } else {
                let label = choice.get_item(0)?.extract::<String>()?;
                (label.clone(), label)
            };
            if seen.insert(id.clone()) {
                choices.push((label, id));
            }
        }
    }
    trace!("result={choices:?}");
    Ok(choices)
}

/// Collect identities and labels in menu order.
/// Parameters: c - controller; api - browse module; category - display dimension.
/// Returns: identity and display text pairs.
fn options(c: &Obj, api: &Obj, category: &str) -> PyResult<Vec<(String, String)>> {
    trace!("c=<notes> api=<browse> category={category}");
    let collection = match category {
        "harness" => api.getattr("_AGENT_CLIS")?,
        "model" => c.call_method0("_filter_model_choices")?,
        "effort" => c.call_method0("_filter_effort_choices")?,
        _ => c.getattr(format!("_{category}").as_str())?,
    };
    let mut result = Vec::new();
    for row in collection.try_iter()? {
        let row = row?;
        result.push(if matches!(category, "projects" | "groups" | "tags") {
            (
                row.getattr("id")?.extract()?,
                row.getattr("name")?.extract()?,
            )
        } else {
            (row.get_item(1)?.extract()?, row.get_item(0)?.extract()?)
        });
    }
    trace!("result=<labels>");
    Ok(result)
}

/// Compose the active filter summary.
/// Parameters: c - controller; api - browse module; projects - include projects.
/// Returns: summary or None.
#[pyfunction]
fn filter_label(c: &Obj, api: &Obj, projects: bool) -> PyResult<Option<String>> {
    trace!("c=<notes> api=<browse> projects={projects}");
    let mut parts = Vec::new();
    for (category, field) in FIELDS {
        if !projects && category == "projects" {
            continue;
        }
        let active = c.getattr(field)?;
        if !active.is_truthy()? {
            continue;
        }
        let mut labels = Vec::new();
        for (id, name) in options(c, api, category)? {
            if active.contains(&id)? {
                labels.push(if matches!(category, "model" | "harness") {
                    id
                } else {
                    name
                });
            }
        }
        if active.contains(api.getattr("FILTER_NONE")?)? {
            labels.push("none".into());
        }
        let key = match category {
            "projects" => "proj",
            "groups" => "grp",
            "tags" => "tag",
            _ => category,
        };
        if !labels.is_empty() {
            parts.push(format!("{key}:{}", labels.join(", ")));
        }
    }
    let result = (!parts.is_empty()).then(|| parts.join(" · "));
    trace!("result=<filter label>");
    Ok(result)
}

/// Build menu rows including reset and unset shortcuts.
/// Parameters: c - controller; api - browse module; category - filter dimension.
/// Returns: identity, name and action for each visible choice.
#[pyfunction]
fn filter_rows(c: &Obj, api: &Obj, category: &str) -> PyResult<Vec<(String, String, String)>> {
    trace!("c=<notes> api=<browse> category={category}");
    let mut rows = Vec::new();
    if FIELDS.iter().any(|(key, _)| *key == category) {
        let unset = if matches!(category, "projects" | "groups" | "tags") {
            "untagged"
        } else {
            "unset"
        };
        rows.push((String::new(), "✻ all notes".into(), "clear".into()));
        rows.push((
            api.getattr("FILTER_NONE")?.extract()?,
            format!("∅ none ({unset})"),
            "none".into(),
        ));
        for (id, name) in options(c, api, category)? {
            rows.push((id, name, "item".into()));
        }
    }
    trace!("result=<menu rows>");
    Ok(rows)
}

/// Register list operations.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(filters_active, module)?)?;
    module.add_function(wrap_pyfunction!(filter_notes, module)?)?;
    module.add_function(wrap_pyfunction!(ordered_notes, module)?)?;
    module.add_function(wrap_pyfunction!(search_mode, module)?)?;
    module.add_function(wrap_pyfunction!(search_notes, module)?)?;
    module.add_function(wrap_pyfunction!(filter_choices, module)?)?;
    module.add_function(wrap_pyfunction!(filter_label, module)?)?;
    module.add_function(wrap_pyfunction!(filter_rows, module)?)?;
    trace!("result=()");
    Ok(())
}
