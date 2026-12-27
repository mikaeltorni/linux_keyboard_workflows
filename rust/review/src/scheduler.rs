//! Shared timing and identity rules for note launches and continuations.
use keyboard_workflows::trace;
use pyo3::{prelude::*, types::IntoPyDict};

type Object<'py> = Bound<'py, PyAny>;
type Timing<'py> = (Object<'py>, Object<'py>, Object<'py>, Object<'py>);

/// Accept configured agents and OpenRouter's server-selected model.
/// Parameters: entry - selected note.
/// Returns: whether the note can launch an agent.
#[pyfunction]
fn launchable(entry: &Object) -> PyResult<bool> {
    trace!("entry=<private>");
    let harness = entry.getattr("agent_harness")?;
    let result =
        harness.is_truthy()? && (harness.eq("oa")? || entry.getattr("agent_model")?.is_truthy()?);
    trace!("result={result}");
    Ok(result)
}

/// Resolve the provider and schedule the first whole minute after reset.
/// Parameters: controller - notes controller; entry - selected note; now - current UTC time; delta - timedelta constructor.
/// Returns: account, reset, fire time and positive duration, or None without a reset.
#[pyfunction]
fn reset_timing<'py>(
    controller: &Object<'py>,
    entry: &Object<'py>,
    now: &Object<'py>,
    delta: &Object<'py>,
) -> PyResult<Option<Timing<'py>>> {
    trace!("controller=<notes> entry=<private> now={now} delta={delta}");
    let py = entry.py();
    let harness = entry.getattr("agent_harness")?;
    let account = if harness.eq("ca")? {
        controller.call_method1("_effective_codex_instance", (entry,))?
    } else {
        py.None().into_bound(py)
    };
    let args = [("codex_instance", &account)].into_py_dict(py)?;
    let reset = controller.getattr("_reset_schedule")?.call_method(
        "next_reset_for",
        (harness, now),
        Some(&args),
    )?;
    if reset.is_none() {
        trace!("result=None");
        return Ok(None);
    }
    let floor = [("second", 0), ("microsecond", 0)].into_py_dict(py)?;
    let minute = delta.call1((0, 60))?;
    let fire = reset
        .call_method("replace", (), Some(&floor))?
        .add(&minute)?;
    let elapsed = fire.sub(now)?;
    let delay = if elapsed.le(delta.call0()?)? {
        minute
    } else {
        elapsed
    };
    trace!("result=(<account>,{reset},{fire},{delay})");
    Ok(Some((account, reset, fire, delay)))
}

/// Snapshot elapsed timers before the scheduler starts moving rows.
/// Parameters: store - note collection; now - UTC scheduler instant.
/// Returns: due notes and their scheduled timestamps in store order.
#[pyfunction]
fn due_notes<'py>(
    store: &Object<'py>,
    now: &Object<'py>,
) -> PyResult<Vec<(Object<'py>, Object<'py>)>> {
    trace!("store=<notes> now={now}");
    let mut due = Vec::new();
    for row in store.call_method0("read_entries_sorted")?.try_iter()? {
        let entry = row?;
        let instant = entry.call_method0("schedule_due_at")?;
        if !instant.is_none() && instant.le(now)? {
            due.push((entry, instant));
        }
    }
    trace!("result=<{} private notes>", due.len());
    Ok(due)
}

/// Resolve a row again after earlier timers may have moved or removed notes.
/// Parameters: store - current collection; entry - note from the due snapshot.
/// Returns: current index or None for a missing note.
#[pyfunction]
fn scheduled_index(store: &Object, entry: &Object) -> PyResult<Option<usize>> {
    trace!("store=<notes> entry=<private>");
    let id = entry.getattr("id")?;
    for (index, row) in store
        .call_method0("read_entries_sorted")?
        .try_iter()?
        .enumerate()
    {
        if row?.getattr("id")?.eq(&id)? {
            trace!("result=Some({index})");
            return Ok(Some(index));
        }
    }
    trace!("result=None");
    Ok(None)
}

/// Register schedule operations on the service extension.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(launchable, module)?)?;
    module.add_function(wrap_pyfunction!(reset_timing, module)?)?;
    module.add_function(wrap_pyfunction!(due_notes, module)?)?;
    module.add_function(wrap_pyfunction!(scheduled_index, module)?)?;
    trace!("result=()");
    Ok(())
}
