//! Native state and rules for asynchronous API-command generation.
//!
//! Python owns threads and every external effect. This owner stores each
//! executor's pending/result/error state and returns drain actions without
//! calling back into Python.

use crate::trace;
use serde::Deserialize;
use serde_json::{json, Value};
use std::collections::HashMap;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{LazyLock, Mutex, PoisonError};

/// One operation from the Python facade.
#[derive(Deserialize)]
#[serde(tag = "operation", rename_all = "snake_case")]
enum Request {
    /// Allocate an executor state.
    New,
    /// Release an executor state.
    Free {
        /// Native handle returned by `New`.
        handle: u64,
    },
    /// Normalize Unicode code points with CPython's whitespace rules.
    Normalize {
        /// Code points, including possible lone surrogates.
        points: Vec<u32>,
    },
    /// Format one exact-string generation status without transport rejection.
    DescribeError {
        /// Status code points, including possible lone surrogates.
        points: Vec<u32>,
    },
    /// Start a pending generation and clear older outcomes.
    Submit {
        /// Executor handle.
        handle: u64,
        /// Normalized prompt code points.
        points: Vec<u32>,
    },
    /// Clear pending state before evaluating the result properties.
    Begin {
        /// Executor handle.
        handle: u64,
    },
    /// Commit joined commands after the original ok-path property reads.
    CompleteOk {
        /// Executor handle.
        handle: u64,
        /// Joined command text.
        result: String,
    },
    /// Clear an older result before the original error formatter runs.
    ClearResult {
        /// Executor handle.
        handle: u64,
    },
    /// Mark formatter completion after the original error-path property reads.
    CompleteError {
        /// Executor handle.
        handle: u64,
    },
    /// Atomically take a completed outcome.
    Drain {
        /// Executor handle.
        handle: u64,
    },
}

/// State transitioned by the Python thread and worker under their existing lock.
#[derive(Default)]
struct State {
    /// Normalized prompt awaiting a worker, stored as transport-safe code points.
    pending: Option<Vec<u32>>,
    /// Joined commands ready to paste.
    result: Option<String>,
    /// Whether Python holds a formatter payload ready for drain.
    error: Option<()>,
}

static STATES: LazyLock<Mutex<HashMap<u64, State>>> = LazyLock::new(Mutex::default);
static NEXT_HANDLE: AtomicU64 = AtomicU64::new(1);

/// Route one facade operation without performing external effects.
/// Parameters: arguments - tagged operation and its converted fields.
/// Returns: normalized points, status text, state transition result or drain action.
pub fn answer(arguments: Value) -> Result<Value, String> {
    trace!("api_command::answer: arguments=<private>");
    let request: Request = serde_json::from_value(arguments).map_err(|error| error.to_string())?;
    let result = match request {
        Request::New => {
            let handle = NEXT_HANDLE.fetch_add(1, Ordering::Relaxed);
            STATES
                .lock()
                .unwrap_or_else(PoisonError::into_inner)
                .insert(handle, State::default());
            json!(handle)
        }
        Request::Free { handle } => {
            let removed = STATES
                .lock()
                .unwrap_or_else(PoisonError::into_inner)
                .remove(&handle);
            if removed.is_none() {
                return Err(format!("unknown API-command executor {handle}"));
            }
            Value::Null
        }
        Request::Normalize { points } => json!(normalize(&points)),
        Request::DescribeError { points } => json!(describe_error(&points)),
        Request::Submit { handle, points } => update(handle, |state| {
            state.pending = Some(points);
            state.result = None;
            state.error = None;
            Value::Null
        })?,
        Request::Begin { handle } => update(handle, |state| {
            state.pending = None;
            Value::Null
        })?,
        Request::CompleteOk { handle, result } => update(handle, |state| {
            state.pending = None;
            state.result = Some(result);
            state.error = None;
            Value::Null
        })?,
        Request::ClearResult { handle } => update(handle, |state| {
            state.result = None;
            Value::Null
        })?,
        Request::CompleteError { handle } => update(handle, |state| {
            state.pending = None;
            state.result = None;
            state.error = Some(());
            Value::Null
        })?,
        Request::Drain { handle } => update(handle, |state| {
            let result = state.result.take();
            let error = state.error.take();
            match (result, error) {
                (_, Some(())) => json!({"kind": "error"}),
                (Some(result), None) => json!({"kind": "success", "text": result}),
                (None, None) => json!({"kind": "none"}),
            }
        })?,
    };
    trace!("api_command::answer: result=<safe action>");
    Ok(result)
}

/// Mutate one existing state while holding the native registry lock.
/// Parameters: handle - executor handle; operation - atomic state transition.
/// Returns: the transition's safe action or an unknown-handle error.
fn update(handle: u64, operation: impl FnOnce(&mut State) -> Value) -> Result<Value, String> {
    trace!("api_command::update: handle={handle}");
    let mut states = STATES.lock().unwrap_or_else(PoisonError::into_inner);
    let state = states
        .get_mut(&handle)
        .ok_or_else(|| format!("unknown API-command executor {handle}"))?;
    let result = operation(state);
    trace!("api_command::update: result=<safe action>");
    Ok(result)
}

