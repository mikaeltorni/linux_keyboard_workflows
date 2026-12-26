//! Completion status and file numbering for one terminal's worktrees.
//! Keep Python paths intact, including non-UTF-8 Git names.

use keyboard_workflows::trace;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyTuple};

type Object<'py> = Bound<'py, PyAny>;

#[derive(Debug, PartialEq)]
enum Status {
    Pending,
    Dismissed,
    Published,
    Reviewed,
    External,
}

/// Classify a checkout using the most specific delivery evidence first.
/// Parameters: workspace - current checkout; include_files - treat current changes as pending.
/// Returns: completion classification.
fn status(workspace: &Object, include_files: bool) -> PyResult<Status> {
    trace!("workspace=<checkout> include_files={include_files}");
    let set = |name: &str| workspace.getattr(name)?.is_truthy();
    let result = if include_files && set("files")? {
        Status::Pending
    } else if set("dismissed_merge")? {
        Status::Dismissed
    } else if set("published_ref")? {
        Status::Published
    } else if set("reviewed_head")? {
        Status::Reviewed
    } else if set("external_delta")? {
        Status::External
    } else {
        Status::Pending
    };
    trace!("status={result:?}");
    Ok(result)
}

/// Check whether any approval is outstanding.
/// Parameters: workspace - loaded checkout.
/// Returns: true when no new approval is needed.
#[pyfunction]
fn settled(workspace: &Object) -> PyResult<bool> {
    trace!("workspace=<checkout>");
    let result = status(workspace, true)? != Status::Pending;
    trace!("{result}");
    Ok(result)
}

/// Label completion without claiming that a dismissed merge was approved.
/// Parameters: workspace - settled checkout.
/// Returns: the label for the close action.
#[pyfunction]
fn completion_label(workspace: &Object) -> PyResult<&'static str> {
    trace!("workspace=<checkout>");
    let result = match status(workspace, false)? {
        Status::Dismissed => crate::prompt::DISMISSED,
        Status::Published => "Already published",
        Status::Reviewed => "Already reviewed",
        Status::Pending | Status::External => "External release accepted",
    };
    trace!("{result}");
    Ok(result)
}

/// Keep external release summaries visible on automatic traversal.
/// Parameters: workspace - current checkout; action - traversal mode.
/// Returns: whether to advance now.
#[pyfunction]
fn advance_summary(workspace: &Object, action: &str) -> PyResult<bool> {
    trace!("workspace=<checkout> action={action}");
    let result = action == "continue"
        || (action == "auto"
            && workspace.getattr("published_ref")?.is_truthy()?
            && !workspace.getattr("external_delta")?.is_truthy()?);
    trace!("{result}");
    Ok(result)
}

/// Extract ordered paths without copying the diff text.
/// Parameters: files - iterable of diff records.
/// Returns: a tuple of their original Python path strings.
pub(crate) fn file_paths<'py>(files: &Object<'py>) -> PyResult<Bound<'py, PyTuple>> {
    trace!("files=<diff records>");
    let paths = files
        .try_iter()?
        .map(|file| file?.getattr("path"))
        .collect::<PyResult<Vec<_>>>()?;
    let result = PyTuple::new(files.py(), paths)?;
    trace!("paths={}", result.len());
    Ok(result)
}

/// Replace a checkout's evidence, clearing stale state after a failed scan.
/// Parameters: scope - terminal index; path - checkout; workspace - scan or None; changes - measured deltas.
/// Returns: None.
#[pyfunction]
fn index_checkout(
    scope: &Object,
    path: &Object,
    workspace: &Object,
    changes: &Object,
) -> PyResult<()> {
    trace!("scope=<review> path=<checkout> workspace=<scan> changes=<deltas>");
    let py = scope.py();
    let deliveries = scope.getattr("deliveries")?;
    let deltas = scope.getattr("changes")?;
    deliveries.call_method1("pop", (path, py.None()))?;
    deltas.call_method1("pop", (path, py.None()))?;
    if workspace.is_truthy()? {
        let target = workspace.getattr("close_delivery")?;
        if target.is_truthy()? {
            deliveries.set_item(path, target)?;
        }
        deltas.set_item(path, changes)?;
    }
    for field in ["reviewed", "published", "dismissed"] {
        scope.getattr(field)?.call_method1("discard", (path,))?;
    }
    let files = scope.getattr("files")?;
    if workspace.is_none() {
        files.set_item(path, py.None())?;
    } else {
        let paths = match status(workspace, true)? {
            Status::Pending => file_paths(&workspace.getattr("files")?)?.into_any(),
            Status::Dismissed => {
                scope.getattr("dismissed")?.call_method1("add", (path,))?;
                PyTuple::empty(py).into_any()
            }
            Status::Published => {
                scope.getattr("published")?.call_method1("add", (path,))?;
                file_paths(&workspace.getattr("published_files")?)?.into_any()
            }
            Status::Reviewed | Status::External => {
                scope.getattr("reviewed")?.call_method1("add", (path,))?;
                workspace.getattr("reviewed_paths")?
            }
        };
        files.set_item(path, paths)?;
    }
    trace!("None");
    Ok(())
}

