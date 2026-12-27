//! Route the main overlay and paint picker screens.
use super::projects::marker;
use super::*;

/// Route a mode to its controller callback, including popup backgrounds.
/// Parameters: c - controller; mode - active overlay.
/// Returns: rendered overlay.
#[pyfunction]
pub fn render_text_for_mode<'py>(c: &Obj<'py>, mode: &str) -> PyResult<Obj<'py>> {
    trace!("c=<private> mode={mode}");
    let method = match mode {
        "help" => "_render_help",
        "project" => "_render_project_menu",
        "github_activity" => "_render_github_activity",
        "unpushed_overview" => "_render_unpushed_overview",
        "tag" => "_render_tag_menu",
        "filter" => "_render_filter",
        "calendar" => "_render_calendar",
        "recurring" => "_render_recurring",
        "agent" => "_render_agent_menu",
        "model_catalog" => "_render_model_catalog",
        "group" => "_render_group_menu",
        "group_config" => "_render_group_config",
        "dispatch_skills" => "_render_dispatch_skills",
        "dispatch_prompt" => "_render_dispatch_prompt",
        "group_members" => "_render_group_members",
        "tag_config" => "_render_tag_config",
        "project_config" => "_render_project_config",
        "project_rename" => "_render_project_rename",
        "project_repo" => "_render_project_repo",
        "trello" => "_render_trello_menu",
        "clone_menu" => "_render_clone_menu",
        "clone_owner" => "_render_clone_owner",
        "clone_favourites" => "_render_clone_favourites",
        "clone_progress" => "_render_clone_progress",
        "clone_setup" => "_render_clone_setup",
        "commit_log" => "_render_commit_log",
        "unpushed_push" => "_render_unpushed_push_menu",
        "codex_instance" => "_render_codex_instance_picker",
        "worktree_diff" => "_render_worktree_diff",
        "worktree" => "_render_note_worktree",
        "project_export" => "_render_project_export",
        "project_prompt" => "_render_project_prompt",
        "goal_refinement" => "_render_goal_refinement",
        "task_split" => "_render_task_split",
        "task_split_prompt" => "_render_task_split",
        "backlog_review" => "_render_backlog_review",
        "retry_prompt" => "_render_retry_prompt",
        "images" => "_render_images",
        "image_confirm" => "_render_images",
        "compose" => "_render_compose",
        "agent_presets" | "agent_preset_pick" => "_render_agent_presets",
        _ => "_render_view",
    };
    let result = if method == "_render_agent_presets" {
        c.call_method(
            method,
            (),
            Some(&[("picking", mode == "agent_preset_pick")].into_py_dict(c.py())?),
        )?
    } else {
        c.call_method0(method)?
    };
    trace!("result=<private>");
    Ok(result)
}

/// Paint the image list, preserving names with missing thumbnails.
/// Parameters: c - controller; f - facade; names - attachments.
/// Returns: overlay body for the thumbnail renderer.
#[pyfunction]
pub fn image_body(c: &Obj, f: &Obj, names: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<module> names=<private>");
    let context = c.getattr("_image_context")?;
    let origin = if context.is_truthy()? && context.call_method1("get", ("kind",))?.eq("compose")? {
        "draft"
    } else {
        "card"
    };
    let mut text = format!("🖼 {origin} images");
    if names.is_truthy()? {
        let cursor = c.getattr("_image_cursor")?.extract::<isize>()?;
        text.push_str(&format!(" {}/{}", cursor + 1, names.len()?));
        for (i, name) in names.try_iter()?.enumerate() {
            let label = f.call_method1("Path", (name?,))?.getattr("name")?;
            text.push_str(&format!("\n{}{label}", marker(i as isize == cursor)));
        }
    } else {
        text.push_str("\nno images attached");
    }
    let hint = f.call_method1(
        "_join_hint_segments",
        (
            "a-add from screenshots",
            "Ctrl+Shift+V-paste",
            "del-remove(confirm)",
            "←/esc-back",
        ),
    )?;
    text.push_str(&format!("\n{hint}"));
    trace!("result=<private>");
    Ok(text)
}

/// Compose the retry dialog with any configured agent badge.
/// Parameters: c - notes controller.
/// Returns: dialog text.
#[pyfunction]
pub fn render_retry_prompt(c: &Obj) -> PyResult<String> {
    trace!("c=<private>");
    let entry = c.call_method1("_entry_by_id", (c.getattr("_retry_note_id")?,))?;
    let mut text = "retry ".to_string();
    if !entry.is_none() {
        text.push_str(
            &entry
                .getattr("text")?
                .call_method0("splitlines")?
                .get_item(0)?
                .to_string(),
        );
        let badge = c.call_method1("_agent_config_badge", (entry,))?;
        if badge.is_truthy()? {
            text.push_str(&format!(" {badge}"));
        }
    }
    let input = c.getattr("_retry_editor")?.call_method0("render")?;
    text.push_str(&format!("\nextra context: {input}\nenter-send esc-cancel (alt+k/l model, alt+,/. effort before ctrl+r)"));
    trace!("result=<private>");
    Ok(text)
}