/// Apply `" ".join(text.split())` directly to Unicode code points.
/// Parameters: points - original code points, including lone surrogates.
/// Returns: normalized code points with one ASCII space between non-whitespace runs.
fn normalize(points: &[u32]) -> Vec<u32> {
    trace!(
        "api_command::normalize: points=<private> count={}",
        points.len()
    );
    let mut result = Vec::with_capacity(points.len());
    let mut separator = false;
    for &point in points {
        if python_whitespace(point) {
            separator = !result.is_empty();
        } else {
            if separator {
                result.push(0x20);
                separator = false;
            }
            result.push(point);
        }
    }
    trace!(
        "api_command::normalize: result=<private> count={}",
        result.len()
    );
    result
}

/// Recognize exactly CPython's Unicode whitespace set on supported runtimes.
/// Parameters: point - one Unicode code point.
/// Returns: whether Python `str.isspace()` treats it as whitespace.
fn python_whitespace(point: u32) -> bool {
    matches!(
        point,
        0x09..=0x0d
            | 0x1c..=0x20
            | 0x85
            | 0xa0
            | 0x1680
            | 0x2000..=0x200a
            | 0x2028
            | 0x2029
            | 0x202f
            | 0x205f
            | 0x3000
    )
}

/// Convert valid Rust text to the facade's code-point transport.
/// Parameters: text - valid UTF-8 text.
/// Returns: Unicode code points.
fn code_points(text: &str) -> Vec<u32> {
    trace!(
        "api_command::code_points: text=<private> chars={}",
        text.chars().count()
    );
    let result: Vec<u32> = text.chars().map(u32::from).collect();
    trace!(
        "api_command::code_points: result=<private> count={}",
        result.len()
    );
    result
}

/// Map exact-string status code points to the original user-facing error.
/// Parameters: points - status code points, including lone surrogates.
/// Returns: exact toast code points, including the unknown-status fallback.
fn describe_error(points: &[u32]) -> Vec<u32> {
    trace!(
        "api_command::describe_error: points=<private> count={}",
        points.len()
    );
    let result = if points == code_points("no_key") {
        code_points("§ac: no OPENROUTER_API_KEY")
    } else if points == code_points("rate_limited") {
        code_points("§ac: rate limited")
    } else if points == code_points("out_of_credits") {
        code_points("§ac: out of credits")
    } else if points == code_points("empty") {
        code_points("§ac: no commands generated")
    } else {
        let mut result = code_points("§ac: error (");
        result.extend_from_slice(points);
        result.extend(code_points(")"));
        result
    };
    trace!(
        "api_command::describe_error: result=<private> count={}",
        result.len()
    );
    result
}

#[cfg(test)]
mod tests {
    use super::{answer, code_points};
    use serde_json::{json, Value};

    /// Unwrap one native operation for a focused test.
    /// Parameters: arguments - tagged operation.
    /// Returns: successful JSON action.
    fn ok(arguments: Value) -> Value {
        let result = answer(arguments).unwrap();
        result
    }

