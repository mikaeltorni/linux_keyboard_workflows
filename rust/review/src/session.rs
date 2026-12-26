//! Navigation and resumable coverage for one terminal's pinned ranges.
use crate::scope::file_paths;
use keyboard_workflows::trace;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PySet, PyTuple};

type Object<'py> = Bound<'py, PyAny>;

/// Disambiguate repeated checkout paths with short commit names.
/// Parameters: patches - ordered ranges; path - Python path constructor.
/// Returns: ordered display paths.
#[pyfunction]
fn sidebar_paths<'py>(patches: &Object<'py>, path: &Object<'py>) -> PyResult<Bound<'py, PyTuple>> {
    trace!("patches=<ranges> path=Path");
    let py = patches.py();
    let seen = PySet::empty(py)?;
    let duplicates = PySet::empty(py)?;
    let mut entries = Vec::new();
    for patch in patches.try_iter()? {
        let candidate = patch?.getattr("candidate")?;
        let root = path.call1((candidate.getattr("repo_path")?,))?;
        if seen.contains(&root)? {
            duplicates.add(&root)?;
        }
        seen.add(&root)?;
        entries.push((root, candidate));
    }
    let mut names = Vec::with_capacity(entries.len());
    for (root, candidate) in entries {
        let name = if duplicates.contains(&root)? {
            let suffix = candidate
                .getattr("review_head")?
                .get_item(pyo3::types::PySlice::new(py, 0, 8, 1))?;
            let label = root.getattr("name")?.add(" · ")?.add(suffix)?;
            root.call_method1("with_name", (label,))?
        } else {
            root
        };
        names.push(name);
    }
    let result = PyTuple::new(py, names)?;
    trace!("result=<{} paths>", result.len());
    Ok(result)
}

/// Select a range modulo the remaining list after optional submission.
/// Parameters: plan - terminal review; offset - relative navigation; submitted - remove current range;
/// totals - totals constructor; reviewed - approval predicate.
/// Returns: active candidate and outstanding work outside it.
#[pyfunction]
fn select_patch<'py>(
    plan: &Object<'py>,
    offset: &Object<'py>,
    submitted: bool,
    totals: &Object<'py>,
    reviewed: &Object<'py>,
) -> PyResult<(Object<'py>, Object<'py>)> {
    trace!("plan=<review> offset={offset} submitted={submitted} totals=Totals reviewed=already_reviewed");
    let patches = plan.getattr("patches")?;
    let old = plan.getattr("index")?;
    if submitted {
        patches.call_method1("pop", (&old,))?;
    }
    // Preserve Python's signed modulo and arbitrary integer offsets.
    let index = old.add(offset)?.rem(patches.len()?)?.extract::<usize>()?;
    plan.setattr("index", index)?;
    let following = plan.getattr("following")?;
    let mut commits = following.getattr("commits")?;
    let mut additions = following.getattr("additions")?;
    let mut deletions = following.getattr("deletions")?;
    let mut available = following.getattr("available")?.is_truthy()?;
    for (at, patch) in patches.try_iter()?.enumerate() {
        let patch = patch?;
        if at != index
            && !reviewed
                .call1((patch.getattr("candidate")?,))?
                .is_truthy()?
        {
            let other = patch.getattr("remaining")?;
            commits = commits.add(other.getattr("commits")?)?;
            additions = additions.add(other.getattr("additions")?)?;
            deletions = deletions.add(other.getattr("deletions")?)?;
            available &= other.getattr("available")?.is_truthy()?;
        }
    }
    let count = totals.call1((commits, additions, deletions, available))?;
    let candidate = patches.get_item(index)?.getattr("candidate")?;
    trace!("candidate=<range> count={count}");
    Ok((candidate, count))
}

/// Count work left for a saved checklist.
/// Parameters: patch - pinned range; position - saved selection; totals - totals constructor.
/// Returns: workload for the remaining files.
#[pyfunction]
fn remaining_work<'py>(
    patch: &Object<'py>,
    position: &Object<'py>,
    totals: &Object<'py>,
) -> PyResult<Object<'py>> {
    trace!("patch=<range> position=<selection> totals=Totals");
    let paths = patch.getattr("paths")?;
    let reviewed = position.getattr("reviewed_files")?;
    let complete = !paths.is_none()
        && PySet::empty(patch.py())?
            .call_method1("union", (reviewed,))?
            .call_method1("issuperset", (paths,))?
            .is_truthy()?;
    let commits = if complete {
        0usize.into_pyobject(patch.py())?.into_any()
    } else {
        patch.getattr("candidate")?.getattr("count")?
    };
    let result = totals.call1((
        commits,
        position.getattr("remaining_additions")?,
        position.getattr("remaining_deletions")?,
    ))?;
    trace!("result={result}");
    Ok(result)
}

