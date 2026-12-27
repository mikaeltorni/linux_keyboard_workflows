//! Initialize independent controller subsystems with fresh Python-owned objects.
use keyboard_workflows::trace;
use pyo3::prelude::*;
mod background_job;

/// Reinitialize background job state in dependency order.
/// Parameters: c - notes controller; module - factories and shared constants.
/// Returns: success or the original Python error.
#[pyfunction]
fn init_background_job_state(c: &Bound<PyAny>, module: &Bound<PyAny>) -> PyResult<()> {
    trace!("c=<notes> module=<state>");
    background_job::jobs(c, module)?;
    background_job::worktrees(c, module)?;
    background_job::browse(c)?;
    trace!("result=()");
    Ok(())
}
mod interaction;

/// Reinitialize interaction state in dependency order.
/// Parameters: c - notes controller; module - factories and shared constants.
/// Returns: success or the original Python error.
#[pyfunction]
fn init_interaction_state(c: &Bound<PyAny>, module: &Bound<PyAny>) -> PyResult<()> {
    trace!("c=<notes> module=<state>");
    interaction::providers(c, module)?;
    interaction::editors(c, module)?;
    interaction::dates(c, module)?;
    interaction::calendar(c, module)?;
    interaction::compose(c, module)?;
    interaction::projects(c, module)?;
    interaction::filters(c, module)?;
    interaction::boards(c, module)?;
    interaction::dispatch(c, module)?;
    interaction::selection(c)?;
    interaction::confirmation(c, module)?;
    interaction::push(c, module)?;
    trace!("result=()");
    Ok(())
}
mod clone_transfer;

/// Reinitialize clone transfer state in dependency order.
/// Parameters: c - notes controller; module - factories and shared constants.
/// Returns: success or the original Python error.
#[pyfunction]
fn init_clone_transfer_state(c: &Bound<PyAny>, module: &Bound<PyAny>) -> PyResult<()> {
    trace!("c=<notes> module=<state>");
    clone_transfer::clone(c, module)?;
    clone_transfer::clone_setup(c, module)?;
    clone_transfer::transfer(c, module)?;
    trace!("result=()");
    Ok(())
}
mod agent_catalog;

/// Reinitialize agent catalog state in dependency order.
/// Parameters: c - notes controller; module - factories and shared constants.
/// Returns: success or the original Python error.
#[pyfunction]
fn init_agent_catalog_state(c: &Bound<PyAny>, module: &Bound<PyAny>) -> PyResult<()> {
    trace!("c=<notes> module=<state>");
    agent_catalog::catalog(c, module)?;
    trace!("result=()");
    Ok(())
}

/// Expose controller reset operations to the Python constructor.
/// Parameters: module - keyboard review extension.
/// Returns: success or a Python registration error.
pub(super) fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(init_background_job_state, module)?)?;
    module.add_function(wrap_pyfunction!(init_interaction_state, module)?)?;
    module.add_function(wrap_pyfunction!(init_clone_transfer_state, module)?)?;
    module.add_function(wrap_pyfunction!(init_agent_catalog_state, module)?)?;
    trace!("result=()");
    Ok(())
}
