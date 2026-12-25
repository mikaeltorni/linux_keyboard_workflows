//! Entry and exit diagnostics for native commands.

use std::sync::OnceLock;

/// Report whether routine traces were requested.
///
/// Parameters: none.
/// Returns: true when `KBW_DEBUG` is `1`, the same switch the Python app uses.
pub fn enabled() -> bool {
    // Checked on every call in tight loops, so read the environment once.
    static ENABLED: OnceLock<bool> = OnceLock::new();
    *ENABLED.get_or_init(|| std::env::var_os("KBW_DEBUG").is_some_and(|value| value == "1"))
}

/// Write one trace line to stderr when `KBW_DEBUG=1`; stdout stays command output.
#[macro_export]
macro_rules! trace {
    ($($argument:tt)*) => {
        if $crate::trace::enabled() {
            eprintln!($($argument)*);
        }
    };
}
