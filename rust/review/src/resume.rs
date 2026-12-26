//! Choose saved progress without converting potentially non-UTF-8 Git paths.
use crate::scope::file_paths;
use keyboard_workflows::trace;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PySet, PyTuple};

type Object<'py> = Bound<'py, PyAny>;

/// Legacy positions apply only to non-push reviews.
/// Parameters: saved - newest records first; mode - selected review kind.
/// Returns: applicable records in their original order.
#[pyfunction]
fn saved_positions<'py>(saved: &Object<'py>, mode: &str) -> PyResult<Bound<'py, PyTuple>> {
    trace!("saved=<positions> mode={mode}");
    let mut result = Vec::new();
    for entry in saved.try_iter()? {
        let item = entry?;
        if !item.is_none() {
            let kind = item.getattr("mode")?;
            if kind.eq(mode)? || (!kind.is_truthy()? && mode != "push") {
                result.push(item);
            }
        }
    }
    let result = PyTuple::new(saved.py(), result)?;
    trace!("positions={}", result.len());
    Ok(result)
}

/// Prefer a matching session token among sessions covering the same checkout.
/// Parameters: sessions - active terminals; paths - resolved projects; scoped - restrict to task paths;
/// position - saved selection; root - proposed checkout.
/// Returns: matching session index, or None.
fn eligible(
    sessions: &Object,
    paths: &[Object],
    scoped: bool,
    position: &Object,
    root: &Object,
) -> PyResult<Option<usize>> {
    trace!("sessions=<private> paths=<private> scoped={scoped} position=<private> root=<private>");
    let mut first = None;
    let mut linked = None;
    for (index, path) in paths.iter().enumerate() {
        let session = sessions.get_item(index)?;
        let matches = if scoped && session.getattr("review_worktrees")?.is_truthy()? {
            session
                .getattr("review_worktrees")?
                .contains(position.getattr("worktree_path")?)?
        } else {
            path.eq(root)?
        };
        let same_token = session
            .getattr("token")?
            .eq(position.getattr("session_token")?)?;
        if matches {
            first.get_or_insert(index);
            if same_token {
                first = Some(index);
                break;
            }
        } else if !scoped && same_token && linked.is_none() {
            let original = position.getattr("session_path")?;
            if original.is_truthy()? && session.getattr("project_path")?.eq(original)? {
                linked = Some(index);
            }
        }
    }
    if first.is_none() && linked.is_some() && root.call_method0("is_dir")?.is_truthy()? {
        first = linked;
    }
    trace!("index={first:?}");
    Ok(first)
}

/// Resume the newest eligible checkout, defaulting to the first live session.
/// Parameters: sessions - active terminals; positions - newest first; scoped - restrict task checkouts; path - pathlib constructor.
/// Returns: session index and selected path.
#[pyfunction]
fn initial_target<'py>(
    sessions: &Object<'py>,
    positions: &Object<'py>,
    scoped: bool,
    path: &Object<'py>,
) -> PyResult<(usize, Object<'py>)> {
    trace!("sessions=<private> positions=<private> scoped={scoped} path=<constructor>");
    let mut paths = Vec::new();
    for entry in sessions.try_iter()? {
        paths.push(
            path.call1((entry?.getattr("project_path")?,))?
                .call_method0("resolve")?,
        );
    }
    let mut result = (
        0,
        paths
            .first()
            .ok_or_else(|| pyo3::exceptions::PyIndexError::new_err("list index out of range"))?
            .clone(),
    );
    for entry in positions.try_iter()? {
        let position = entry?;
        let root = path.call1((position.getattr("worktree_path")?,))?;
        if let Some(index) = eligible(sessions, &paths, scoped, &position, &root)? {
            result = (index, root);
            break;
        }
    }
    trace!("index={} root=<private>", result.0);
    Ok(result)
}

/// Retain only checked files still visible and unchanged by the delivery range.
/// Parameters: position - saved checklist; workspace - loaded checkout; separator - task and delivery boundary; replace - dataclass copier.
/// Returns: updated checklist or None when the task or baseline differs.
#[pyfunction]
fn after_approvals<'py>(
    position: &Object<'py>,
    workspace: &Object<'py>,
    separator: &str,
    replace: &Object<'py>,
) -> PyResult<Option<Object<'py>>> {
    trace!("position=<private> workspace=<private> separator={separator} replace=<copier>");
    let before = position
        .getattr("snapshot")?
        .call_method1("partition", (separator,))?;
    let snapshot = workspace.getattr("snapshot")?;
    let now = snapshot.call_method1("partition", (separator,))?;
    let mut result = None;
    if before.get_item(0)?.eq(now.get_item(0)?)?
        && workspace
            .getattr("approved_bases")?
            .contains(position.getattr("review_base")?)?
    {
        let py = position.py();
        let paths = file_paths(&workspace.getattr("files")?)?;
        let shown = PySet::empty(py)?;
        for name in paths.iter() {
            shown.add(name)?;
        }
        if !before.get_item(2)?.eq(now.get_item(2)?)? {
            let count = workspace.getattr("push_files")?.len()?;
            for path in paths.iter().rev().take(count) {
                shown.discard(path)?;
            }
        }
        let mut kept = Vec::new();
        for path in position.getattr("reviewed_files")?.try_iter()? {
            let path = path?;
            if shown.contains(&path)? {
                kept.push(path);
            }
        }
        let fields = PyDict::new(py);
        fields.set_item("snapshot", snapshot)?;
        fields.set_item("review_base", workspace.getattr("review_base")?)?;
        fields.set_item("visited_pages", PyTuple::empty(py))?;
        fields.set_item("reviewed_files", PyTuple::new(py, kept)?)?;
        result = Some(replace.call((position,), Some(&fields))?);
    }
    trace!("checklist_present={}", result.is_some());
    Ok(result)
}

/// Restore the first compatible cursor for this root and branch.
/// Parameters: positions - saved selections; workspace - loaded checkout; approvals - approval reconciliation callback.
/// Returns: applicable cursor or None.
#[pyfunction]
fn matching_position<'py>(
    positions: &Object<'py>,
    workspace: &Object<'py>,
    approvals: &Object<'py>,
) -> PyResult<Option<Object<'py>>> {
    trace!("positions=<private> workspace=<private> approvals=<callback>");
    let root = workspace.getattr("root")?.str()?;
    let mut result = None;
    for entry in positions.try_iter()? {
        let item = entry?;
        if !item.getattr("worktree_path")?.eq(&root)? {
            continue;
        }
        if !item.getattr("mode")?.is_truthy()? {
            result = Some(item);
            break;
        }
        let snapshot = item.getattr("snapshot")?;
        if snapshot.is_truthy()? && item.getattr("branch")?.eq(workspace.getattr("branch")?)? {
            if snapshot.eq(workspace.getattr("snapshot")?)?
                && item
                    .getattr("review_base")?
                    .eq(workspace.getattr("review_base")?)?
            {
                result = Some(item);
                break;
            }
            let updated = approvals.call1((item, workspace))?;
            if updated.is_truthy()? {
                result = Some(updated);
                break;
            }
        }
    }
    trace!("position_present={}", result.is_some());
    Ok(result)
}

/// Register saved review selection operations.
/// Parameters: module - Python review extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(saved_positions, module)?)?;
    module.add_function(wrap_pyfunction!(initial_target, module)?)?;
    module.add_function(wrap_pyfunction!(matching_position, module)?)?;
    module.add_function(wrap_pyfunction!(after_approvals, module)?)?;
    trace!("result=()");
    Ok(())
}
