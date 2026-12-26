//! C functions through which Python routes keys.
//!
//! Python allocates the `KeyState` and passes its address. It calls with the
//! interpreter lock held, so two calls never share a state at the same time.

use super::router::KeyState;
use crate::trace;

/// Report the size of `KeyState`, so Python can check that the layouts agree.
/// Parameters: none.
/// Returns: the size in bytes.
#[no_mangle]
pub extern "C" fn kbw_keys_size() -> usize {
    trace!("kbw_keys_size: parameters=none");
    let result = std::mem::size_of::<KeyState>();
    trace!("kbw_keys_size: result={result}");
    result
}

/// Record a modifier press or release.
/// Parameters: keys - the state; code - the key; value - its press state.
/// Returns: None.
///
/// # Safety
/// `keys` must point to a live state.
#[no_mangle]
pub unsafe extern "C" fn kbw_keys_observe(keys: *mut KeyState, code: u16, value: i32) {
    trace!("kbw_keys_observe: keys={keys:?} code={code} value={value}");
    (*keys).observe(code, value);
    trace!("kbw_keys_observe: result=()");
}

/// Record that a press or release reached the desktop.
/// Parameters: keys - the state; code - the key; value - its press state.
/// Returns: None.
///
/// # Safety
/// `keys` must point to a live state.
#[no_mangle]
pub unsafe extern "C" fn kbw_keys_forwarded(keys: *mut KeyState, code: u16, value: i32) {
    trace!("kbw_keys_forwarded: keys={keys:?} code={code} value={value}");
    (*keys).note_forwarded(code, value);
    trace!("kbw_keys_forwarded: result=()");
}

/// Record an event and settle it when the desktop owns it.
/// Parameters: keys - the state; kind - event type; code - the key;
/// value - its press state; modes - open modes.
/// Returns: the number of the `Step`.
///
/// # Safety
/// `keys` must point to a live state.
#[no_mangle]
pub unsafe extern "C" fn kbw_keys_begin(
    keys: *mut KeyState,
    kind: u16,
    code: u16,
    value: i32,
    modes: u32,
) -> u8 {
    trace!("kbw_keys_begin: keys={keys:?} kind={kind} code={code} value={value} modes={modes}");
    let result = (*keys).begin(kind, code, value, modes) as u8;
    trace!("kbw_keys_begin: result={result}");
    result
}

/// Choose who handles a key that the desktop does not own.
/// Parameters: keys - the state; code - the key; value - its press state;
/// modes - open modes; stage - where to resume, 0 for a new key.
/// Returns: the number of the `Step`.
///
/// # Safety
/// `keys` must point to a live state.
#[no_mangle]
pub unsafe extern "C" fn kbw_keys_route(
    keys: *mut KeyState,
    code: u16,
    value: i32,
    modes: u32,
    stage: u8,
) -> u8 {
    trace!("kbw_keys_route: keys={keys:?} code={code} value={value} modes={modes} stage={stage}");
    let result = (*keys).route(code, value, modes, stage) as u8;
    trace!("kbw_keys_route: result={result}");
    result
}
