//! Entry and exit diagnostics for native commands.

/// Report whether routine traces were requested.
///
/// Parameters: none.
/// Returns: true when `KBW_DEBUG` is `1`, the same switch the Python app uses.
pub fn enabled() -> bool {
    std::env::var_os("KBW_DEBUG").is_some_and(|value| value == "1")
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
