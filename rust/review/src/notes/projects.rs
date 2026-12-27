//! Project picker, project editors and cached GitHub events.
use super::*;
use pyo3::exceptions::PyValueError;

/// Parse a GitHub activity time while retaining malformed legacy labels.
/// Parameters: f - display facade; raw - stored timestamp.
/// Returns: sortable time and local date label.
fn event_time(f: &Obj, raw: &str) -> PyResult<(f64, String)> {
    trace!("f=<module> raw=<private>");
    let parsed = f
        .getattr("datetime")?
        .call_method1("fromisoformat", (raw.replace('Z', "+00:00"),));
    let result = match parsed {
        Ok(value) => {
            let utc = if value.getattr("tzinfo")?.is_none() {
                let options =
                    [("tzinfo", f.getattr("timezone")?.getattr("utc")?)].into_py_dict(f.py())?;
                value.call_method("replace", (), Some(&options))?
            } else {
                value.clone()
            };
            let when = utc.call_method0("timestamp")?.extract()?;
            let label = value
                .call_method0("astimezone")?
                .call_method1("strftime", ("%Y-%m-%d %H:%M",))?
                .extract()?;
            (when, label)
        }
        Err(error) if error.is_instance_of::<PyValueError>(f.py()) => {
            (f64::NEG_INFINITY, raw.to_owned())
        }
        Err(error) => return Err(error),
    };
    trace!("result=<private>");
    Ok(result)
}

/// List the latest thirty GitHub activity records.
/// Parameters: c - controller; f - display facade.
/// Returns: activity screen.
#[pyfunction]
pub fn render_github_activity(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<module>");
    let mut items = Vec::new();
    for item in c.getattr("_github_activity_entries")?.try_iter()? {
        let entry = item?;
        let (when, date) = event_time(f, &entry.getattr("occurred_at")?.extract::<String>()?)?;
        items.push((when, date, entry));
    }
    items.sort_by(|a, b| b.0.total_cmp(&a.0));
    let mut text = "◷ GitHub activity · newest first".to_owned();
    if c.getattr("_github_activity_refreshing")?.is_truthy()? {
        text.push_str("\n   checking GitHub…");
    } else if items.is_empty() {
        text.push_str("\n   no star or fork activity recorded yet");
    }
    for (_, date, entry) in items.into_iter().take(30) {
        let kind = entry.getattr("kind")?.extract::<String>()?;
        let (glyph, label) = match kind.as_str() {
            "starred" => ("★", "starred"),
            "forked" => ("⑂", "forked"),
            "unstarred" => ("-★", "REDSTAR"),
            other => ("·", other),
        };
        text.push_str(&format!(
            "\n{date}  {glyph} @{} {label} {}",
            entry.getattr("username")?,
            entry.getattr("repository")?
        ));
    }
    text.push_str("\n← / Enter / Esc  back to projects");
    trace!("result=<private>");
    Ok(text)
}

/// Mark the selected row or editor field.
/// Parameters: selected - whether the cursor is here.
/// Returns: fixed-width marker.
fn marker(selected: bool) -> &'static str {
    trace!("selected={selected}");
    let value = if selected { "▶ " } else { "  " };
    trace!("result={value}");
    value
}

