//! Asks each agent program which models it can run now.

use crate::command;
use crate::trace;
use serde::Serialize;
use serde_json::Value;
use std::path::Path;
use std::time::Duration;

/// Where OpenRouter lists its models.
const OPENROUTER: &str = "https://openrouter.ai/api/v1/models";
/// Words that start a heading in the LM Studio list.
const HEADINGS: [&str; 3] = ["model", "embedding", "name"];

/// One model that a program offers.
#[derive(Debug, PartialEq, Serialize)]
pub struct Model {
    id: String,
    label: String,
    /// Whether the model accepts a reasoning setting.
    reasoning: bool,
}

/// Describe a model that has no name of its own.
///
/// Parameters: id - model; reasoning - whether it accepts a reasoning setting.
/// Returns: the model, labelled with its id.
fn plain(id: &str, reasoning: bool) -> Model {
    trace!("models::plain: id={id} reasoning={reasoning}");
    let result = Model { id: id.to_owned(), label: id.to_owned(), reasoning };
    trace!("models::plain: result={result:?}");
    result
}

/// Read the output of `opencode models`, which has one `provider/model` per line.
///
/// Parameters: text - the output.
/// Returns: the models.
fn opencode(text: &str) -> Vec<Model> {
    trace!("models::opencode: length={}", text.len());
    let names = text.lines().map(str::trim);
    let result: Vec<Model> = names
        .filter(|name| name.contains('/') && !name.contains(char::is_whitespace))
        .map(|name| plain(name, true))
        .collect();
    trace!("models::opencode: result={}", result.len());
    result
}

/// Read the output of `lms ls`, a table whose first column is the model.
///
/// Parameters: text - the output.
/// Returns: the models.
fn lmstudio(text: &str) -> Vec<Model> {
    trace!("models::lmstudio: length={}", text.len());
    let valid = |name: &str| {
        !name.is_empty()
            && name.chars().all(|letter| letter.is_ascii_alphanumeric() || "_.:-".contains(letter))
            && !HEADINGS.contains(&name.to_ascii_lowercase().as_str())
    };
    let first = text.lines().filter_map(|line| line.trim_start().split_once(char::is_whitespace));
    let result: Vec<Model> = first.filter(|(name, _)| valid(name)).map(|(name, _)| plain(name, false)).collect();
    trace!("models::lmstudio: result={}", result.len());
    result
}

/// Read the model that each Cline provider is set to.
///
/// Parameters: settings - Cline's `providers.json`.
/// Returns: the models as `provider/model`, each once.
fn cline(settings: &Value) -> Vec<Model> {
    trace!("models::cline: object={}", settings.is_object());
    let mut result: Vec<Model> = Vec::new();
    for (provider, options) in settings.as_object().into_iter().flatten() {
        let Some(id) = options.get("model").and_then(Value::as_str).map(str::trim).filter(|id| !id.is_empty()) else {
            continue;
        };
        let id = if id.contains('/') { id.to_owned() } else { format!("{provider}/{id}") };
        if result.iter().all(|known| known.id != id) {
            result.push(plain(&id, true));
        }
    }
    trace!("models::cline: result={}", result.len());
    result
}

/// Read OpenRouter's list.
///
/// Parameters: reply - its JSON answer.
/// Returns: the models.
fn openrouter(reply: &Value) -> Vec<Model> {
    trace!("models::openrouter: object={}", reply.is_object());
    let rows = reply.get("data").and_then(Value::as_array).into_iter().flatten();
    let result: Vec<Model> = rows
        .filter_map(|row| {
            let id = row.get("id")?.as_str().filter(|id| !id.trim().is_empty())?;
            let options = row.get("supported_parameters").and_then(Value::as_array);
            let reasoning = options.is_some_and(|options| options.iter().any(|option| option == "reasoning"));
            let name = row.get("name").and_then(Value::as_str).filter(|name| !name.is_empty());
            Some(Model { label: name.unwrap_or(id).to_owned(), ..plain(id, reasoning) })
        })
        .collect();
    trace!("models::openrouter: result={}", result.len());
    result
}

/// List the models that a launcher's program offers. This can wait for a program or the network.
///
/// Parameters: harness - launcher; home - folder with the user's settings.
/// Returns: the models, or none when the program or network is missing.
pub fn discover(harness: &str, home: &Path) -> Vec<Model> {
    trace!("models::discover: harness={harness} home={}", home.display());
    let output = |program: &str, arguments: &[&str]| {
        let bytes = command::run(program, Path::new("."), arguments, Duration::from_secs(15)).unwrap_or_default();
        String::from_utf8_lossy(&bytes).into_owned()
    };
    let result = match harness {
        "oca" => opencode(&output("opencode", &["models"])),
        "qa" => lmstudio(&output("lms", &["ls"])),
        "cla" => {
            let text = std::fs::read(home.join(".cline/data/settings/providers.json")).unwrap_or_default();
            cline(&serde_json::from_slice(&text).unwrap_or_default())
        }
        "oa" => {
            let options = ["--proto", "=https", "-fsSL", "--max-time", "10", "-A", "phrase-automation", OPENROUTER];
            openrouter(&serde_json::from_str(&output("curl", &options)).unwrap_or_default())
        }
        _ => Vec::new(),
    };
    trace!("models::discover: result={}", result.len());
    result
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    /// Every source keeps real models and drops headings and broken rows.
    ///
    /// Parameters: None.
    /// Returns: None.
    #[test]
    fn reads_each_source() {
        trace!("reads_each_source: parameters=none");
        assert_eq!(opencode("a/b\n  c/d \nnot a/model\nplain\n"), [plain("a/b", true), plain("c/d", true)]);
        let table = "LLMs (2)\nMODEL  SIZE\n qwen3:8b  5 GB\nowner/name  1 GB\nalone\n";
        assert_eq!(lmstudio(table), [plain("LLMs", false), plain("qwen3:8b", false)]);
        let settings = json!({"z": {"model": " m "}, "a": {"model": "x/y"}, "b": {"model": "x/y"}, "c": 1, "d": {"model": ""}});
        assert_eq!(cline(&settings), [plain("z/m", true), plain("x/y", true)]);
        let reply = json!({"data": [
            {"id": "a/b", "name": "B", "supported_parameters": ["reasoning"]}, {"id": "c"}, {"id": " "}, 3
        ]});
        let named = Model { id: "a/b".into(), label: "B".into(), reasoning: true };
        assert_eq!(openrouter(&reply), [named, plain("c", false)]);
        assert!(openrouter(&json!([])).is_empty() && cline(&Value::Null).is_empty());
        assert!(discover("none", Path::new("/")).is_empty());
        trace!("reads_each_source: result=()");
    }
}
