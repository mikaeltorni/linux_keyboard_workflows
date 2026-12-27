//! Match the currently focused terminal before selecting a close action.
use super::{Object, PyList, PyTuple};
use keyboard_workflows::trace;
use pyo3::prelude::*;

/// Select a unique terminal without falling back to project names.
/// Parameters: sessions - live snapshot; name - exact terminal identifier.
/// Returns: zero or one matching sessions.
#[pyfunction]
fn terminal_sessions<'py>(
    sessions: &Object<'py>,
    name: &Object<'py>,
) -> PyResult<Bound<'py, PyList>> {
    trace!("sessions=<private> name=<terminal>");
    let matches = PyList::empty(sessions.py());
    for session in sessions.try_iter()? {
        let session = session?;
        if session.getattr("tmux_name")?.eq(name)? {
            if !matches.is_empty() {
                matches.del_item(0)?;
                break;
            }
            matches.append(session)?;
        }
    }
    trace!("matches={}", matches.len());
    Ok(matches)
}

/// Keep one representative only if the focused note identifies one checkout.
/// Parameters: sessions - live snapshot; notes - focused note identifiers.
/// Returns: the unique checkout session or an empty list.
#[pyfunction]
fn note_sessions<'py>(sessions: &Object<'py>, notes: &Object<'py>) -> PyResult<Bound<'py, PyList>> {
    trace!("sessions=<private> notes=<private>");
    let matches = PyList::empty(sessions.py());
    if notes.len()? == 1 {
        for session in sessions.try_iter()? {
            let session = session?;
            if !notes.contains(session.getattr("note_id")?)? {
                continue;
            }
            if matches.is_empty() {
                matches.append(session)?;
            } else if !matches
                .get_item(0)?
                .getattr("project_path")?
                .eq(session.getattr("project_path")?)?
            {
                matches.del_item(0)?;
                break;
            }
        }
    }
    trace!("matches={}", matches.len());
    Ok(matches)
}

/// Resolve the target for both review and explicit window actions.
/// Parameters: c - controller; facade - title matching API; snapshot - review sessions or None for lazy action lookup; title - raw window title; compact - normalized title; terminal - optional exact name.
/// Returns: selected sessions and focused note identifiers.
#[pyfunction]
fn focused_target<'py>(
    c: &Object<'py>,
    facade: &Object<'py>,
    snapshot: &Object<'py>,
    title: &Object<'py>,
    compact: &Object<'py>,
    terminal: &Object<'py>,
) -> PyResult<(Object<'py>, Object<'py>)> {
    trace!("c=<controller> facade=<module> snapshot=<private> title=<private> compact=<private> terminal=<private>");
    let exact = terminal.is_truthy()?;
    let notes = if exact {
        PyList::empty(c.py()).into_any()
    } else {
        c.call_method1("_note_ids_for_title", (compact,))?
    };
    let sessions = if snapshot.is_none() && !exact && !notes.is_truthy()? {
        PyList::empty(c.py()).into_any()
    } else {
        let live = if snapshot.is_none() {
            c.call_method0("session_provider")?
                .try_iter()?
                .collect::<PyResult<Vec<_>>>()?
                .into_pyobject(c.py())?
                .into_any()
        } else {
            snapshot.clone()
        };
        if exact {
            let matches = terminal_sessions(&live, terminal)?;
            for session in matches.iter() {
                let id = session.getattr("note_id")?;
                if id.is_truthy()? {
                    notes.call_method1("append", (id,))?;
                }
            }
            matches.into_any()
        } else if notes.is_truthy()? {
            note_sessions(&live, &notes)?.into_any()
        } else {
            facade.call_method1("match_sessions_for_title", (live, title))?
        }
    };
    trace!("sessions=<private> notes=<private>");
    Ok((sessions, notes))
}

/// Check whether the focused sessions require a stack review before closing.
/// Parameters: facade - stack policy; sessions - resolved terminals; vibe - all terminals have confirmation-only mode.
/// Returns: whether review is mandatory.
fn requires_review(facade: &Object, sessions: &Object, vibe: bool) -> PyResult<bool> {
    trace!("facade=<module> sessions=<private> vibe={vibe}");
    let mut required = false;
    for session in sessions.try_iter()? {
        let session = session?;
        let roots = session.getattr("review_worktrees")?;
        let recovered = vibe
            && sessions.len()? == 1
            && roots.eq(PyTuple::empty(sessions.py()))?
            && session.getattr("note_id")?.is_truthy()?;
        if (!roots.is_none() && !recovered)
            || facade
                .call_method1("_session_requires_stack_review", (session,))?
                .is_truthy()?
        {
            required = true;
            break;
        }
    }
    trace!("result={required}");
    Ok(required)
}

/// Choose stack review, confirmation or a normal scoped review.
/// Parameters: facade - session classifiers; sessions - matched terminals; names - project names; notes - linked identifiers; compact - normalized window title.
/// Returns: routing mode and classified session groups for presentation.
#[pyfunction]
fn focused_mode<'py>(
    facade: &Object<'py>,
    sessions: &Object<'py>,
    names: &Object<'py>,
    notes: &Object<'py>,
    compact: &Object<'py>,
) -> PyResult<(&'static str, Object<'py>, Object<'py>)> {
    trace!("facade=<module> sessions=<private> names=<private> notes=<private> compact=<private>");
    let groups = facade.call_method1("_classify_vibe", (sessions, names))?;
    let vibe = groups.get_item(0)?;
    let normal = groups.get_item(1)?;
    let mut confirm = vibe.is_truthy()? && !normal.is_truthy()?;
    let mode = if requires_review(facade, sessions, confirm)? {
        "required"
    } else {
        if !sessions.is_truthy()? && notes.len()? == 1 {
            let folded = compact.call_method0("casefold")?;
            for key in names.try_iter()? {
                let key = key?;
                if key.is_truthy()? && folded.contains(key)? {
                    confirm = true;
                    break;
                }
            }
        }
        if confirm {
            "confirm"
        } else {
            "review"
        }
    };
    trace!("mode={mode} vibe=<private> normal=<private>");
    Ok((mode, vibe, normal))
}

/// Export focused review selectors.
/// Parameters: module - Python extension.
/// Returns: None.
pub(super) fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(terminal_sessions, module)?)?;
    module.add_function(wrap_pyfunction!(note_sessions, module)?)?;
    module.add_function(wrap_pyfunction!(focused_target, module)?)?;
    module.add_function(wrap_pyfunction!(focused_mode, module)?)?;
    trace!("result=()");
    Ok(())
}
