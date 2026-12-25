//! `pa dupecheck_interval`: seconds between duplicate checks while a note is typed.
//!
//! `src/notes/dupecheck_settings.py` reads the same file for the compose editor.

use super::save;
use crate::notes::{file, paths};
use crate::trace;
use serde_json::{json, Value};
use std::path::{Path, PathBuf};

/// Seconds used until a value is saved.
const DEFAULT: f64 = 10.0;
/// Shorter waits would repeat the check on nearly every key.
const MINIMUM: f64 = 0.5;
/// Longer waits would leave the list out of date.
const MAXIMUM: f64 = 600.0;
/// The setting's name in the file.
const KEY: &str = "interval_seconds";

/// Show or change the wait.
///
/// Parameters: seconds - the new wait, or nothing to show the current one.
/// Returns: exit status 0, or why the setting was not saved.
pub fn run(seconds: Option<f64>) -> Result<u8, String> {
    trace!("interval::run: seconds={seconds:?}");
    let path = settings_path();
    let Some(seconds) = seconds else {
        println!("{}", short(stored(&path)));
        trace!("interval::run: result=0");
        return Ok(0);
    };
    let accepted = clamp(seconds);
    let text = serde_json::to_string_pretty(&json!({ KEY: accepted }))
        .map_err(|error| format!("cannot save {}: {error}", path.display()))?;
    save(&path, &(text + "\n"))?;
    println!("{}", short(accepted));
    if accepted != seconds {
        eprintln!("clamped to {}-{}s", short(MINIMUM), short(MAXIMUM));
    }
    eprintln!("saved to {}", path.display());
    trace!("interval::run: result=0");
    Ok(0)
}

/// Locate the settings file.
///
/// Parameters: none.
/// Returns: its path.
fn settings_path() -> PathBuf {
    trace!("interval::settings_path: parameters=none");
    let folder = |name: &str| std::env::var_os(name).filter(|value| !value.is_empty());
    let result = folder("KBW_CONFIG_DIR")
        .map(PathBuf::from)
        .unwrap_or_else(|| {
            folder("XDG_CONFIG_HOME")
                .map(PathBuf::from)
                .unwrap_or_else(|| paths::expand_user(Path::new("~/.config")))
                .join("phrase-automation")
        })
        .join("dupecheck.json");
    trace!("interval::settings_path: result={}", result.display());
    result
}

/// Read the saved wait.
///
/// Parameters: path - settings file.
/// Returns: the wait, or the default when none is usable.
fn stored(path: &Path) -> f64 {
    trace!("interval::stored: path={}", path.display());
    let value = file::read(path).ok().flatten().and_then(|document| match &document[KEY] {
        Value::String(text) => text.trim().parse().ok(),
        number => number.as_f64(),
    });
    let result = value.map_or(DEFAULT, clamp);
    trace!("interval::stored: result={result}");
    result
}

/// Bring a wait into the accepted range.
///
/// Parameters: seconds - any number, including infinities and NaN.
/// Returns: the nearest accepted wait; NaN gives the longest.
fn clamp(seconds: f64) -> f64 {
    trace!("interval::clamp: seconds={seconds}");
    let result = MAXIMUM.min(seconds).max(MINIMUM);
    trace!("interval::clamp: result={result}");
    result
}

/// Write a wait with at most six digits and no trailing zeros.
///
/// Parameters: seconds - an accepted wait.
/// Returns: the text.
fn short(seconds: f64) -> String {
    trace!("interval::short: seconds={seconds}");
    let whole_digits = if seconds < 1.0 { 0 } else { seconds.log10() as usize + 1 };
    let rounded = format!("{seconds:.*}", 6 - whole_digits);
    let result = rounded.trim_end_matches('0').trim_end_matches('.').to_owned();
    trace!("interval::short: result={result}");
    result
}
