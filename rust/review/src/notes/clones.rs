//! Repository selection and clone screens.
use super::{projects::marker, tags::field, *};

/// Identify the repository attached to the current project.
/// Parameters: c - controller; f - rendering facade.
/// Returns: repository picker.
#[pyfunction]
pub fn render_project_repo(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<display>");
    let mut name = "(project)".to_owned();
    let mut current = None;
    for item in c
        .getattr("store")?
        .call_method0("read_projects")?
        .try_iter()?
    {
        let project = item?;
        if project.getattr("id")?.eq(c.getattr("_repo_project_id")?)? {
            name = project.getattr("name")?.to_string();
            current = Some(project.getattr("path")?);
            break;
        }
    }
    let root = c.getattr("projects_root")?;
    let label = c.call_method1("_project_metrics_for_name", (name,))?;
    let mut text = format!("🗂 repo for {label} — {root}");
    let choices = c.getattr("_repo_choices")?;
    if !choices.is_truthy()? {
        text.push_str("\n   no git repositories found under the projects folder");
    }
    for (i, item) in choices.try_iter()?.enumerate() {
        let relative = item?;
        let selected = marker(c.getattr("_repo_cursor")?.eq(i)?);
        text.push_str(&format!("\n{selected}{relative}"));
        if let Some(path) = &current {
            if path.is_truthy()?
                && f.getattr("os")?
                    .getattr("path")?
                    .call_method1("join", (&root, relative))?
                    .eq(path)?
            {
                text.push_str(" ✓");
            }
        }
    }
    let hint = f.call_method1(
        "_join_hint_segments",
        ("↑↓-move", "→/enter-tag repo", "del-untag", "←/esc-back"),
    )?;
    text.push_str(&format!("\n{hint}"));
    trace!("result=<private>");
    Ok(text)
}

/// Describe fetch state and local repository counts.
/// Parameters: c - controller; f - rendering facade; progress - locked progress snapshot; visible - visible count.
/// Returns: header lines.
fn header(c: &Obj, f: &Obj, progress: &Obj, visible: usize) -> PyResult<Vec<String>> {
    trace!("c=<private> f=<display> progress=<private> visible={visible}");
    let owners = c.getattr("_clone_owners_query")?;
    let label = if owners.is_truthy()? {
        owners.extract::<Vec<String>>()?.join(", ")
    } else {
        c.getattr("_clone_owner")?.to_string()
    };
    let mut lines = vec![format!(
        "⬇ clone — {label} → {}",
        c.getattr("projects_root")?
    )];
    let rows = c.getattr("_clone_rows")?;
    let total = rows.len()?;
    let mut local = 0;
    for row in rows.try_iter()? {
        if row?.getattr("is_local")?.is_truthy()? {
            local += 1;
        }
    }
    let need = total - local;
    let pending = c.getattr("_clone_pending")?.is_truthy()?;
    let message = c.getattr("_clone_message")?;
    let show = c.getattr("_clone_show_on_disk")?.is_truthy()?;
    if c.getattr("_clone_job_pending")?.is_truthy()? {
        lines.push(format!("   {}", display_or(&message, "cloning…")?));
    } else if pending {
        lines.push(if progress.is_none() {
            "   fetching remotes…".into()
        } else {
            f.call_method1("format_clone_fetch_progress_line", (progress,))?
                .to_string()
        });
    } else if total == 0 {
        lines.push(format!(
            "   {}",
            display_or(&message, "no repositories — press o to change owner")?
        ));
    } else if visible == 0 && !show {
        lines.push(format!(
            "   all {local} remotes already on disk — D shows them · nothing to clone"
        ));
    }
    if total > 0 && !pending {
        if show {
            lines.push(format!(
                "   showing all {total} ({need} need clone · {local} on disk) · D hides on-disk"
            ));
        } else if local > 0 {
            lines.push(format!(
                "   {need} need clone · {local} already on disk hidden · D to show"
            ));
        }
        if c.getattr("_clone_from_cache")?.is_truthy()? {
            let age = c.getattr("_clone_cache_age_seconds")?;
            if !age.is_none() {
                let relative = f.call_method1("format_relative_age", (age,))?;
                lines.push(format!(
                    "   cached {relative} ago · R refreshes activity from GitHub"
                ));
            }
        }
    }
    trace!("result=<private>");
    Ok(lines)
}