/// Show project configuration and a labeled color preview.
/// Parameters: c - controller; f - display facade.
/// Returns: configuration editor.
#[pyfunction]
pub fn render_project_config(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<module>");
    let id = c.getattr("_project_config_id")?;
    let color = c.getattr("_project_color")?;
    let label = c.getattr("_project_label_editor")?;
    let mut text = if id.is_none() {
        "🏷 new project"
    } else {
        "🏷 edit project"
    }
    .to_owned();
    for (i, field) in f
        .getattr("_PROJECT_CONFIG_FIELDS_WITH_LABEL")?
        .try_iter()?
        .enumerate()
    {
        let selected = c.getattr("_project_field")?.eq(i)?;
        let value = if i < 2 {
            let editor = if i == 0 {
                c.getattr("_project_name_editor")?
            } else {
                label.clone()
            };
            if selected {
                editor.call_method0("render")?.to_string()
            } else {
                editor.getattr("buffer")?.to_string()
            }
        } else {
            let channel = color.get_item(i - 2)?;
            if selected {
                format!("[{channel}]")
            } else {
                channel.to_string()
            }
        };
        text.push_str(&format!("\n{}{}: {value}", marker(selected), field?));
    }
    let rgb = (color.get_item(0)?, color.get_item(1)?, color.get_item(2)?);
    let prefix = f.call_method1(
        "project_row_prefix",
        (
            f.call_method1("_color_hex", (rgb,))?,
            label.getattr("buffer")?,
        ),
    )?;
    text.push_str(&format!("\n{prefix}← preview"));
    let completion = c.call_method1("_project_completion_line", (id,))?;
    if completion.is_truthy()? {
        text.push_str(&format!("\n{completion}"));
    }
    let hint = f.call_method1(
        "_join_hint_segments",
        (
            "↑↓-field",
            "type-name",
            "←→-adjust color",
            "digits-set 0-255",
            "r-randomize color",
            "enter-save",
            "esc-save",
        ),
    )?;
    text.push_str(&format!("\n{hint}"));
    trace!("result=<private>");
    Ok(text)
}

/// Show the repository rename editor without changing its notes tag.
/// Parameters: c - controller; f - display facade.
/// Returns: repository editor.
#[pyfunction]
pub fn render_project_rename(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<module>");
    let mut text = "🏷 rename project\nproject no longer exists\nesc-back".to_owned();
    if let Some(project) = find_project(c, &c.getattr("_project_rename_id")?)? {
        let path = project.getattr("path")?;
        let (repo, name) = if path.is_truthy()? {
            (
                path.to_string(),
                f.call_method1("Path", (path,))?
                    .getattr("name")?
                    .to_string(),
            )
        } else {
            ("(no repository linked)".to_owned(), "(none)".to_owned())
        };
        let editor = c
            .getattr("_project_rename_editor")?
            .call_method0("render")?;
        text=format!("🏷 rename repository\ncurrent repo: {name}\nnotes tag: {} (unchanged)\nrepo: {repo}\nnew name: {editor}",project.getattr("name")?);
        let status = c.getattr("_project_rename_status")?;
        if status.is_truthy()? {
            text.push_str(&format!("\n{status}"));
        }
        if c.getattr("_project_rename_running")?.is_truthy()? {
            text.push_str("\nrename-running…");
        } else {
            text.push_str(&format!(
                "\n{}",
                f.call_method1(
                    "_join_hint_segments",
                    ("type-new-name", "enter-rename", "esc-cancel")
                )?
            ));
        }
    }
    trace!("result=<private>");
    Ok(text)
}

/// Schedule cache population without fetching Git data on the input thread.
/// Parameters: c - controller; projects - menu entries.
/// Returns: None.
fn prime(c: &Obj, projects: &Obj) -> PyResult<()> {
    trace!("c=<private> projects=<private>");
    let paths = PyList::empty(c.py());
    let visible = PyList::empty(c.py());
    for item in projects.try_iter()? {
        let item = item?;
        let path = item.getattr("path")?;
        paths.append(&path)?;
        if !item.getattr("hidden")?.is_truthy()? {
            visible.append(path)?;
        }
    }
    for name in [
        "_project_commit_age_cache",
        "_project_diff_stat_cache",
        "_project_visibility_cache",
    ] {
        c.getattr(name)?.call_method1("prime", (&paths,))?;
    }
    c.getattr("_project_commit_days_cache")?
        .call_method1("prime", (visible,))?;
    trace!("result=()");
    Ok(())
}

