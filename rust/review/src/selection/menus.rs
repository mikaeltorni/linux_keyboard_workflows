//! Prepare note menus before Python paints the overlay.
use super::{dates::selected, find, Obj};
use keyboard_workflows::trace;
use pyo3::prelude::*;

/// Focus the first active filter category and first matching row.
/// Parameters: c - controller; labels - categories in display order.
/// Returns: None.
fn focus_filter(c: &Obj, labels: &Obj) -> PyResult<()> {
    trace!("c=<notes> labels=<categories>");
    c.call_method0("_begin_filter_draft")?;
    c.setattr("_filter_category", 0)?;
    c.setattr("_filter_cursor", 0)?;
    for (i, pair) in labels.try_iter()?.enumerate() {
        let category = pair?.get_item(0)?;
        let active = super::filters::filter_set(c, category.extract()?, true)?;
        if !active.is_truthy()? {
            continue;
        }
        c.setattr("_filter_category", i)?;
        for (slot, row) in c
            .call_method1("_filter_rows_for_category", (category,))?
            .try_iter()?
            .enumerate()
        {
            let id = row?.get_item(0)?;
            if id.is_truthy()? && active.contains(id)? {
                c.setattr("_filter_cursor", slot)?;
                break;
            }
        }
        break;
    }
    trace!("result=()");
    Ok(())
}

/// Restore the selected tag and page for the current editing context.
/// Parameters: c - controller; api - screen facade; source - originating screen.
/// Returns: None.
fn focus_tag(c: &Obj, api: &Obj, source: &Obj) -> PyResult<()> {
    trace!("c=<notes> api=<screens> source={source}");
    c.setattr("_tag_return", source)?;
    let compose = source.eq("compose")?;
    let target = if compose { None } else { selected(c)? };
    c.setattr(
        "_tag_target_note_id",
        target.map(|(row, _)| row.getattr("id")).transpose()?,
    )?;
    let current = if compose {
        c.getattr("_compose_tags")?
    } else {
        c.call_method0("_selected_entry_tags")?
    };
    let slot = if current.is_truthy()? {
        find(&c.getattr("_tags")?, &current.get_item(0)?)?.map_or(0, |(index, _)| index)
    } else {
        0
    };
    c.setattr("_tag_cursor", slot)?;
    c.setattr(
        "_tag_page",
        api.call_method1("_slot_page_for_index", (slot,))?,
    )?;
    trace!("result=()");
    Ok(())
}

/// Reset a tag or group editor with the saved name and optional color.
/// Parameters: c - controller; api - screen facade; id - selected identity or None; tag - whether to configure a tag.
/// Returns: None.
fn configure(c: &Obj, api: &Obj, id: &Obj, tag: bool) -> PyResult<()> {
    trace!("c=<notes> api=<screens> id=<private> tag={tag}");
    let kind = if tag { "tag" } else { "group" };
    c.setattr(format!("_{kind}_config_id").as_str(), id)?;
    let entry = find(&c.getattr(format!("_{kind}s").as_str())?, id)?;
    let editor = c.getattr(format!("_{kind}_name_editor").as_str())?;
    if let Some((_, row)) = &entry {
        editor.call_method1("reset", (row.getattr("name")?,))?;
    } else {
        editor.call_method1("reset", ("",))?;
    }
    if tag {
        let color = match entry {
            Some((_, row)) => row.getattr("color")?,
            None => api.getattr("_PROJECT_DEFAULT_COLOR")?,
        };
        c.setattr(
            "_tag_color",
            c.py()
                .import("builtins")?
                .getattr("list")?
                .call1((color,))?,
        )?;
        c.setattr("_tag_field", 0)?;
    }
    trace!("result=()");
    Ok(())
}

/// Load menu collections and reset navigation before rendering.
/// Parameters: c - controller; api - screen facade; mode - destination; arg - identity or source.
/// Returns: None.
#[pyfunction]
fn note_menu(c: &Obj, api: &Obj, mode: &str, arg: &Obj) -> PyResult<()> {
    trace!("c=<notes> api=<screens> mode={mode} arg=<private>");
    let collections: &[&str] = match mode {
        "filter" => &["projects", "groups", "tags"],
        "group_members" => &["projects", "groups"],
        "group" => &["groups"],
        "tag" => &["tags"],
        _ => &[],
    };
    for name in collections {
        c.setattr(
            format!("_{name}").as_str(),
            c.getattr("store")?
                .call_method0(format!("read_{name}").as_str())?,
        )?;
    }
    match mode {
        "filter" => focus_filter(c, &api.getattr("_FILTER_CATEGORY_LABELS")?)?,
        "group" => {
            c.setattr("_group_cursor", 0)?;
            c.setattr("_group_members_id", c.py().None())?;
        }
        "group_members" => {
            c.setattr("_group_members_id", arg)?;
            c.setattr("_group_member_cursor", 0)?;
        }
        "tag" => focus_tag(c, api, arg)?,
        "tag_config" | "group_config" => configure(c, api, arg, mode == "tag_config")?,
        "recurring" => c.setattr("_recurring_week_offset", 0)?,
        "help" => {
            c.setattr("_help_return_mode", arg)?;
            c.setattr("_help_page", 0)?;
            c.setattr("_help_search_query", "")?;
            c.setattr("_help_search_active", false)?;
        }
        _ => return Err(pyo3::exceptions::PyValueError::new_err("unknown note menu")),
    }
    c.setattr("mode", mode)?;
    trace!("result=()");
    Ok(())
}

/// Register menu transitions.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(note_menu, module)?)?;
    trace!("result=()");
    Ok(())
}