/// Fit visible clone choices between the status and keyboard hints.
/// Parameters: c - controller; f - rendering facade; progress - fetch snapshot.
/// Returns: clone browser.
#[pyfunction]
pub fn render_clone_menu(c: &Obj, f: &Obj, progress: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<display> progress=<private>");
    let visible = c.call_method0("_clone_visible_rows")?;
    let total = visible.len()?;
    let mut lines = header(c, f, progress, total)?;
    let message = c.getattr("_clone_message")?;
    let trailing = total > 0 && message.is_truthy()?;
    let footer = 2 + usize::from(trailing);
    let mut window = c
        .call_method1("_clone_menu_list_budget", (lines.len(), footer))?
        .extract::<usize>()?;
    if total <= window {
        window = c
            .call_method1("_clone_menu_list_budget", (lines.len(), footer - 1))?
            .extract()?;
    }
    c.call_method0("_clamp_clone_cursor")?;
    let cursor = c.getattr("_clone_cursor")?.extract::<usize>()?;
    let start = if total > 0 {
        f.call_method1("_menu_window_start", (cursor, total, window))?
            .extract::<usize>()?
    } else {
        0
    };
    let marked = c.getattr("_clone_marked")?;
    for i in start..total.min(start + window) {
        let row = visible.get_item(i)?;
        let chosen = marked.contains(row.getattr("repo")?.getattr("full_name")?)?;
        let kw = [("selected", i == cursor), ("marked", chosen)].into_py_dict(c.py())?;
        lines.push(
            f.call_method("format_clone_row_label", (row,), Some(&kw))?
                .to_string(),
        );
    }
    if total > window {
        lines.push(format!("   ⟨ {}/{total} · ↑↓ scroll ⟩", cursor + 1));
    }
    if trailing {
        lines.push(format!("   {message}"));
    }
    let count = marked.len()?;
    let badge = if count == 0 {
        String::new()
    } else {
        format!(" ({count})")
    };
    lines.push(
        f.call_method1(
            "_join_hint_segments",
            (
                "↑↓-move",
                "space-mark",
                format!("enter-clone{badge} primary"),
                "l-link to project",
                "d-show/hide on-disk",
                "o-owner",
                "ctrl+v-paste owner",
                "f-favourites",
                "r-refresh from GitHub",
                "←/esc-back",
            ),
        )?
        .to_string(),
    );
    let text = lines.join("\n");
    trace!("result=<private>");
    Ok(text)
}

/// Show the owner editor.
/// Parameters: c - controller; f - rendering facade.
/// Returns: owner prompt.
#[pyfunction]
pub fn render_clone_owner(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<display>");
    let value = c.getattr("_clone_owner_editor")?.call_method0("render")?;
    let hint = f.call_method1(
        "_join_hint_segments",
        ("type-name", "ctrl+v-paste", "enter-load", "esc-cancel"),
    )?;
    let text = format!("⬇ clone — set GitHub owner\n   {value}\n{hint}");
    trace!("result=<private>");
    Ok(text)
}

