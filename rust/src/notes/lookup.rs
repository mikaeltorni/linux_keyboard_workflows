//! Stable note id lookup without exposing note contents to the native bridge.
use super::Outcome;
use crate::trace;
use serde::Deserialize;
use serde_json::{json, Value};

#[derive(Deserialize)]
struct Request {
    ids: Vec<String>,
    note_id: String,
}

/// Find the first position of a stable note id.
/// Parameters: arguments - stored id list and requested stable id.
/// Returns: the first matching zero-based position, or null when absent.
pub fn find(arguments: Value) -> Outcome<Value> {
    trace!("lookup::find: arguments=<ids>");
    let request: Request = serde_json::from_value(arguments).map_err(|error| error.to_string())?;
    let result = request
        .ids
        .iter()
        .position(|id| id == &request.note_id)
        .map(|index| json!(index))
        .unwrap_or(Value::Null);
    trace!("lookup::find: result={result}");
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Verify first-match and absent-id results.
    /// Parameters: none.
    /// Returns: none; assertions stop on a mismatch.
    #[test]
    fn finds_only_the_first_matching_id() {
        trace!("finds_only_the_first_matching_id: parameters=none");
        let found = find(json!({"ids": ["a", "b", "b"], "note_id": "b"})).unwrap();
        assert_eq!(found, json!(1));
        let missing = find(json!({"ids": ["a"], "note_id": "missing"})).unwrap();
        assert_eq!(missing, Value::Null);
        trace!("finds_only_the_first_matching_id: result=ok");
    }
}
