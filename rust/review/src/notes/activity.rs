//! Assemble project and workspace graphs from cached activity.
use super::status::optional;
use super::*;
use pyo3::types::{PyDict, PySet};

/// Calculate the number of complete graphs that fit below a project menu.
/// Parameters: rows - available rows; menu - occupied rows; height - graph height.
/// Returns: number of complete graphs.
#[pyfunction]
pub fn graph_budget(rows: usize, menu: usize, height: usize) -> PyResult<usize> {
    trace!("rows={rows} menu={menu} height={height}");
    let result = rows
        .saturating_sub(menu)
        .checked_div(height)
        .ok_or_else(|| pyo3::exceptions::PyZeroDivisionError::new_err("zero graph height"))?;
    trace!("result={result}");
    Ok(result)
}

/// Insert graph slots without shifting earlier positions and remember the menu.
/// Parameters: c - controller; lines - menu rows; slots - graph insertion pairs.
/// Returns: joined menu.
#[pyfunction]
pub fn join_menu(c: &Obj, lines: &Lines, slots: &Lines) -> PyResult<String> {
    trace!("c=<private> lines=<private> slots=<private>");
    if !slots.is_empty() {
        let budget = c
            .call_method1("_project_commit_graph_budget", (lines.len(),))?
            .extract::<usize>()?;
        for index in (0..budget.min(slots.len())).rev() {
            let slot = slots.get_item(index)?;
            lines.call_method1("insert", (slot.get_item(0)?, slot.get_item(1)?))?;
        }
    }
    let text = PyString::new(c.py(), "\n")
        .call_method1("join", (lines,))?
        .extract::<String>()?;
    c.setattr("_last_project_menu_text", &text)?;
    trace!("result=<private>");
    Ok(text)
}

/// Gather the repository slug when cached statistics are available.
/// Parameters: stats - statistics cache; path - project path; repos - selected repositories.
/// Returns: None.
fn add_slug(stats: &Obj, path: &Obj, repos: &Bound<PySet>) -> PyResult<()> {
    trace!("stats=<private> path=<private> repos=<private>");
    if !stats.is_none() {
        let record = stats.call_method1("get", (path,))?;
        if !record.is_none() {
            let slug = record.getattr("repo_slug")?;
            if slug.is_truthy()? {
                repos.add(slug)?;
            }
        }
    }
    trace!("result=()");
    Ok(())
}

/// Aggregate cached commits over the workspace and visible GitHub repositories.
/// Parameters: c - controller; stats - statistics cache; repos - visible GitHub repositories.
/// Returns: totals keyed by day.
fn workspace_counts<'py>(c: &Obj<'py>, stats: &Obj, repos: &Bound<PySet>) -> PyResult<Obj<'py>> {
    trace!("c=<private> stats=<private> repos=<private>");
    for project in c.getattr("_projects")?.try_iter()? {
        let project = project?;
        if !project.getattr("hidden")?.is_truthy()? && !stats.is_none() {
            add_slug(stats, &project.getattr("path")?, repos)?;
        }
    }
    let totals = PyDict::new(c.py());
    for path in c
        .call_method0("_workspace_commit_graph_repo_paths")?
        .try_iter()?
    {
        let counts = c
            .getattr("_project_commit_days_cache")?
            .call_method1("peek", (path?,))?;
        if counts.is_truthy()? {
            for pair in counts.call_method0("items")?.try_iter()? {
                let pair = pair?;
                let day = pair.get_item(0)?;
                let sum = totals
                    .call_method1("get", (&day, 0))?
                    .add(pair.get_item(1)?)?;
                totals.set_item(day, sum)?;
            }
        }
    }
    trace!("result=<private>");
    Ok(totals.into_any())
}