/// Display a consistent snapshot of a running clone.
/// Parameters: f - rendering facade; state - locked run fields in controller order.
/// Returns: progress overlay.
#[pyfunction]
pub fn render_clone_progress(f: &Obj, state: &Obj) -> PyResult<String> {
    trace!("f=<display> state=<private>");
    let (index, total, repo, stage, detail, pct, overall, ok, failed, pending): (
        usize,
        usize,
        Obj,
        Obj,
        Obj,
        Obj,
        Obj,
        usize,
        usize,
        bool,
    ) = state.extract()?;
    let width = [("width", 28)].into_py_dict(f.py())?;
    let full = f.call_method("format_git_progress_bar", (&overall,), Some(&width))?;
    let bar = f.call_method("format_git_progress_bar", (&pct,), Some(&width))?;
    let mut text = format!(
        "⬇ cloning — {}/{}  {}\n   overall  {full}  {overall}%\n   {bar}  {pct}%\n   {}",
        index + 1,
        total.max(1),
        display_or(&repo, "…")?,
        display_or(&stage, "…")?
    );
    if detail.is_truthy()? {
        text.push_str(&format!("  ({detail})"));
    }
    if ok + failed > 0 {
        text.push_str(&format!("\n   done {ok}"));
    }
    if failed > 0 {
        text.push_str(&format!(" · failed {failed}"));
    }
    let hints = if pending {
        ("git progress live", "esc-background + back")
    } else {
        ("finished", "assign project id next or esc")
    };
    text.push_str(&format!(
        "\n{}",
        f.call_method1("_join_hint_segments", hints)?
    ));
    trace!("result=<private>");
    Ok(text)
}

/// Display the project details for a newly cloned repository.
/// Parameters: c - controller; f - rendering facade.
/// Returns: editable project form.
#[pyfunction]
pub fn render_clone_setup(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<display>");
    let item = c.getattr("_clone_setup_item")?;
    let (repo, path) = if item.is_truthy()? {
        (
            item.getattr("full_name")?.to_string(),
            item.getattr("target_path")?.to_string(),
        )
    } else {
        ("?".into(), String::new())
    };
    let focus = c.getattr("_clone_setup_field")?;
    let name = field(&c.getattr("_clone_setup_name_editor")?, focus.eq(0)?)?;
    let label = field(&c.getattr("_clone_setup_label_editor")?, focus.eq(1)?)?;
    let color = c.getattr("_clone_setup_color")?;
    let hex = f.call_method1("_color_hex", (&color,))?;
    let prefix = f.call_method1(
        "project_row_prefix",
        (hex, if label.is_empty() { "…" } else { &label }),
    )?;
    let mut text=format!("🏷 new project from clone — {repo}\n   path: {path}\n{}name:  {name}\n{}id:    {label}   (short tag like ACC / PA / KWAD)",marker(focus.eq(0)?),marker(focus.eq(1)?));
    text.push_str(&format!(
        "\n   color: rgb({},{},{})\n{prefix}{}  ← preview",
        color.get_item(0)?,
        color.get_item(1)?,
        color.get_item(2)?,
        if name.is_empty() { "…" } else { &name }
    ));
    let remaining = c.getattr("_clone_setup_queue")?.len()?;
    if remaining > 0 {
        text.push_str(&format!("\n   {remaining} more clone(s) after this"));
    }
    let hint = f.call_method1(
        "_join_hint_segments",
        (
            "↑↓/tab-field",
            "type-edit",
            "r-random color",
            "enter-create + link path",
            "esc-skip",
        ),
    )?;
    text.push_str(&format!("\n{hint}"));
    trace!("result=<private>");
    Ok(text)
}

/// Show marked favourite owners.
/// Parameters: c - controller; f - rendering facade.
/// Returns: owner picker.
#[pyfunction]
pub fn render_clone_favourites(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<display>");
    let mut text = format!(
        "⭐ favourite owners — load with enter (current: {})",
        c.getattr("_clone_owner")?
    );
    let names = c.getattr("_clone_favourites")?;
    if !names.is_truthy()? {
        text.push_str("\n   no favourites yet — press a to star the current owner");
    }
    for (i, item) in names.try_iter()?.enumerate() {
        let name = item?;
        let check = if c.getattr("_clone_fav_marked")?.contains(&name)? {
            "☑ "
        } else {
            "  "
        };
        text.push_str(&format!(
            "\n{}{check}{name}",
            marker(c.getattr("_clone_fav_cursor")?.eq(i)?)
        ));
    }
    let hint = f.call_method1(
        "_join_hint_segments",
        (
            "↑↓-move",
            "space-mark",
            "enter-load marked/current",
            "a-add current owner",
            "del-remove",
            "←/esc-back",
        ),
    )?;
    text.push_str(&format!("\n{hint}"));
    trace!("result=<private>");
    Ok(text)
}
