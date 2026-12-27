//! Silent project footer rendering on the input thread.
use super::*;
use pyo3::{exceptions::PyOSError, types::PySet};

/// Decorate linked projects with repository counts.
/// Parameters: api - display facade; c - controller; project - catalog entry.
/// Returns: decorated project name.
#[pyfunction]
pub(super) fn notes_project_metrics_name(api: &Obj, c: &Obj, project: &Obj) -> PyResult<String> {
    let name: String = project.getattr("name")?.extract()?;
    let path = project.getattr("path")?;
    if !path.is_truthy()? {
        return Ok(name);
    }
    let stats = c
        .getattr("_project_github_stats_cache")?
        .call_method1("get", (path,))?;
    let (stars, forks) = if stats.is_none() {
        ("?".into(), "?".into())
    } else {
        (
            stats.getattr("stars")?.to_string(),
            stats.getattr("forks")?.to_string(),
        )
    };
    Ok(format!(
        "{name} {}★{stars}{} {}⑂{forks}{}",
        api.getattr("STAR_FG_MARKER")?,
        api.getattr("STAR_FG_END")?,
        api.getattr("FORK_FG_MARKER")?,
        api.getattr("FORK_FG_END")?
    ))
}

/// Resolve a stored display name.
/// Parameters: c - controller; name - display name.
/// Returns: decorated or original name.
#[pyfunction]
pub(super) fn notes_project_metrics_for_name(c: &Obj, name: String) -> PyResult<String> {
    for entry in c.getattr("_projects")?.try_iter()? {
        let entry = entry?;
        if entry.getattr("name")?.eq(&name)? {
            return c.call_method1("_project_metrics_name", (entry,))?.extract();
        }
    }
    Ok(name)
}

/// Refresh stale project markers once on lookup failure.
/// Parameters: api - display facade; c - controller; id - optional project identifier.
/// Returns: marker prefix.
#[pyfunction]
pub(super) fn notes_project_marker(api: &Obj, c: &Obj, id: &Obj) -> PyResult<String> {
    if id.is_none() {
        return Ok(String::new());
    }
    let mut entry = find(&c.getattr("_projects")?, id)?;
    if entry.is_none() {
        c.setattr(
            "_projects",
            c.getattr("store")?.call_method0("read_projects")?,
        )?;
        entry = find(&c.getattr("_projects")?, id)?;
    }
    if let Some((_, row)) = entry {
        return api
            .call_method1(
                "project_row_prefix",
                (
                    api.call_method1("_color_hex", (row.getattr("color")?,))?,
                    row.getattr("label")?,
                ),
            )?
            .extract();
    }
    Ok(String::new())
}

/// Read a cheap invalidation token.
/// Parameters: c - controller.
/// Returns: timestamp and size when available.
#[pyfunction]
pub(super) fn notes_project_completion_file_token_value(c: &Obj) -> PyResult<Option<(i64, u64)>> {
    match c.getattr("store")?.getattr("path")?.call_method0("stat") {
        Ok(stat) => Ok(Some((
            stat.getattr("st_mtime_ns")?.extract()?,
            stat.getattr("st_size")?.extract()?,
        ))),
        Err(e) if e.is_instance_of::<PyOSError>(c.py()) => Ok(None),
        Err(e) => Err(e),
    }
}

/// Refresh counts on catalog or file changes.
/// Parameters: c - controller.
/// Returns: cached completion map.
#[pyfunction]
pub(super) fn notes_project_completion_snapshot<'py>(c: &Obj<'py>) -> PyResult<Obj<'py>> {
    let ids = PySet::empty(c.py())?;
    for row in c.getattr("_projects")?.try_iter()? {
        ids.add(row?.getattr("id")?)?;
    }
    let cache = c.getattr("_project_completion_cache")?;
    let token = c.call_method0("_project_completion_file_token_value")?;
    if cache.is_none()
        || !c
            .py()
            .import("builtins")?
            .call_method1("set", (cache,))?
            .eq(ids)?
        || !token.eq(c.getattr("_project_completion_file_token")?)?
    {
        let fresh = c.getattr("store")?.call_method0("project_completion")?;
        c.setattr("_project_completion_cache", &fresh)?;
        c.setattr(
            "_project_completion_file_token",
            c.call_method0("_project_completion_file_token_value")?,
        )?;
        event!(c,"notes_mode.py:project_completion_snapshot_refreshed","project_count"=>fresh.len()?);
    }
    c.getattr("_project_completion_cache")
}

