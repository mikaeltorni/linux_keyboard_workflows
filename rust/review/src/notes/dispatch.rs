//! Group, dispatch and conflict resolution pickers.
use super::{catalog::project_prefix, projects::marker, *};

/// Show the selection order beside a chosen project or skill.
/// Parameters: picked - ordered selection; key - current identifier.
/// Returns: order badge or empty text.
fn order(picked: &Obj, key: &Obj) -> PyResult<String> {
    trace!("picked=<private> key=<private>");
    let result = if picked.contains(key)? {
        let index = picked.call_method1("index", (key,))?.extract::<usize>()?;
        format!(" ☑{}", index + 1)
    } else {
        String::new()
    };
    trace!("result={result}");
    Ok(result)
}

/// Format selected skills and their optional display titles.
/// Parameters: catalog - available skills; picked - selected names; cursor - current position.
/// Returns: skill rows including leading newlines.
pub(super) fn skill_rows(catalog: &Obj, picked: &Obj, cursor: &Obj) -> PyResult<String> {
    trace!("catalog=<private> picked=<private> cursor={cursor}");
    let mut text = String::new();
    for (i, item) in catalog.try_iter()?.enumerate() {
        let skill = item?;
        let name = skill.getattr("name")?;
        text.push_str(&format!(
            "\n{}{name}{}",
            marker(cursor.eq(i)?),
            order(picked, &name)?
        ));
        let title = skill.getattr("title")?.call_method0("strip")?;
        if title.is_truthy()? && !title.eq(name)? {
            text.push_str(&format!(" — {title}"));
        }
    }
    trace!("result=<private>");
    Ok(text)
}

/// Show the project or skill stage of a dispatch.
/// Parameters: c - controller; f - display facade.
/// Returns: picker and prompt text.
#[pyfunction]
pub fn render_dispatch_prompt(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<display>");
    let projects = c.getattr("_dispatch_prompt_stage")?.eq("projects")?;
    let skills = c.getattr("_dispatch_prompt_skills")?;
    let cursor = c.getattr("_dispatch_prompt_cursor")?;
    let scoped = projects || c.getattr("_dispatch_prompt_scoped")?.is_truthy()?;
    let mut text;
    if projects {
        let summary = if skills.is_truthy()? {
            skills.extract::<Vec<String>>()?.join(", ")
        } else {
            "no skills".into()
        };
        text = format!("🚀 dispatch run — pick projects for {summary}");
        for (i, item) in c.getattr("_dispatch_prompt_rows")?.try_iter()?.enumerate() {
            let project = item?;
            let check = order(
                &c.getattr("_dispatch_prompt_projects")?,
                &project.getattr("id")?,
            )?;
            let prefix = project_prefix(f, &project)?;
            let name = c.call_method1("_project_metrics_name", (project,))?;
            text.push_str(&format!("\n{prefix}{}{name}{check}", marker(cursor.eq(i)?)));
        }
    } else {
        text = if scoped && c.getattr("_dispatch_prompt_rows")?.is_truthy()? {
            let scope = c.call_method1(
                "_project_metrics_name",
                (c.getattr("_dispatch_prompt_rows")?.get_item(0)?,),
            )?;
            format!("🚀 dispatch run on {scope} — pick skills to run")
        } else {
            "🚀 dispatch run — pick skills to run as the task".into()
        };
        text.push_str(&skill_rows(
            &c.getattr("_dispatch_prompt_catalog")?,
            &skills,
            &cursor,
        )?);
    }
    let context = c
        .getattr("_dispatch_prompt_editor")?
        .call_method0("render")?;
    let action = if scoped { "enter-launch" } else { "enter-next" };
    let hint = f.call_method1(
        "_join_hint_segments",
        (
            "↑↓-move",
            "space/tab-toggle",
            "shift+↑↓-range",
            "type-context",
            action,
            "esc-back",
        ),
    )?;
    text.push_str(&format!("\ncontext: {context}\n{hint}"));
    trace!("result=<private>");
    Ok(text)
}

/// Display a group's current project membership.
/// Parameters: c - controller; f - display facade.
/// Returns: project toggle list.
#[pyfunction]
pub fn render_group_members(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<display>");
    let mut title = "?".to_string();
    let mut members = None;
    for item in c.getattr("_groups")?.try_iter()? {
        let group = item?;
        if group.getattr("id")?.eq(c.getattr("_group_members_id")?)? {
            title = group.getattr("name")?.to_string();
            members = Some(group.getattr("project_ids")?);
            break;
        }
    }
    let mut text = format!("📁 {title} — toggle projects");
    let projects = c.getattr("_projects")?;
    if !projects.is_truthy()? {
        text.push_str("\n   no projects yet — press p on a note to add one");
    }
    for (i, item) in projects.try_iter()?.enumerate() {
        let entry = item?;
        let checked = match &members {
            Some(ids) if ids.contains(entry.getattr("id")?)? => " ☑",
            _ => "",
        };
        let focus = marker(c.getattr("_group_member_cursor")?.eq(i)?);
        text.push_str(&format!(
            "\n{}{focus}{}{checked}",
            project_prefix(f, &entry)?,
            entry.getattr("name")?
        ));
    }
    let hint = f.call_method1(
        "_join_hint_segments",
        ("↑↓-move", "space-toggle", "→/enter-toggle", "←/esc-back"),
    )?;
    text.push_str(&format!("\n{hint}"));
    trace!("result=<private>");
    Ok(text)
}

/// Show available instances for resolving merge conflicts.
/// Parameters: f - display facade; instances - live choices; cursor - selected index; count - conflict count.
/// Returns: conflict picker.
#[pyfunction]
pub fn render_merge_instance_picker(
    f: &Obj,
    instances: &Obj,
    cursor: isize,
    count: usize,
) -> PyResult<String> {
    trace!("f=<display> instances=<private> cursor={cursor} count={count}");
    let mut text = format!(
        "⎇ merge conflict — pick an LLM instance to fix {count} worktree{}",
        if count == 1 { "" } else { "s" }
    );
    if !instances.is_truthy()? {
        text.push_str("\n  (no live LLM instances)");
    }
    for (i, item) in instances.try_iter()?.enumerate() {
        let instance = item?;
        let label = if instance.hasattr("label")? && instance.getattr("label")?.is_truthy()? {
            instance.getattr("label")?.to_string()
        } else {
            instance.to_string()
        };
        text.push_str(&format!("\n{}{label}", marker(i as isize == cursor)));
    }
    let hint = f.call_method1(
        "_join_hint_segments",
        ("↑↓-move", "enter-send fix prompt", "esc-leave conflicted"),
    )?;
    text.push_str(&format!("\n{hint}"));
    trace!("result=<private>");
    Ok(text)
}
