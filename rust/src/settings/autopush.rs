//! `pa ap`: whether saved notes are pushed to GitHub automatically.

use super::save;
use crate::notes::sync::config;
use crate::notes::text::strip;
use crate::trace;
use std::io::ErrorKind;

/// The setting's name in the notes storage settings.
const KEY: &str = "auto_push";

/// Show or change the setting.
///
/// Parameters: mode - an on or off word, or nothing to show the setting.
/// Returns: exit status, 2 for an unknown word, or why the setting was not saved.
pub fn run(mode: Option<&str>) -> Result<u8, String> {
    trace!("autopush::run: mode={mode:?}");
    let path = config::path();
    let enabled = match mode.map(|word| strip(word).to_lowercase()).as_deref() {
        None => {
            let stored = config::values(&path).remove(KEY).unwrap_or_default();
            println!("{}", describe(stored.to_lowercase() == "true"));
            trace!("autopush::run: result=0");
            return Ok(0);
        }
        Some("on" | "enable" | "true" | "1" | "yes") => true,
        Some("off" | "disable" | "false" | "0" | "no") => false,
        Some(_) => {
            eprintln!("usage: pa ap [on|off|enable|disable|true|false|1|0]");
            trace!("autopush::run: result=2");
            return Ok(2);
        }
    };
    let previous = match std::fs::read_to_string(&path) {
        Ok(text) => text,
        Err(error) if error.kind() == ErrorKind::NotFound => String::new(),
        Err(error) => return Err(format!("cannot read {}: {error}", path.display())),
    };
    save(&path, &with_setting(&previous, enabled))?;
    println!("{}", describe(enabled));
    eprintln!("saved to {}", path.display());
    trace!("autopush::run: result=0");
    Ok(0)
}

/// Set the value and keep every other line.
///
/// Parameters: previous - current settings text; enabled - the new value.
/// Returns: the new settings text.
fn with_setting(previous: &str, enabled: bool) -> String {
    trace!("autopush::with_setting: previous={} bytes enabled={enabled}", previous.len());
    let setting = format!("{KEY}={enabled}");
    let is_setting = |line: &str| {
        !strip(line).starts_with('#')
            && line.split_once('=').is_some_and(|(name, _)| strip(name) == KEY)
    };
    let mut lines: Vec<&str> = previous
        .lines()
        .map(|line| if is_setting(line) { setting.as_str() } else { line })
        .collect();
    if !lines.contains(&setting.as_str()) {
        lines.push(&setting);
    }
    let result = lines.join("\n") + "\n";
    trace!("autopush::with_setting: result={} bytes", result.len());
    result
}

/// Name the state.
///
/// Parameters: enabled - whether pushes are automatic.
/// Returns: the sentence to print.
fn describe(enabled: bool) -> &'static str {
    trace!("autopush::describe: enabled={enabled}");
    let result = match enabled {
        true => "Notes commit autopush is enabled",
        false => "Notes commit autopush is disabled",
    };
    trace!("autopush::describe: result={result}");
    result
}