/// Read cached repository visibility, age and local changes.
/// Parameters: c - controller; f - display facade; path - optional repository.
/// Returns: decorations in display order.
fn git_tags(c: &Obj, f: &Obj, path: Obj) -> PyResult<String> {
    trace!("c=<private> f=<module> path=<private>");
    let mut tags = String::new();
    if path.is_truthy()? {
        for (cache, formatter) in [
            ("_project_visibility_cache", "format_visibility_indicator"),
            ("_project_commit_age_cache", "format_commit_age_suffix"),
        ] {
            let value = c.getattr(cache)?.call_method1("peek", (&path,))?;
            tags.push_str(&f.call_method1(formatter, (value,))?.to_string());
        }
        let diff = c
            .getattr("_project_diff_stat_cache")?
            .call_method1("peek", (path,))?;
        let none = c.py().None().into_bound(c.py());
        let (stat, count) = if diff.is_none() {
            (none.clone(), none.clone())
        } else {
            (diff.getattr("stat")?, diff.getattr("dirty_count")?)
        };
        let changes = if stat.is_truthy()? {
            (stat.getattr("added")?, stat.getattr("removed")?)
        } else {
            (none.clone(), none)
        };
        tags.push_str(
            &f.call_method1("format_dirty_worktree_tag", (count,))?
                .to_string(),
        );
        tags.push_str(
            &f.call_method1("format_diff_stat_suffix", changes)?
                .to_string(),
        );
    }
    trace!("result=<private>");
    Ok(tags)
}

/// Combine project metadata with the configured workspace label.
/// Parameters: c - controller; f - facade; entry - project; placements - workspace settings; current - assigned project.
/// Returns: name and status decorations.
fn metadata(c: &Obj, f: &Obj, entry: &Obj, placements: &Obj, current: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<module> entry=<private> placements=<private> current=<private>");
    let mut text = String::new();
    if entry.getattr("vibe")?.is_truthy()? {
        text.push_str(&format!("{} ", f.getattr("VIBE_MODE_TAG")?));
    }
    if entry.getattr("cannot_one_agent")?.is_truthy()? {
        text.push_str(&format!(
            "{} ",
            f.call_method0("build_cannot_one_agent_badge")?
        ));
    }
    text.push_str(
        &c.call_method1("_project_metrics_name", (entry,))?
            .to_string(),
    );
    let instance = entry.getattr("agent_codex_instance")?;
    if instance.is_truthy()? {
        text.push_str(&format!(" CX{instance}"));
    }
    text.push_str(&git_tags(c, f, entry.getattr("path")?)?);
    let labels = c.call_method1(
        "_workspace_placement_labels",
        (entry.getattr("workspace")?, placements),
    )?;
    if labels.is_truthy()? {
        text.push_str(&format!(" [{labels}]"));
    }
    let id = entry.getattr("id")?;
    if id.eq(current)? {
        text.push_str(" ✓");
    }
    text.push_str(&format!(
        " {}",
        c.call_method1("_project_menu_gauge", (id,))?
    ));
    trace!("result=<private>");
    Ok(text)
}

/// Select pending merge, delete or standard keyboard help.
/// Parameters: c - controller; f - facade; lines - menu rows.
/// Returns: None.
fn help(c: &Obj, f: &Obj, lines: &Lines) -> PyResult<()> {
    trace!("c=<private> f=<module> lines=<private>");
    let pending = c.getattr("_pending_project_merge")?;
    let stage = if pending.is_none() {
        String::new()
    } else {
        pending.call_method1("get", ("stage",))?.to_string()
    };
    if stage == "confirm" && c.getattr("confirm_overlay")?.is_none() {
        lines.append(c.call_method0("_project_merge_confirmation_line")?)?;
    } else if stage == "pick_dest" {
        let source = pending.call_method1("get", ("source_name", "?"))?;
        let label = c.call_method1("_project_metrics_for_name", (source,))?;
        lines.append(f.call_method1(
            "_join_hint_segments",
            (
                format!("merge «{label}» — ↑↓ pick destination"),
                "→/enter-confirm",
                "esc-cancel",
            ),
        )?)?;
    } else if !c.getattr("_pending_project_delete")?.is_none()
        && c.getattr("confirm_overlay")?.is_none()
    {
        lines.append(c.call_method0("_project_delete_confirmation_line")?)?;
    } else {
        let keys = f.call_method1(
            "render_key_grid",
            (f.getattr("PROJECT_MENU_HELP_ENTRIES")?,),
        )?;
        lines.call_method1("extend", (keys,))?;
    }
    trace!("result=()");
    Ok(())
}

