//! Rank keyboards and resolve the section hotkey against their actual layout.
use keyboard_workflows::trace;
use pyo3::prelude::*;
use pyo3::types::PyDict;
use std::collections::HashSet;

/// Rank devices by port, model, input capabilities and virtual-device markers.
/// Parameters: name - device label; path - port; vendor - vendor ID; product - model ID; count - available keys.
/// Returns: preference score, higher for physical keyboards.
#[pyfunction]
pub fn device_score(name: &str, path: &str, vendor: i32, product: i32, count: usize) -> i32 {
    trace!(
        "device_score: name=<device> path=<port> vendor={vendor} product={product} count={count}"
    );
    let name = name.to_lowercase();
    let matches = |words: &[&str]| words.iter().any(|word| name.contains(word));
    let score = 2 * i32::from(!path.is_empty())
        + 4 * i32::from(path.ends_with("/input0"))
        + 3 * i32::from(matches(&["keyboard", "kbd", "at translated"]))
        - i32::from(matches(&["system control", "consumer control"]))
        - 5 * i32::from(matches(&["virtual", "uinput"]))
        - 3 * i32::from((vendor, product) == (1, 1))
        + i32::from(count > 70);
    trace!("device_score: result={score}");
    score
}

/// Retain unknown keys and keys whose plain or shifted character is a trigger.
/// Parameters: code - evdev code; triggers - section characters; translator - active layout.
/// Returns: whether the layout permits the key.
fn permits(
    code: i32,
    triggers: &[String],
    translator: Option<&Bound<'_, PyAny>>,
) -> PyResult<bool> {
    trace!("permits: code={code} triggers=<layout> translator=<layout>");
    let mut known = false;
    let mut matched = false;
    if let Some(layout) = translator {
        for method in ["keycode_to_char", "keycode_to_shifted_char"] {
            if let Ok(value) = layout.call_method1(method, (code,))?.extract::<String>() {
                known = true;
                matched |= triggers.contains(&value);
            }
        }
    }
    let result = !known || matched;
    trace!("permits: result={result}");
    Ok(result)
}

/// Check fallback codes or look for section keys in a device's key names.
/// Parameters: codes - ordered keys; triggers - section characters; translator - optional layout; names - optional device name table.
/// Returns: layout-compatible codes in source order.
#[pyfunction]
#[pyo3(signature=(codes, triggers, translator, names=None))]
pub fn section_keys(
    codes: Vec<i32>,
    triggers: Vec<String>,
    translator: Option<&Bound<'_, PyAny>>,
    names: Option<&Bound<'_, PyDict>>,
) -> PyResult<Vec<i32>> {
    trace!("section_keys: codes={codes:?} triggers=<layout> translator=<layout> names=<device>");
    let mut result = Vec::new();
    for code in codes {
        if let Some(table) = names {
            let Some(name) = table.get_item(code)? else {
                continue;
            };
            let mut found = false;
            for keyword in ["GRAVE", "102ND", "BACKSLASH", "TILDE", "SECTION"] {
                if name.contains(keyword)? {
                    found = true;
                    break;
                }
            }
            if !found {
                continue;
            }
        }
        if permits(code, &triggers, translator)? {
            result.push(code);
        }
    }
    trace!("section_keys: result={result:?}");
    Ok(result)
}

/// Look up each configured section character in the layout.
/// Parameters: characters - section symbols; translator - optional layout.
/// Returns: key codes for the symbols with assigned strokes.
#[pyfunction]
#[pyo3(signature=(characters, translator))]
pub fn section_strokes(
    characters: Vec<String>,
    translator: Option<&Bound<'_, PyAny>>,
) -> PyResult<Vec<i32>> {
    trace!("section_strokes: characters=<layout> translator=<layout>");
    let mut result = Vec::new();
    if let Some(layout) = translator {
        for character in characters {
            let stroke = layout.call_method1("char_to_keycode", (character,))?;
            if stroke.is_truthy()? {
                result.push(stroke.get_item(0)?.extract()?);
            }
        }
    }
    trace!("section_strokes: result={result:?}");
    Ok(result)
}

/// Merge candidate sources in priority order, preferring supported keys when available.
/// Parameters: groups - key lists by priority; available - device key codes.
/// Returns: unique ordered codes, keeping all candidates if none are advertised.
#[pyfunction]
#[pyo3(signature=(groups, available=None))]
pub fn merge_keys(groups: Vec<Vec<i32>>, available: Option<HashSet<i32>>) -> Vec<i32> {
    trace!("merge_keys: groups={groups:?} available={available:?}");
    let mut seen = HashSet::new();
    let mut result: Vec<_> = groups
        .into_iter()
        .flatten()
        .filter(|code| seen.insert(*code))
        .collect();
    if let Some(keys) = available {
        if !seen.is_disjoint(&keys) {
            result.retain(|code| keys.contains(code));
        }
    }
    trace!("merge_keys: result={result:?}");
    result
}