/// Read completion totals with zero defaults.
/// Parameters: snapshot - completion map; id - project identifier.
/// Returns: percentage, completed and total counts.
fn counts(snapshot: &Obj, id: &Obj) -> PyResult<(i64, i64, i64)> {
    let stats = snapshot.call_method1("get", (id,))?;
    if stats.is_none() {
        return Ok((0, 0, 0));
    }
    Ok((
        stats.getattr("percent")?.extract()?,
        stats.getattr("done")?.extract()?,
        stats.getattr("total")?.extract()?,
    ))
}

/// Render a compact row or detailed footer.
/// Parameters: api - display facade; c - controller; id - project identifier; compact - use menu width.
/// Returns: completion gauge.
#[pyfunction]
pub(super) fn notes_project_gauge(api: &Obj, c: &Obj, id: &Obj, compact: bool) -> PyResult<String> {
    if !compact && id.is_none() {
        return Ok(String::new());
    }
    let (percent, done, total) = counts(&c.call_method0("_project_completion_snapshot")?, id)?;
    if compact {
        let args = [("width", api.getattr("_MENU_PROGRESS_BAR_WIDTH")?)].into_py_dict(c.py())?;
        let gauge = api.call_method("format_progress_bar", (percent,), Some(&args))?;
        Ok(format!("{gauge} {percent:>3}% {done}/{total}"))
    } else if total > 0 {
        let gauge = api.call_method1("format_progress_bar", (percent,))?;
        Ok(format!("{gauge} {percent}% {done}/{total}"))
    } else {
        Ok(String::new())
    }
}

/// Assemble visible rows from nonblocking Git caches.
/// Parameters: api - display facade; c - controller.
/// Returns: footer rows in catalog order.
#[pyfunction]
pub(super) fn notes_project_completion_rows<'py>(
    api: &Obj,
    c: &Obj<'py>,
) -> PyResult<Bound<'py, PyList>> {
    let rows = PyList::empty(c.py());
    let projects = c.getattr("_projects")?;
    let paths = PyList::empty(c.py());
    let mut visible = vec![];
    for (i, p) in projects.try_iter()?.enumerate() {
        let p = p?;
        if !p.getattr("hidden")?.is_truthy()? {
            paths.append(p.getattr("path")?)?;
            visible.push((i + 1, p));
        }
    }
    c.getattr("_project_commit_days_cache")?.call_method1(
        "prime",
        (c.call_method0("_workspace_commit_graph_repo_paths")?,),
    )?;
    if let Ok(cache) = c.getattr("_daily_token_cache") {
        if !cache.is_none() {
            cache.call_method0("prime")?;
        }
    }
    if projects.is_empty()? {
        return Ok(rows);
    }
    c.getattr("_project_unpushed_cache")?
        .call_method1("prime", (&paths,))?;
    let primary = c.call_method0("_footer_primary_unpushed_cache")?;
    let age = c.getattr("_project_commit_age_cache")?;
    let diff = c.getattr("_project_diff_stat_cache")?;
    age.call_method1("prime", (&paths,))?;
    diff.call_method1("prime", (&paths,))?;
    let snapshot = c.call_method0("_project_completion_snapshot")?;
    for (slot, p) in visible {
        let (percent, done, total) = counts(&snapshot, &p.getattr("id")?)?;
        let path = p.getattr("path")?;
        let pending = primary.call_method1("peek", (&path,))?;
        let seconds = age.call_method1("peek", (&path,))?;
        let summary = diff.call_method1("peek", (&path,))?;
        let (added, removed, dirty) = if summary.is_none() {
            (None, None, None)
        } else {
            let stat = summary.getattr("stat")?;
            let dirty = Some(summary.getattr("dirty_count")?);
            if stat.is_truthy()? {
                (
                    Some(stat.getattr("added")?),
                    Some(stat.getattr("removed")?),
                    dirty,
                )
            } else {
                (None, None, dirty)
            }
        };
        rows.append((
            slot,
            c.call_method1("_project_metrics_name", (&p,))?,
            api.call_method1("_color_hex", (p.getattr("color")?,))?,
            percent,
            done,
            total,
            pending,
            p.getattr("label")?,
            seconds,
            added,
            removed,
            dirty,
        ))?;
    }
    Ok(rows)
}