/// Render the group name editor.
/// Parameters: c - controller; f - facade.
/// Returns: editor text.
#[pyfunction]
pub fn render_group_config(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<module>");
    let action = if c.getattr("_group_config_id")?.is_none() {
        "new"
    } else {
        "edit"
    };
    let name = c.getattr("_group_name_editor")?.call_method0("render")?;
    let hint = f.call_method1(
        "_join_hint_segments",
        ("type-name", "enter-save", "esc-save"),
    )?;
    let text = format!("📁 {action} group\nname: {name}\n{hint}");
    trace!("result=<private>");
    Ok(text)
}

/// List groups and membership counts.
/// Parameters: c - controller; f - facade.
/// Returns: group picker text.
#[pyfunction]
pub fn render_group_menu(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<module>");
    let mut text = "📁 groups".to_owned();
    let groups = c.getattr("_groups")?;
    if !groups.is_truthy()? {
        text.push_str("\n   no groups yet — press a to add one");
    }
    for (i, g) in groups.try_iter()?.enumerate() {
        let group = g?;
        let cursor = marker(c.getattr("_group_cursor")?.eq(i)?);
        let count = group.getattr("project_ids")?.len()?;
        let plural = if count == 1 { "" } else { "s" };
        text.push_str(&format!(
            "\n{cursor}{} ({count} project{plural})",
            group.getattr("name")?
        ));
    }
    let hint = f.call_method1(
        "_join_hint_segments",
        (
            "↑↓-move",
            "a-add",
            "e-edit",
            "→/enter-projects",
            "del-delete",
            "←/esc-back",
        ),
    )?;
    text.push_str(&format!("\n{hint}"));
    trace!("result=<private>");
    Ok(text)
}

/// List dispatch skills in catalog order with selection numbers.
/// Parameters: c - controller; f - facade.
/// Returns: dispatch picker text.
#[pyfunction]
pub fn render_dispatch_skills(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<module>");
    let mut text = "🛠 dispatch skills — prepended to the agent prompt".to_owned();
    for (i, item) in c
        .getattr("_dispatch_skill_catalog")?
        .try_iter()?
        .enumerate()
    {
        let skill = item?;
        let name = skill.getattr("name")?;
        let cursor = marker(c.getattr("_dispatch_skill_cursor")?.eq(i)?);
        text.push_str(&format!("\n{cursor}{name}"));
        let picked = c.getattr("_dispatch_skill_picked")?;
        if picked.contains(&name)? {
            let order = picked.call_method1("index", (&name,))?.extract::<usize>()? + 1;
            text.push_str(&format!(" ☑{order}"));
        }
        let title = skill.getattr("title")?.call_method0("strip")?;
        if title.is_truthy()? && !title.eq(name)? {
            text.push_str(&format!(" — {title}"));
        }
    }
    let hint = f.call_method1(
        "_join_hint_segments",
        ("↑↓-move", "space/→-toggle", "enter-save", "esc-discard"),
    )?;
    text.push_str(&format!("\n{hint}"));
    trace!("result=<private>");
    Ok(text)
}

/// Paint the Codex account picker with purpose-specific actions.
/// Parameters: f - facade; pending - picker state; formatter - account row formatter.
/// Returns: picker text.
#[pyfunction]
pub fn account_picker(f: &Obj, pending: &Obj, formatter: &Obj) -> PyResult<String> {
    trace!("f=<module> pending=<private> formatter=<callback>");
    let purpose = pending.call_method1("get", ("purpose",))?;
    let project = purpose.eq("project_default")?;
    let note = purpose.eq("note_override")?;
    let mut text = if project {
        "Codex account default for selected project".to_string()
    } else if note {
        "Codex account override for selected note".to_string()
    } else {
        let session = pending.call_method1("get", ("tmux_name",))?;
        let name = if session.is_truthy()? {
            session.to_string()
        } else {
            String::new()
        };
        let focus = if name.trim().is_empty() {
            "no focused acc session (caN sets the default)"
        } else {
            name.trim()
        };
        format!("Codex logins — {focus}")
    };
    let rows = pending.call_method1("get", ("rows",))?;
    let value = pending.call_method1("get", ("cursor",))?;
    let cursor = if value.is_truthy()? {
        value
            .py()
            .import("builtins")?
            .call_method1("int", (value,))?
            .extract::<isize>()?
    } else {
        0
    };
    if rows.is_truthy()? {
        for (i, row) in rows.try_iter()?.enumerate() {
            let options = [("marked", i as isize == cursor)].into_py_dict(f.py())?;
            text.push_str(&format!("\n{}", formatter.call((row?,), Some(&options))?));
        }
    } else {
        text.push_str("\n  (no Codex instances in status.json)");
    }
    let error = pending.call_method1("get", ("error",))?;
    if error.is_truthy()? {
        text.push_str(&format!("\nSwitch failed: {error}"));
    }
    let hints = if project || note {
        f.call_method1(
            "_join_hint_segments",
            (
                "1-9-set CX",
                "0-clear",
                "↑↓-move",
                "enter-set",
                "esc-cancel",
            ),
        )?
    } else {
        f.call_method1(
            "_join_hint_segments",
            ("↑↓-move", "enter-switch focused pane", "esc-close"),
        )?
    };
    text.push_str(&format!("\n{hints}"));
    trace!("result=<private>");
    Ok(text)
}
