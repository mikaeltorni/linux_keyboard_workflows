//! Test driver for the notes document; it is never installed.
//!
//! Usage: `notes_document COMMAND PATH [ARGUMENT]`, one JSON reply on stdout.

use keyboard_workflows::notes::{instant, lock, merge, migrate, paths, registry::Registry, store::Store, title};
use keyboard_workflows::similar::words;
use serde_json::{json, Value};
use std::path::{Path, PathBuf};

/// Run one driver command.
///
/// Parameters: none; reads the process arguments.
/// Returns: unit; failures are part of the JSON reply.
fn main() {
    let arguments: Vec<String> = std::env::args().skip(1).collect();
    let argument = arguments.get(2).map(String::as_str).unwrap_or_default();
    let reply = match run(&arguments[0], Path::new(&arguments[1]), argument) {
        Ok(value) => json!({ "ok": value }),
        Err(error) => json!({ "error": error }),
    };
    println!("{reply}");
}

/// Execute one command.
///
/// Parameters: command - what to do; path - document or input file; argument - command detail.
/// Returns: the reply value, or the failure text.
fn run(command: &str, path: &Path, argument: &str) -> Result<Value, String> {
    let legacy = |name: &str| Some(path.with_file_name(name)).filter(|path| path.is_file());
    let store = Store {
        path: PathBuf::from(path),
        legacy_current: legacy("notes.txt"),
        legacy_used: legacy("used_notes.txt"),
        registry: Registry::discover(None),
    };
    match command {
        "read" => store.read().map(|document| Value::Object(document.fields)),
        "rewrite" => store.update(|_| Ok(Value::Null)),
        // Append this many notes, each in its own locked update.
        "append" => {
            let count: usize = argument.parse().map_err(|_| "bad count")?;
            for index in 0..count {
                let note = migrate::new_note(&format!("rust {index}"), instant::now())?;
                store.update(|document| {
                    let notes = document.fields["current_notes"].as_array_mut();
                    notes.ok_or("not a list")?.push(note);
                    Ok(())
                })?;
            }
            Ok(json!(count))
        }
        // Replace the project rows, as the project menu does.
        "projects" => {
            let rows: Value = serde_json::from_str(argument).map_err(|error| error.to_string())?;
            store.update(|document| {
                document.fields.insert("projects".into(), rows);
                Ok(Value::Null)
            })
        }
        // Hold the lock until the test closes standard input.
        "hold" => {
            let _held = lock::document(path)?;
            println!("held");
            std::io::stdin().read_line(&mut String::new()).map_err(|error| error.to_string())?;
            Ok(Value::Null)
        }
        // Parse a JSON list of timestamps into UTC and offset microseconds.
        "instants" => {
            let raw = std::fs::read(path).map_err(|error| error.to_string())?;
            let values: Vec<String> =
                serde_json::from_slice(&raw).map_err(|error| error.to_string())?;
            let parse = |value: &String| {
                instant::parse(value).ok().map(|moment| [moment.utc, moment.offset])
            };
            Ok(json!(values.iter().map(parse).collect::<Vec<_>>()))
        }
        // Merge the second file into the first in memory and show the outcome.
        "merge" => {
            let load = |path: &Path| -> Result<serde_json::Map<String, Value>, String> {
                let raw = std::fs::read(path).map_err(|error| error.to_string())?;
                serde_json::from_slice(&raw).map_err(|error| error.to_string())
            };
            let mut target = load(path)?;
            let changed = merge::documents(&mut target, &load(Path::new(argument))?);
            Ok(json!([changed, target]))
        }
        // Normalize a JSON list of texts and list their words.
        "words" => {
            let raw = std::fs::read(path).map_err(|error| error.to_string())?;
            let texts: Vec<String> = serde_json::from_slice(&raw).map_err(|error| error.to_string())?;
            let reply = |text: &String| {
                let normalized = words::normalize(text);
                json!([normalized, words::tokens(&normalized)])
            };
            Ok(texts.iter().map(reply).collect())
        }
        // Split a JSON list of window titles.
        "titles" => {
            let raw = std::fs::read(path).map_err(|error| error.to_string())?;
            let texts: Vec<String> = serde_json::from_slice(&raw).map_err(|error| error.to_string())?;
            let reply = |text: &String| {
                let parts = title::split(text).map(|title| json!([title.summary, title.worktree]));
                json!([title::is_agent(text), parts])
            };
            Ok(texts.iter().map(reply).collect())
        }
        "resolve" => Ok(json!(paths::physical(path)?.to_string_lossy())),
        _ => Err(format!("unknown command {command}")),
    }
}
