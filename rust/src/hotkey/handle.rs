//! C functions through which Python drives native hotkey state.
//!
//! A handle is a pointer that one Python object owns. Python calls these with
//! its interpreter lock held, so no two calls share a handle at the same time.

use super::editor::Editor;
use crate::trace;

/// Create an editor.
///
/// Parameters: multiline - whether the line keys work by line.
/// Returns: a handle, released with `kbw_editor_free`.
#[no_mangle]
pub extern "C" fn kbw_editor_new(multiline: bool) -> *mut Editor {
    trace!("kbw_editor_new: multiline={multiline}");
    let result = Box::into_raw(Box::new(Editor::new(multiline)));
    trace!("kbw_editor_new: result={result:?}");
    result
}

/// Release an editor.
///
/// Parameters: editor - its handle.
/// Returns: None.
///
/// # Safety
/// `editor` must come from `kbw_editor_new` and must not be used again.
#[no_mangle]
pub unsafe extern "C" fn kbw_editor_free(editor: *mut Editor) {
    trace!("kbw_editor_free: editor={editor:?}");
    drop(Box::from_raw(editor));
    trace!("kbw_editor_free: result=()");
}

/// Copy code points out of Python's memory.
///
/// Parameters: text - UTF-32 bytes, possibly unaligned; length - code points.
/// Returns: the code points.
///
/// # Safety
/// `text` must hold `length * 4` readable bytes.
unsafe fn points(text: *const u8, length: usize) -> Vec<u32> {
    trace!("handle::points: length={length}");
    let bytes = std::slice::from_raw_parts(text, length * 4);
    let result = bytes
        .chunks_exact(4)
        .map(|point| u32::from_le_bytes([point[0], point[1], point[2], point[3]]))
        .collect();
    trace!("handle::points: result=<redacted>");
    result
}

/// Replace an editor's text.
///
/// Parameters: editor - its handle; text - UTF-32 text; length - its code points.
/// Returns: None.
///
/// # Safety
/// `editor` must be a live handle and `text` must hold `length * 4` bytes.
#[no_mangle]
pub unsafe extern "C" fn kbw_editor_set_text(editor: *mut Editor, text: *const u8, length: usize) {
    trace!("kbw_editor_set_text: editor={editor:?} length={length}");
    (*editor).set_text(points(text, length));
    trace!("kbw_editor_set_text: result=()");
}

/// Insert text at an editor's cursor.
///
/// Parameters: editor - its handle; text - UTF-32 text; length - its code points.
/// Returns: None.
///
/// # Safety
/// `editor` must be a live handle and `text` must hold `length * 4` bytes.
#[no_mangle]
pub unsafe extern "C" fn kbw_editor_insert(editor: *mut Editor, text: *const u8, length: usize) {
    trace!("kbw_editor_insert: editor={editor:?} length={length}");
    (*editor).insert(&points(text, length));
    trace!("kbw_editor_insert: result=()");
}

/// Count an editor's code points.
///
/// Parameters: editor - its handle.
/// Returns: the count.
///
/// # Safety
/// `editor` must be a live handle.
#[no_mangle]
pub unsafe extern "C" fn kbw_editor_length(editor: *const Editor) -> usize {
    trace!("kbw_editor_length: editor={editor:?}");
    let result = (*editor).text().len();
    trace!("kbw_editor_length: result={result}");
    result
}

/// Locate an editor's text for an immediate copy.
///
/// Parameters: editor - its handle.
/// Returns: its UTF-32 text, valid until the editor next changes.
///
/// # Safety
/// `editor` must be a live handle.
#[no_mangle]
pub unsafe extern "C" fn kbw_editor_text(editor: *const Editor) -> *const u32 {
    trace!("kbw_editor_text: editor={editor:?}");
    let result = (*editor).text().as_ptr();
    trace!("kbw_editor_text: result={result:?}");
    result
}

/// Read an editor's cursor.
///
/// Parameters: editor - its handle.
/// Returns: the code points before the cursor.
///
/// # Safety
/// `editor` must be a live handle.
#[no_mangle]
pub unsafe extern "C" fn kbw_editor_cursor(editor: *const Editor) -> usize {
    trace!("kbw_editor_cursor: editor={editor:?}");
    let result = (*editor).cursor();
    trace!("kbw_editor_cursor: result={result}");
    result
}

/// Move an editor's cursor.
///
/// Parameters: editor - its handle; cursor - the wanted position.
/// Returns: None.
///
/// # Safety
/// `editor` must be a live handle.
#[no_mangle]
pub unsafe extern "C" fn kbw_editor_set_cursor(editor: *mut Editor, cursor: usize) {
    trace!("kbw_editor_set_cursor: editor={editor:?} cursor={cursor}");
    (*editor).set_cursor(cursor);
    trace!("kbw_editor_set_cursor: result=()");
}

/// Apply a movement or deletion key to an editor.
///
/// Parameters: editor - its handle; key - evdev code; ctrl - whether Ctrl is held.
/// Returns: true when the key was used.
///
/// # Safety
/// `editor` must be a live handle.
#[no_mangle]
pub unsafe extern "C" fn kbw_editor_key(editor: *mut Editor, key: u16, ctrl: bool) -> bool {
    trace!("kbw_editor_key: editor={editor:?} key={key} ctrl={ctrl}");
    let result = (*editor).key(key, ctrl);
    trace!("kbw_editor_key: result={result}");
    result
}
