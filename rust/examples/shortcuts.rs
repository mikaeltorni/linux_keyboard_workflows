//! Test driver for the shortcuts module; it is never installed.
//!
//! Usage: `shortcuts nearest FOLDER` or `shortcuts list`, with a JSON request on stdin.

use keyboard_workflows::shortcuts::{command, listing, load::Source};
use std::path::Path;

/// Load the requested configuration and print one answer.
///
/// Parameters: none; reads the arguments and standard input.
/// Returns: unit, or what is invalid.
fn main() -> Result<(), String> {
    println!("parameters=none");
    let arguments: Vec<String> = std::env::args().skip(1).collect();
    let source: Source = serde_json::from_reader(std::io::stdin()).map_err(|error| error.to_string())?;
    let loaded = source.load()?;
    let answer = match &arguments[..] {
        [name, folder] if name == "nearest" => serde_json::json!(command::nearest(&loaded.bindings, Path::new(folder))),
        [name] if name == "list" => serde_json::json!(listing::format(&loaded.bindings)),
        _ => return Err("unknown command".into()),
    };
    println!("{answer}");
    Ok(())
}
