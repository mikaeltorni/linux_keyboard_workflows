//! Select and order physical keyboard handles without grabbing pointer-first hybrids.
use keyboard_workflows::trace;
use pyo3::exceptions::PyOSError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList};
use std::collections::HashSet;

/// Probe a single device using the topology monitor's keyboard classification.
/// Parameters: finder - evdev adapter; device - open handle; own - relay check; virtual_node - uinput check.
/// Returns: supported keys and motion status, or no match for an excluded node.
fn probe<'py>(
    finder: &Bound<'py, PyAny>,
    device: &Bound<'py, PyAny>,
    own: &Bound<'py, PyAny>,
    virtual_node: &Bound<'py, PyAny>,
) -> PyResult<Option<(Bound<'py, PyAny>, bool)>> {
    trace!("probe: finder=<adapter> device=<handle> own=<callback> virtual_node=<callback>");
    let keys = finder.call_method1("_get_device_keycodes", (device,))?;
    let result = if own.call1((device,))?.is_truthy()?
        || virtual_node.call1((device,))?.is_truthy()?
        || !finder
            .call_method1("_is_keyboard_caps", (&keys,))?
            .is_truthy()?
    {
        None
    } else {
        Some((
            keys,
            finder
                .call_method1("_has_pointer_motion", (device,))?
                .is_truthy()?,
        ))
    };
    trace!("probe: result={result:?}");
    Ok(result)
}

/// Scan devices in path order and keep hybrid nodes only when necessary.
/// Parameters: py - interpreter; finder - evdev adapter; paths - input nodes; candidate - record factory; own - relay check; virtual_node - uinput check.
/// Returns: open keyboard candidates, possibly empty.
#[pyfunction]
pub fn keyboard_candidates<'py>(
    py: Python<'py>,
    finder: &Bound<'py, PyAny>,
    mut paths: Vec<String>,
    candidate: &Bound<'py, PyAny>,
    own: &Bound<'py, PyAny>,
    virtual_node: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyList>> {
    trace!("keyboard_candidates: py=<interpreter> finder=<adapter> paths={paths:?} candidate=<factory> own=<callback> virtual_node=<callback>");
    paths.sort();
    let regular = PyList::empty(py);
    let hybrids = PyList::empty(py);
    let logger = finder.getattr("logger")?;
    for path in paths {
        let device = finder.call_method1("_open_device", (&path,))?;
        if device.is_none() {
            continue;
        }
        match probe(finder, &device, own, virtual_node) {
            Ok(Some((keys, motion))) => {
                let target = if motion { &hybrids } else { &regular };
                target.append(candidate.call1((device, keys))?)?;
            }
            Ok(None) => {
                finder.call_method1("_close_device", (device,))?;
            }
            Err(error) => {
                finder.call_method1("_close_device", (device,))?;
                if !error.is_instance_of::<PyOSError>(py) {
                    return Err(error);
                }
                let data = PyDict::new(py);
                data.set_item("path", path)?;
                data.set_item("error", error.value(py).str()?)?;
                logger.call_method(
                    "warn",
                    ("keyboard_finder.py_capability_probe_failed",),
                    Some(&data),
                )?;
            }
        }
    }
    let result = if regular.is_empty() && !hybrids.is_empty() {
        let data = PyDict::new(py);
        let paths = PyList::empty(py);
        for item in hybrids.iter() {
            paths.append(item.getattr("device")?.getattr("path")?)?;
        }
        data.set_item("devices", paths)?;
        logger.call_method(
            "warn",
            ("keyboard_finder.py_pointer_hybrid_fallback",),
            Some(&data),
        )?;
        hybrids
    } else {
        for item in hybrids.iter() {
            let device = item.getattr("device")?;
            finder.call_method1("_close_device", (&device,))?;
            let data = PyDict::new(py);
            data.set_item("path", device.getattr("path")?)?;
            data.set_item("name", device.getattr("name")?)?;
            logger.call_method(
                "info",
                ("keyboard_finder.py_pointer_hybrid_skipped",),
                Some(&data),
            )?;
        }
        regular
    };
    trace!("keyboard_candidates: result=<{} devices>", result.len());
    Ok(result)
}

/// Rank candidates stably so equal scores retain device discovery order.
/// Parameters: py - interpreter; candidates - detected keyboards; score - hardware scorer; ranked - record factory.
/// Returns: all ranked keyboard records.
#[pyfunction]
pub fn rank_keyboards<'py>(
    py: Python<'py>,
    candidates: &Bound<'py, PyList>,
    score: &Bound<'py, PyAny>,
    ranked: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyList>> {
    trace!("rank_keyboards: py=<interpreter> candidates=<{} devices> score=<callback> ranked=<factory>", candidates.len());
    let mut records = Vec::new();
    for item in candidates.iter() {
        let device = item.getattr("device")?;
        let keys = item.getattr("keycodes")?;
        let value: i64 = score.call1((&device, &keys))?.extract()?;
        records.push((
            std::cmp::Reverse(value),
            ranked.call1((value, device, keys))?,
        ));
    }
    records.sort_by_key(|item| item.0);
    let result = PyList::new(py, records.into_iter().map(|(_, record)| record))?;
    trace!("rank_keyboards: result=<{} devices>", result.len());
    Ok(result)
}

/// Move preferred keyboards ahead of other devices without dropping any.
/// Parameters: py - interpreter; ranked - scored devices; preferred - desired key codes.
/// Returns: stable partition of ranked devices.
#[pyfunction]
pub fn prefer_keyboards<'py>(
    py: Python<'py>,
    ranked: &Bound<'py, PyList>,
    preferred: Vec<i32>,
) -> PyResult<Bound<'py, PyList>> {
    trace!(
        "prefer_keyboards: py=<interpreter> ranked=<{} devices> preferred={preferred:?}",
        ranked.len()
    );
    let wanted: HashSet<_> = preferred.into_iter().collect();
    let result = PyList::empty(py);
    let mut rest = Vec::new();
    for item in ranked.iter() {
        let keys: Vec<i32> = item.getattr("keycodes")?.extract()?;
        if keys.iter().any(|key| wanted.contains(key)) {
            result.append(item)?;
        } else {
            rest.push(item);
        }
    }
    for item in rest {
        result.append(item)?;
    }
    trace!("prefer_keyboards: result=<{} devices>", result.len());
    Ok(result)
}