/// Decide whether to pause on publication before moving to pending work.
/// Parameters: scope - terminal index; path - selected root; paths - session roots; accepted - visited roots.
/// Returns: whether to show the history.
#[pyfunction]
fn offer_history(
    scope: &Object,
    path: &Object,
    paths: &Object,
    accepted: &Object,
) -> PyResult<bool> {
    trace!("scope=<review> path=<checkout> paths=<roots> accepted=<visited>");
    let published = scope.getattr("published")?;
    let mut other = false;
    let mut pending = false;
    if published.contains(path)? {
        let roots = scope.py().import("pathlib")?.getattr("Path")?;
        let current = path.str()?;
        let complete = published.call_method1(
            "union",
            (scope.getattr("reviewed")?, scope.getattr("dismissed")?),
        )?;
        for entry in paths.try_iter()? {
            let item = entry?;
            other |= !item.eq(&current)? && !accepted.contains(&item)?;
            pending |= !complete.contains(roots.call1((item,))?)?;
            if other && pending {
                break;
            }
        }
    }
    let result = other && pending;
    trace!("{result}");
    Ok(result)
}

/// Assign continuous sidebar numbers, excluding already published history.
/// Parameters: scope - terminal index; paths - checkout paths in sidebar order.
/// Returns: first number per checkout and the total file count.
#[pyfunction]
fn file_numbers<'py>(
    scope: &Object<'py>,
    paths: &Object<'py>,
) -> PyResult<(Bound<'py, PyDict>, usize)> {
    trace!("scope=<review> paths=<roots>");
    let first = PyDict::new(scope.py());
    let mut total = 0;
    let published = scope.getattr("published")?;
    let files = scope.getattr("files")?;
    for entry in paths.try_iter()? {
        let path = entry?;
        if !published.contains(&path)? {
            first.set_item(&path, total + 1)?;
            let names = files.call_method1("get", (path,))?;
            if !names.is_none() {
                total += names.len()?;
            }
        }
    }
    trace!("first=<{} roots> total={total}", first.len());
    Ok((first, total))
}

/// Register the checkout operations with the existing review extension.
/// Parameters: module - Python review module.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=keyboard_review");
    module.add_function(wrap_pyfunction!(settled, module)?)?;
    module.add_function(wrap_pyfunction!(completion_label, module)?)?;
    module.add_function(wrap_pyfunction!(advance_summary, module)?)?;
    module.add_function(wrap_pyfunction!(index_checkout, module)?)?;
    module.add_function(wrap_pyfunction!(offer_history, module)?)?;
    module.add_function(wrap_pyfunction!(file_numbers, module)?)?;
    module.add_function(wrap_pyfunction!(file_number, module)?)?;
    trace!("None");
    Ok(())
}

/// Resolve a displayed file number within the active checkout or whole terminal.
/// Parameters: review - locked review controller; index - zero-based checkout file.
/// Returns: one-based display number and displayed file count.
#[pyfunction]
fn file_number(review: &Object, index: i64) -> PyResult<(i64, usize)> {
    trace!("review=<controller> index={index}");
    let workspace = review.getattr("workspace")?;
    let scope = review.getattr("_scope")?;
    let result = if scope.is_truthy()?
        && review
            .call_method0("_multiple_cli_worktrees")?
            .is_truthy()?
        && !review.getattr("_push_review")?.is_truthy()?
        && !workspace.getattr("viewing_published")?.is_truthy()?
    {
        let session = review
            .getattr("sessions")?
            .get_item(review.getattr("session_index")?)?;
        let path = review.py().import("pathlib")?.getattr("Path")?;
        let roots = session
            .getattr("review_worktrees")?
            .try_iter()?
            .map(|entry| path.call1((entry?,)))
            .collect::<PyResult<Vec<_>>>()?;
        let roots = PyTuple::new(review.py(), roots)?;
        let (first, total) = file_numbers(&scope, roots.as_any())?;
        let start = first
            .call_method1("get", (workspace.getattr("root")?, 1))?
            .extract::<i64>()?;
        (start + index, total)
    } else {
        (index + 1, workspace.getattr("files")?.len()?)
    };
    trace!("{result:?}");
    Ok(result)
}
