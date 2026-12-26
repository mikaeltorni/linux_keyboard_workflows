//! C functions through which Python moves the cursor of a browse list.
//!
//! Python allocates the `Screen` and passes its address. It calls with its
//! interpreter lock held, so two calls never share a screen at the same time.

use super::screen::Screen;
use crate::trace;

/// Report the size of `Screen`, so Python can check that the layouts agree.
///
/// Parameters: None.
/// Returns: the size in bytes.
#[no_mangle]
pub extern "C" fn kbw_screen_size() -> usize {
    trace!("kbw_screen_size: parameters=none");
    let result = std::mem::size_of::<Screen>();
    trace!("kbw_screen_size: result={result}");
    result
}

/// Find the section holding a row.
///
/// Parameters: screen - the screen; row - the row; offset - where to store the
/// row's position inside the section.
/// Returns: the section.
///
/// # Safety
/// Both pointers must be live.
#[no_mangle]
pub unsafe extern "C" fn kbw_screen_locate(
    screen: *const Screen,
    row: i64,
    offset: *mut i64,
) -> usize {
    trace!("kbw_screen_locate: screen={screen:?} row={row} offset={offset:?}");
    let (result, inside) = (*screen).locate(row);
    *offset = inside;
    trace!("kbw_screen_locate: result={result}");
    result
}

/// Move the cursor by rows.
///
/// Parameters: screen - the screen; steps - rows, negative for up; wrap -
/// whether to wrap at the ends.
/// Returns: true when the cursor took a step.
///
/// # Safety
/// `screen` and its order must be live.
#[no_mangle]
pub unsafe extern "C" fn kbw_screen_step(screen: *mut Screen, steps: i64, wrap: bool) -> bool {
    trace!("kbw_screen_step: screen={screen:?} steps={steps} wrap={wrap}");
    let result = (*screen).step(steps, wrap);
    trace!("kbw_screen_step: result={result}");
    result
}

/// Jump to a section edge.
///
/// Parameters: screen - the screen; up - whether to move up.
/// Returns: None.
///
/// # Safety
/// `screen` and its order must be live.
#[no_mangle]
pub unsafe extern "C" fn kbw_screen_section_edge(screen: *mut Screen, up: bool) {
    trace!("kbw_screen_section_edge: screen={screen:?} up={up}");
    (*screen).section_edge(up);
    trace!("kbw_screen_section_edge: result=()");
}

/// Grow or shrink the Shift selection.
///
/// Parameters: screen - the screen; up - whether to move up; rows - room for
/// one number per listed row, filled with the selected rows.
/// Returns: the number of selected rows; zero when nothing can be selected.
///
/// # Safety
/// `screen` and its order must be live, and `rows` must have that much room.
#[no_mangle]
pub unsafe extern "C" fn kbw_screen_select(screen: *mut Screen, up: bool, rows: *mut i64) -> usize {
    trace!("kbw_screen_select: screen={screen:?} up={up} rows={rows:?}");
    let selected = (*screen).select(up).unwrap_or_default();
    std::ptr::copy_nonoverlapping(selected.as_ptr(), rows, selected.len());
    let result = selected.len();
    trace!("kbw_screen_select: result={result}");
    result
}

/// Put the cursor back inside a section.
///
/// Parameters: screen - the screen; section - the section; offset - the row
/// inside it.
/// Returns: None.
///
/// # Safety
/// `screen` must be live.
#[no_mangle]
pub unsafe extern "C" fn kbw_screen_keep(screen: *mut Screen, section: usize, offset: i64) {
    trace!("kbw_screen_keep: screen={screen:?} section={section} offset={offset}");
    (*screen).keep(section, offset);
    trace!("kbw_screen_keep: result=()");
}

/// Choose the visible rows.
///
/// Parameters: screen - the screen; budget - rows that fit; end - where to
/// store the row after the last visible one.
/// Returns: the first visible row.
///
/// # Safety
/// Both pointers must be live.
#[no_mangle]
pub unsafe extern "C" fn kbw_screen_viewport(
    screen: *const Screen,
    budget: i64,
    end: *mut i64,
) -> i64 {
    trace!("kbw_screen_viewport: screen={screen:?} budget={budget} end={end:?}");
    let (result, stop) = (*screen).viewport(budget);
    *end = stop;
    trace!("kbw_screen_viewport: result={result}");
    result
}
