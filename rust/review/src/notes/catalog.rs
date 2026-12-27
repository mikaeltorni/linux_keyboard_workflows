//! Compact compose catalogs and browse filtering.
use super::projects::marker;
use super::*;

/// Render the common colored project prefix.
/// Parameters: f - display facade; entry - project metadata.
/// Returns: encoded color and label.
pub(super) fn project_prefix(f: &Obj, entry: &Obj) -> PyResult<String> {
    trace!("f=<module> entry=<private>");
    let color = f.call_method1("_color_hex", (entry.getattr("color")?,))?;
    let result = f
        .call_method1("project_row_prefix", (color, entry.getattr("label")?))?
        .to_string();
    trace!("result=<private>");
    Ok(result)
}

/// Resolve a compose preset and check its saved identity against the draft.
/// Parameters: c - notes controller; preset - configured agent preset.
/// Returns: display details and selection.
fn model_cell(c: &Obj, preset: &Obj) -> PyResult<(String, bool)> {
    trace!("c=<private> preset=<private>");
    let harness = preset.getattr("harness")?;
    let model = preset.getattr("model")?;
    let effort = preset.getattr("effort")?;
    let resolved = c.call_method1("_resolved_agent_metadata", (&harness, &model, &effort))?;
    let mut parts = Vec::new();
    for part in [&harness, &resolved.get_item(0)?, &resolved.get_item(1)?] {
        if part.is_truthy()? {
            parts.push(part.to_string());
        }
    }
    let selected = c.getattr("_compose_agent_harness")?.eq(harness)?
        && c.getattr("_compose_agent_model")?.eq(model)?
        && c.getattr("_compose_agent_effort")?.eq(effort)?;
    let result = (parts.join(" · "), selected);
    trace!("result=<private>");
    Ok(result)
}

/// Produce the compose catalog header and packed cells.
/// Parameters: c - controller; f - facade; projects - show projects instead of presets.
/// Returns: overlay lines.
#[pyfunction]
pub fn compose_catalog<'py>(c: &Obj<'py>, f: &Obj<'py>, projects: bool) -> PyResult<Lines<'py>> {
    trace!("c=<private> f=<module> projects={projects}");
    let entries = c.getattr(if projects {
        "_projects"
    } else {
        "_agent_presets"
    })?;
    let cells = PyList::empty(c.py());
    let lines = PyList::empty(c.py());
    let banks = [("banks", 2)].into_py_dict(c.py())?;
    for (i, item) in entries.try_iter()?.enumerate() {
        let entry = item?;
        let slot = f.call_method("slot_display_number", (i,), projects.then_some(&banks))?;
        let number = slot.call_method1("rjust", (f.getattr("_COMPOSE_SLOT_WIDTH")?,))?;
        let (prefix, details, selected) = if projects {
            let mut prefix = project_prefix(f, &entry)?;
            if entry.getattr("hidden")?.is_truthy()? {
                prefix.push_str(&f.getattr("HIDDEN_PROJECT_ROW_MARKER")?.to_string());
            }
            (
                prefix,
                c.call_method1("_project_metrics_name", (&entry,))?
                    .to_string(),
                entry.getattr("id")?.eq(c.getattr("_compose_project")?)?,
            )
        } else {
            let (details, selected) = model_cell(c, &entry)?;
            (String::new(), details, selected)
        };
        let check = if selected { " ✓" } else { "" };
        cells.append(format!("{prefix}{number} {details}{check}"))?;
    }
    if !cells.is_empty() {
        lines.append(if projects { "projects" } else { "models" })?;
        lines.append(f.call_method1("catalog_columns_payload", (cells,))?)?;
    }
    trace!("result=<private>");
    Ok(lines)
}