/// Record the selected patch's diff, coverage and publication gates.
/// Parameters: plan - current session; candidate - revised range; workspace - loaded diff;
/// position - saved checklist; ready - approval gate; notified - approval sent; totals - totals constructor.
/// Returns: None.
#[pyfunction]
fn remember_patch(
    plan: &Object,
    candidate: &Object,
    workspace: &Object,
    position: &Object,
    ready: &Object,
    notified: &Object,
    totals: &Object,
) -> PyResult<()> {
    trace!("plan=<session> candidate=<range> workspace=<diff> position=<selection> ready={ready} notified={notified} totals=Totals");
    let patch = plan.getattr("patches")?.get_item(plan.getattr("index")?)?;
    let files = workspace.getattr("files")?;
    patch.setattr("candidate", candidate)?;
    patch.setattr("paths", file_paths(&files)?)?;
    patch.setattr("position", position)?;
    patch.setattr("ready", ready)?;
    patch.setattr("notified", notified)?;
    if position.is_truthy()? {
        patch.setattr("remaining", remaining_work(&patch, position, totals)?)?;
    } else if !files.is_truthy()? {
        patch.setattr("remaining", totals.call0()?)?;
    }
    trace!("None");
    Ok(())
}

/// Select the latest matching checkout and restore only exact range snapshots.
/// Parameters: plan - scanned ranges; positions - newest saved positions first; totals - totals constructor.
/// Returns: None.
#[pyfunction]
fn resume_patches(plan: &Object, positions: &Object, totals: &Object) -> PyResult<()> {
    trace!("plan=<session> positions=<saved> totals=Totals");
    let py = plan.py();
    let by_branch = PyDict::new(py);
    let patches = plan.getattr("patches")?;
    for (index, entry) in patches.try_iter()?.enumerate() {
        let candidate = entry?.getattr("candidate")?;
        let identity = (
            candidate.getattr("repo_path")?,
            candidate.getattr("branch_name")?,
        );
        by_branch.call_method1("setdefault", (identity, index))?;
    }
    let mut selected = false;
    for entry in positions.try_iter()? {
        let position = entry?;
        let identity = (
            position.getattr("worktree_path")?,
            position.getattr("branch")?,
        );
        let Some(index) = by_branch.get_item(identity)? else {
            continue;
        };
        if !selected {
            plan.setattr("index", &index)?;
            selected = true;
        }
        let patch = patches.get_item(index)?;
        let candidate = patch.getattr("candidate")?;
        let head = candidate.getattr("review_head")?;
        let base = candidate.getattr("review_base")?;
        if head.is_truthy()?
            && base.is_truthy()?
            && base.eq(position.getattr("review_base")?)?
            && position.getattr("snapshot")?.eq(format!("{base}:{head}"))?
        {
            patch.setattr("position", &position)?;
            patch.setattr("remaining", remaining_work(&patch, &position, totals)?)?;
        }
    }
    trace!("None");
    Ok(())
}

/// Publish terminal range operations on the review extension.
/// Parameters: module - Python review module.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=keyboard_review");
    module.add_function(wrap_pyfunction!(sidebar_paths, module)?)?;
    module.add_function(wrap_pyfunction!(select_patch, module)?)?;
    module.add_function(wrap_pyfunction!(remaining_work, module)?)?;
    module.add_function(wrap_pyfunction!(remember_patch, module)?)?;
    module.add_function(wrap_pyfunction!(resume_patches, module)?)?;
    module.add_function(wrap_pyfunction!(session_worktree_features, module)?)?;
    trace!("None");
    Ok(())
}

/// Find the feature labels published by the selected terminal.
/// Parameters: review - current review controller.
/// Returns: feature name by checkout path.
#[pyfunction]
fn session_worktree_features<'py>(review: &Object<'py>) -> PyResult<Object<'py>> {
    trace!("review=<controller>");
    let py = review.py();
    let mut selected = None;
    if review.getattr("_push_review")?.is_truthy()? {
        let plan = review.getattr("_session_plan")?;
        if plan.is_truthy()? {
            let name = plan.getattr("tmux_name")?;
            for session in review.call_method0("session_provider")?.try_iter()? {
                let session = session?;
                if name.is_truthy()? && session.getattr("tmux_name")?.eq(&name)? {
                    selected = Some(session);
                    break;
                }
            }
        }
    } else {
        let sessions = review.getattr("sessions")?;
        let index = review.getattr("session_index")?.extract::<isize>()?;
        let range = pyo3::types::PySlice::new(py, index, index.saturating_add(1), 1);
        selected = sessions.get_item(range)?.try_iter()?.next().transpose()?;
    }
    let result = if let Some(session) = selected {
        py.get_type::<PyDict>()
            .call1((session.getattr("worktree_features")?,))?
    } else {
        PyDict::new(py).into_any()
    };
    trace!("features=<{} entries>", result.len()?);
    Ok(result)
}
