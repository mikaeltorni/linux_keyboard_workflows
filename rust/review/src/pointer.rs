//! Scan wheel devices in stable order while keeping evdev handle ownership explicit.
use keyboard_workflows::trace;
use pyo3::exceptions::PyOSError;
use pyo3::prelude::*;
use pyo3::types::PyList;
use std::collections::HashSet;

/// Check for a wheel and avoid feeding forwarded events back into this relay.
/// Parameters: device - opened evdev handle; axes - relative event and wheel constants; own - relay identity check.
/// Returns: true for wheel devices other than our own outputs.
fn eligible(device: &Bound<'_, PyAny>, axes: (i32, i32), own: &Bound<'_, PyAny>) -> PyResult<bool> {
    trace!("eligible: device=<device> axes={axes:?} own=<callback>");
    let capabilities = device.call_method0("capabilities")?;
    let relative = capabilities.call_method1("get", (axes.0, PyList::empty(device.py())))?;
    let result =
        !relative.is_none() && relative.contains(axes.1)? && !own.call1((device,))?.is_truthy()?;
    trace!("eligible: result={result}");
    Ok(result)
}

/// Select wheel devices or cache their paths without keeping handles open.
/// Parameters: py - interpreter; paths - candidate nodes; excluded - already captured devices; axes - relative event and wheel constants; discover - close handles and return paths; open - evdev opener; close - handle cleanup; own - relay identity check; warn - probe diagnostic.
/// Returns: sorted paths for discovery or open devices for capture.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
pub fn wheel_devices<'py>(
    py: Python<'py>,
    mut paths: Vec<String>,
    excluded: HashSet<String>,
    axes: (i32, i32),
    discover: bool,
    open: &Bound<'py, PyAny>,
    close: &Bound<'py, PyAny>,
    own: &Bound<'py, PyAny>,
    warn: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyList>> {
    trace!("wheel_devices: py=<interpreter> paths={paths:?} excluded={excluded:?} axes={axes:?} discover={discover} open=<callback> close=<callback> own=<callback> warn=<callback>");
    paths.sort();
    let result = PyList::empty(py);
    for path in paths {
        if excluded.contains(&path) {
            continue;
        }
        let device = open.call1((&path,))?;
        if device.is_none() {
            continue;
        }
        match eligible(&device, axes, own) {
            Ok(true) if !discover => {
                result.append(device)?;
                continue;
            }
            Ok(selected) => {
                close.call1((device,))?;
                if selected {
                    result.append(path)?;
                }
            }
            Err(error) => {
                close.call1((device,))?;
                if !error.is_instance_of::<PyOSError>(py) {
                    return Err(error);
                }
                warn.call1((path, error.value(py).str()?))?;
            }
        }
    }
    trace!("wheel_devices: result=<{} devices>", result.len());
    Ok(result)
}