/// Select the note and its assigned project when opening the menu.
/// Parameters: c - notes controller.
/// Returns: note preview and current project identifier.
fn menu_target<'py>(c: &Obj<'py>) -> PyResult<(String, Obj<'py>)> {
    trace!("c=<private>");
    let (target, current) = if c.getattr("_project_return")?.eq("compose")? {
        let buffer = c.getattr("_editor")?.getattr("buffer")?;
        let target = if buffer.is_truthy()? {
            buffer.to_string()
        } else {
            "(empty note)".to_owned()
        };
        (target, c.getattr("_compose_project")?)
    } else {
        let notes = c.getattr("notes")?;
        let target = if notes.is_truthy()? {
            let index = c
                .getattr("cursor")?
                .extract::<isize>()?
                .min(notes.len()? as isize - 1);
            notes.get_item(index)?.to_string()
        } else {
            "(no note)".to_owned()
        };
        (target, c.call_method0("_selected_entry_project")?)
    };
    trace!("result=<private>");
    Ok((target, current))
}

/// Draw the project list with a graph under only the selected entry.
/// Parameters: c - controller; f - display facade.
/// Returns: project menu.
#[pyfunction]
pub fn render_project_menu(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<module>");
    let (target, current) = menu_target(c)?;
    let lines = PyList::new(c.py(), [format!("🏷 project — {target}")])?;
    let projects = c.getattr("_projects")?;
    if !projects.is_truthy()? {
        lines.append("   no projects yet — press a to add one")?;
    }
    let graphs = PyList::empty(c.py());
    prime(c, &projects)?;
    let placements = c
        .getattr("store")?
        .call_method0("read_workspace_placements")?;
    for (index, item) in projects.try_iter()?.enumerate() {
        let entry = item?;
        let selected = c.getattr("_project_cursor")?.eq(index)?;
        let slot = f.call_method1("slot_display_number", (index,))?;
        let slot = if slot.is_truthy()? {
            format!("{slot} - ")
        } else {
            "    ".to_owned()
        };
        let hidden = if entry.getattr("hidden")?.is_truthy()? {
            f.getattr("HIDDEN_PROJECT_ROW_MARKER")?.to_string()
        } else {
            String::new()
        };
        let label = entry.getattr("label")?;
        let prefix = f.call_method1(
            "project_row_prefix",
            (
                f.call_method1("_color_hex", (entry.getattr("color")?,))?,
                &label,
            ),
        )?;
        let body = metadata(c, f, &entry, &placements, &current)?;
        lines.append(format!("{prefix}{hidden}{}{slot}{body}", marker(selected)))?;
        if selected {
            let width = f
                .call_method1("project_prefix_display_width", (label,))?
                .extract::<usize>()?;
            let indent = width + marker(selected).chars().count() + slot.chars().count();
            let graph = c.call_method(
                "_project_commit_graph_payload",
                (entry,),
                Some(&[("indent", indent)].into_py_dict(c.py())?),
            )?;
            if graph.is_truthy()? {
                graphs.append((lines.len(), graph))?;
            }
        }
    }
    let selected = if current.is_none() && projects.is_truthy()? {
        projects
            .get_item(c.getattr("_project_cursor")?)?
            .getattr("id")?
    } else {
        current
    };
    let completion = c.call_method1("_project_completion_line", (selected,))?;
    if completion.is_truthy()? {
        lines.append(completion)?;
    }
    help(c, f, &lines)?;
    let text = c
        .call_method1("_join_project_menu", (lines, graphs))?
        .extract()?;
    trace!("result=<private>");
    Ok(text)
}