    /// Check CPython whitespace, non-whitespace and surrogate preservation.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn normalizes_exact_python_code_points() {
        for (points, expected) in [
            (vec![], vec![]),
            (vec![0x20, 0x09, 0x1c, 0x1f], vec![]),
            (
                vec![0x61, 0x1c, 0x20, 0x62, 0xa0, 0x3000, 0x63],
                vec![0x61, 0x20, 0x62, 0x20, 0x63],
            ),
            (vec![0x180e, 0x200b], vec![0x180e, 0x200b]),
            (vec![0xd800, 0x20, 0x78], vec![0xd800, 0x20, 0x78]),
            (
                vec![0x1f642, 0x20, 0x20, 0x63, 0x61, 0x66, 0x65],
                vec![0x1f642, 0x20, 0x63, 0x61, 0x66, 0x65],
            ),
        ] {
            assert_eq!(
                ok(json!({"operation": "normalize", "points": points})),
                json!(expected)
            );
        }
    }

    /// Check named, unknown and lone-surrogate status code points.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn maps_exact_status_text() {
        for (status, expected) in [
            ("ok", "§ac: error (ok)"),
            ("no_key", "§ac: no OPENROUTER_API_KEY"),
            ("rate_limited", "§ac: rate limited"),
            ("out_of_credits", "§ac: out of credits"),
            ("empty", "§ac: no commands generated"),
            ("http_error", "§ac: error (http_error)"),
            ("mystery", "§ac: error (mystery)"),
        ] {
            assert_eq!(
                ok(json!({"operation": "describe_error", "points": code_points(status)})),
                json!(code_points(expected))
            );
        }
        let mut status = code_points("bad");
        status.push(0xd800);
        let mut expected = code_points("§ac: error (bad");
        expected.push(0xd800);
        expected.extend(code_points(")"));
        assert_eq!(
            ok(json!({"operation": "describe_error", "points": status})),
            json!(expected)
        );
    }

    /// Check pending, success/error completion and no-op repeated drains.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn transitions_and_drains_atomically() {
        let handle = ok(json!({"operation": "new"})).as_u64().unwrap();
        ok(json!({"operation": "submit", "handle": handle, "points": [0x70]}));
        ok(json!({"operation": "begin", "handle": handle}));
        assert_eq!(
            ok(json!({"operation": "drain", "handle": handle})),
            json!({"kind": "none"})
        );
        ok(json!({"operation": "complete_ok", "handle": handle, "result": "pwd"}));
        assert_eq!(
            ok(json!({"operation": "drain", "handle": handle})),
            json!({"kind": "success", "text": "pwd"})
        );
        assert_eq!(
            ok(json!({"operation": "drain", "handle": handle})),
            json!({"kind": "none"})
        );
        ok(json!({"operation": "submit", "handle": handle, "points": [0x70]}));
        ok(json!({"operation": "begin", "handle": handle}));
        ok(json!({"operation": "clear_result", "handle": handle}));
        ok(json!({"operation": "complete_error", "handle": handle}));
        assert_eq!(
            ok(json!({"operation": "drain", "handle": handle})),
            json!({"kind": "error"})
        );
        assert_eq!(
            ok(json!({"operation": "drain", "handle": handle})),
            json!({"kind": "none"})
        );
        ok(json!({"operation": "submit", "handle": handle, "points": [0x70]}));
        ok(json!({"operation": "begin", "handle": handle}));
        ok(json!({"operation": "clear_result", "handle": handle}));
        ok(json!({"operation": "complete_error", "handle": handle}));
        assert_eq!(
            ok(json!({"operation": "drain", "handle": handle})),
            json!({"kind": "error"})
        );
        ok(json!({"operation": "free", "handle": handle}));
        assert!(answer(json!({"operation": "drain", "handle": handle})).is_err());
    }

    /// Check that an older worker completing last still supplies the next result.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn preserves_last_completion_wins() {
        let handle = ok(json!({"operation": "new"})).as_u64().unwrap();
        ok(json!({"operation": "submit", "handle": handle, "points": [0x66]}));
        ok(json!({"operation": "submit", "handle": handle, "points": [0x73]}));
        ok(json!({"operation": "begin", "handle": handle}));
        ok(json!({"operation": "complete_ok", "handle": handle, "result": "echo second"}));
        assert_eq!(
            ok(json!({"operation": "drain", "handle": handle}))["text"],
            json!("echo second")
        );
        ok(json!({"operation": "begin", "handle": handle}));
        ok(json!({"operation": "complete_ok", "handle": handle, "result": "echo first"}));
        assert_eq!(
            ok(json!({"operation": "drain", "handle": handle}))["text"],
            json!("echo first")
        );
        ok(json!({"operation": "free", "handle": handle}));
    }

    /// Check cleanup when joining or error formatting raises before completion.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn begin_complete_preserves_exception_cleanup() {
        let handle = ok(json!({"operation": "new"})).as_u64().unwrap();
        ok(json!({"operation": "submit", "handle": handle, "points": [0x70]}));
        ok(json!({"operation": "complete_ok", "handle": handle, "result": "old"}));
        ok(json!({"operation": "begin", "handle": handle}));
        assert_eq!(
            ok(json!({"operation": "drain", "handle": handle})),
            json!({"kind": "success", "text": "old"})
        );
        ok(json!({"operation": "submit", "handle": handle, "points": [0x70]}));
        ok(json!({"operation": "complete_ok", "handle": handle, "result": "old"}));
        ok(json!({"operation": "begin", "handle": handle}));
        ok(json!({"operation": "clear_result", "handle": handle}));
        assert_eq!(
            ok(json!({"operation": "drain", "handle": handle})),
            json!({"kind": "none"})
        );
        ok(json!({"operation": "free", "handle": handle}));
    }

    /// Check that concurrent native drains award one result exactly once.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn concurrent_drains_have_one_winner() {
        let handle = ok(json!({"operation": "new"})).as_u64().unwrap();
        ok(json!({"operation": "submit", "handle": handle, "points": [0x70]}));
        ok(json!({"operation": "begin", "handle": handle}));
        ok(json!({"operation": "complete_ok", "handle": handle, "result": "pwd"}));
        let actions = std::thread::scope(|scope| {
            let workers: Vec<_> = (0..8)
                .map(|_| scope.spawn(move || ok(json!({"operation": "drain", "handle": handle}))))
                .collect();
            workers
                .into_iter()
                .map(|worker| worker.join().unwrap())
                .collect::<Vec<_>>()
        });
        assert_eq!(
            actions
                .iter()
                .filter(|action| action["kind"] == json!("success"))
                .count(),
            1
        );
        assert_eq!(
            actions
                .iter()
                .filter(|action| action["kind"] == json!("none"))
                .count(),
            7
        );
        ok(json!({"operation": "free", "handle": handle}));
    }
}
