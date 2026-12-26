//! Clipboard operations exposed to the interceptor, with injectable utility
//! callbacks for the public strategy builders.
mod manager;
use keyboard_workflows::{clipboard, trace};
use pyo3::prelude::*;
use pyo3::types::PyList;

/// Detect a kitty session without sending escape sequences to a detached service.
/// Parameters: none.
/// Returns: true when the kitty strategies are appropriate.
#[pyfunction]
fn in_kitty_terminal() -> bool {
    trace!("in_kitty_terminal: parameters=none");
    let result = clipboard::in_kitty_terminal();
    trace!("in_kitty_terminal: result={result}");
    result
}

/// Execute a reader with the interpreter unlocked.
/// Parameters: py - interpreter; command - executable and arguments.
/// Returns: text on success or None if unavailable.
#[pyfunction]
fn read_command(py: Python<'_>, command: Vec<String>) -> Option<String> {
    trace!("read_command: py=<interpreter> command=<redacted>");
    let result = py.allow_threads(|| clipboard::execute(&command, None));
    trace!(
        "read_command: result=<redacted> success={}",
        result.is_some()
    );
    result
}

/// Execute a writer with the interpreter unlocked.
/// Parameters: py - interpreter; command - executable and arguments; text - payload.
/// Returns: true if the writer succeeded.
#[pyfunction]
fn write_command(py: Python<'_>, command: Vec<String>, text: &str) -> bool {
    trace!("write_command: py=<interpreter> command=<redacted> text=<redacted>");
    let result = py
        .allow_threads(|| clipboard::execute(&command, Some(text)))
        .is_some();
    trace!("write_command: result={result}");
    result
}

/// Run the selected environment or desktop fallback.
/// Parameters: py - interpreter; name - provider; text - payload, absent for a read.
/// Returns: reader text or writer success.
#[pyfunction]
#[pyo3(signature=(name,text=None))]
fn local_clipboard<'py>(
    py: Python<'py>,
    name: &str,
    text: Option<&str>,
) -> PyResult<Bound<'py, PyAny>> {
    trace!("local_clipboard: py=<interpreter> name={name} text=<redacted>");
    let reply = py.allow_threads(|| clipboard::local(name, text));
    let result = if text.is_some() {
        reply.is_some().into_pyobject(py)?.to_owned().into_any()
    } else {
        reply.into_pyobject(py)?
    };
    trace!("local_clipboard: result=<redacted>");
    Ok(result)
}

/// Bind a strategy constructor to the native provider list and a command callback.
/// Parameters: py - interpreter; group - platform or all; strategy - record type;
/// local - native fallback; command - command executor; text - optional write payload.
/// Returns: ordered list of named attempts whose callbacks run only when tried.
#[pyfunction]
#[pyo3(signature=(group,strategy,local,command=None,text=None))]
fn clipboard_strategies<'py>(
    py: Python<'py>,
    group: &str,
    strategy: &Bound<'py, PyAny>,
    local: &Bound<'py, PyAny>,
    command: Option<&Bound<'py, PyAny>>,
    text: Option<&Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, PyList>> {
    trace!("clipboard_strategies: py=<interpreter> group={group} strategy=<type> local=<callback> command=<callback> text=<redacted>");
    let partial = py.import("functools")?.getattr("partial")?;
    let result = PyList::empty(py);
    for item in clipboard::strategies(text.is_some())
        .into_iter()
        .filter(|s| group == "all" || s.group == group)
    {
        let callback = if item.command.is_empty() {
            partial.call1((local, item.name, text))?
        } else if let Some(text) = text {
            partial.call1((command, item.command, text))?
        } else {
            partial.call1((command, item.command))?
        };
        result.append(strategy.call1((item.name, callback))?)?;
    }
    trace!(
        "clipboard_strategies: result=<redacted callbacks> count={}",
        result.len()
    );
    Ok(result)
}

/// Register clipboard types with the existing service extension.
/// Parameters: module - Python service extension.
/// Returns: success or the registration error.
pub(super) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    trace!("register: module=<extension>");
    module.add_class::<manager::Clipboard>()?;
    module.add_function(wrap_pyfunction!(in_kitty_terminal, module)?)?;
    module.add_function(wrap_pyfunction!(read_command, module)?)?;
    module.add_function(wrap_pyfunction!(write_command, module)?)?;
    module.add_function(wrap_pyfunction!(local_clipboard, module)?)?;
    module.add_function(wrap_pyfunction!(clipboard_strategies, module)?)?;
    trace!("register: result=()");
    Ok(())
}