/// Combine the older separate activity caches when no shared snapshot exists.
/// Parameters: c - controller; f - facade; path - selected project or None; options - graph keyword arguments.
/// Returns: commit counts.
fn cached_counts<'py>(
    c: &Obj<'py>,
    f: &Obj<'py>,
    path: Option<&Obj<'py>>,
    options: &Bound<PyDict>,
) -> PyResult<Obj<'py>> {
    trace!("c=<private> f=<module> path=<private> options=<private>");
    let stats = optional(c, "_project_github_stats_cache")?;
    let repos = PySet::empty(c.py())?;
    let counts = if let Some(path) = path {
        let commits = c
            .getattr("_project_commit_days_cache")?
            .call_method1("peek", (path,))?;
        add_slug(&stats, path, &repos)?;
        if commits.is_truthy()? {
            commits
        } else {
            PyDict::new(c.py()).into_any()
        }
    } else {
        workspace_counts(c, &stats, &repos)?
    };
    let stars = if repos.is_empty() {
        PyDict::new(c.py()).into_any()
    } else {
        let entries = c
            .py()
            .import("builtins")?
            .call_method1("getattr", (c, "_github_activity_entries", ()))?;
        f.call_method(
            "github_positive_star_days",
            (entries,),
            Some(&[("repositories", repos)].into_py_dict(c.py())?),
        )?
    };
    options.set_item("star_counts", stars)?;
    let tokens = optional(c, "_daily_token_cache")?;
    let values = match (tokens.is_none(), path) {
        (false, Some(path)) => tokens.call_method1("peek_project", (path,))?,
        (false, None) => tokens.call_method0("peek")?,
        (true, Some(_)) => PyDict::new(c.py()).into_any(),
        (true, None) => c.py().None().into_bound(c.py()),
    };
    options.set_item("token_counts", values)?;
    trace!("result=<private>");
    Ok(counts)
}

/// Render the selected project or whole workspace using one source of activity.
/// Parameters: c - controller; f - facade; entry - project or None; indent - project padding.
/// Returns: encoded graph or empty text.
#[pyfunction]
#[pyo3(signature=(c,f,entry,indent))]
pub fn activity_graph<'py>(
    c: &Obj<'py>,
    f: &Obj<'py>,
    entry: Option<&Obj<'py>>,
    indent: usize,
) -> PyResult<String> {
    trace!("c=<private> f=<module> entry=<private> indent={indent}");
    let path = match entry {
        Some(e) if e.getattr("hidden")?.is_truthy()? => None,
        Some(e) => Some(e.getattr("path")?),
        None => None,
    };
    let mut text = String::new();
    let visible = match &path {
        Some(p) => p.is_truthy()?,
        None => entry.is_none(),
    };
    if visible {
        let options = PyDict::new(c.py());
        let method = if let Some(path) = &path {
            options.set_item("indent", indent)?;
            ("project", "commit_graph_row_payload", Some(path))
        } else {
            ("workspace", "commit_graph_payload", None)
        };
        let mut shared = if entry.is_none() {
            optional(c, "_acc_activity_cache")?
        } else {
            c.py().None().into_bound(c.py())
        };
        if !shared.is_truthy()? {
            shared = optional(c, "_project_commit_days_cache")?;
        }
        let snapshot = !shared.is_none() && shared.hasattr(method.0)?;
        let counts = if snapshot {
            let activity = if let Some(path) = method.2 {
                shared.call_method1(method.0, (path,))?
            } else {
                shared.call_method0(method.0)?
            };
            for (key, field) in [
                ("stars", "star_counts"),
                ("tokens", "token_counts"),
                ("minus_stars", "loss_counts"),
            ] {
                options.set_item(
                    field,
                    activity.call_method1("get", (key, PyDict::new(c.py())))?,
                )?;
            }
            if entry.is_none() {
                options.set_item("runtime_cells", activity.call_method1("get", ("runtime",))?)?;
            }
            activity.call_method1("get", ("commits", PyDict::new(c.py())))?
        } else {
            cached_counts(c, f, path.as_ref(), &options)?
        };
        if snapshot
            || entry.is_none()
            || counts.is_truthy()?
            || options.as_any().get_item("star_counts")?.is_truthy()?
            || options.as_any().get_item("token_counts")?.is_truthy()?
        {
            text = f
                .call_method(method.1, (counts,), Some(&options))?
                .extract()?;
        }
    }
    trace!("result=<private>");
    Ok(text)
}