/// Format one filter choice including its category-specific prefix.
/// Parameters: c - controller; f - facade; category - active category; active - draft selections; slot - display index; row - choice data.
/// Returns: formatted filter line.
fn choice(
    c: &Obj,
    f: &Obj,
    category: &str,
    active: &Obj,
    slot: usize,
    row: &Obj,
) -> PyResult<String> {
    trace!("c=<private> f=<module> category={category} active=<private> slot={slot} row=<private>");
    let cursor = marker(c.getattr("_filter_cursor")?.eq(slot)?);
    let name = row.get_item(1)?;
    let kind = row.get_item(2)?;
    let check = if kind.eq("clear")? {
        if active.is_truthy()? {
            ""
        } else {
            " ✓"
        }
    } else if active.contains(row.get_item(0)?)? {
        " ☑"
    } else {
        ""
    };
    let text = if kind.eq("item")? && matches!(category, "projects" | "tags" | "groups") {
        let index = slot as isize - 2;
        let digit = f.call_method1("slot_display_number", (index,))?;
        match category {
            "projects" => {
                let entry = c.getattr("_projects")?.get_item(index)?;
                let prefix = project_prefix(f, &entry)?;
                let metrics = c.call_method1("_project_metrics_name", (entry,))?;
                format!("{prefix}{cursor}{digit} - {metrics}{check}")
            }
            "tags" => {
                let tag = c.getattr("_tags")?.get_item(index)?;
                let color = f.call_method1("_color_hex", (tag.getattr("color")?,))?;
                format!(
                    "{}{color}{cursor}{digit} {}{check}{}",
                    f.getattr("TAG_ROW_MARKER")?,
                    tag.getattr("name")?,
                    f.getattr("TAG_NAME_TERMINATOR")?
                )
            }
            _ => format!("{cursor}{digit} - {name}{check}"),
        }
    } else {
        format!("{cursor}{name}{check}")
    };
    trace!("result=<private>");
    Ok(text)
}

/// Paint the selected category and draft filter choices.
/// Parameters: c - controller; f - facade.
/// Returns: filter screen.
#[pyfunction]
pub fn render_filter(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<module>");
    let labels = f.getattr("_FILTER_CATEGORY_LABELS")?;
    let selected = c.getattr("_filter_category")?;
    let draft = [("draft", true)].into_py_dict(c.py())?;
    let mut lines = vec!["🔎 filter".to_owned()];
    for (i, item) in labels.try_iter()?.enumerate() {
        let pair = item?;
        let active = c.call_method(
            "_filter_set_for_category",
            (pair.get_item(0)?,),
            Some(&draft),
        )?;
        let cursor = marker(selected.eq(i)?);
        let badge = if active.is_truthy()? {
            format!(" ☑{}", active.len()?)
        } else {
            String::new()
        };
        lines.push(format!("{cursor}{}{badge}", pair.get_item(1)?));
    }
    lines.push("—".to_owned());
    let category = labels
        .get_item(selected)?
        .get_item(0)?
        .extract::<String>()?;
    let active = c.call_method("_filter_set_for_category", (&category,), Some(&draft))?;
    let rows = c.call_method1("_filter_rows_for_category", (&category,))?;
    match category.as_str() {
        "projects" if !c.getattr("_projects")?.is_truthy()? => {
            lines.push("   no projects yet — press p on a note to add one".to_owned())
        }
        "groups" if !c.getattr("_groups")?.is_truthy()? => {
            lines.push("   no groups yet — press Ctrl+G to add one".to_owned())
        }
        "tags" if !c.getattr("_tags")?.is_truthy()? => {
            lines.push("   no tags yet — press Shift+G on a note to add one".to_owned())
        }
        _ => {}
    }
    for (slot, item) in rows.try_iter()?.enumerate() {
        lines.push(choice(c, f, &category, &active, slot, &item?)?);
    }
    lines.push(
        f.call_method1(
            "_join_hint_segments",
            (
                "tab-category",
                "↑↓-move",
                "space-toggle",
                "→/enter-apply",
                "1-9,0-show slot",
                "del-clear all",
                "←/esc-back",
            ),
        )?
        .to_string(),
    );
    let text = lines.join("\n");
    trace!("result=<private>");
    Ok(text)
}
