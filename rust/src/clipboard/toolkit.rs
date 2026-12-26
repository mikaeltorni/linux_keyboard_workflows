//! Optional native toolkit fallbacks. Keep libraries loaded for the life of
//! the process since they both register global type and shutdown handlers.

use crate::trace;
use libloading::Library;
use std::ffi::{c_char, c_int, c_void, CStr};
use std::ptr::null_mut;
use std::sync::{Mutex, OnceLock};

type Handle = *mut c_void;
static GTK: OnceLock<Option<Library>> = OnceLock::new();
static TCL: OnceLock<Option<Library>> = OnceLock::new();
static TK: OnceLock<Option<Library>> = OnceLock::new();
static TOOLKIT: Mutex<()> = Mutex::new(());

/// Read the regular selection then PRIMARY, or publish a copy to both.
/// Parameters: text - payload, absent for a read.
/// Returns: selected text, an empty receipt after writing, or None without a desktop.
pub(super) fn gtk(text: Option<&str>) -> Option<String> {
    trace!("gtk: text=<redacted>");
    let _guard = TOOLKIT
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner());
    // SAFETY: resolve the GTK 3 C ABI only, keeping objects owned by GTK
    // and freeing each returned text allocation with its matching g_free.
    let result = unsafe {
        (|| {
            let lib = GTK
                .get_or_init(|| Library::new("libgtk-3.so.0").ok())
                .as_ref()?;
            let init = lib
                .get::<unsafe extern "C" fn(*mut c_int, *mut *mut *mut c_char) -> c_int>(
                    b"gtk_init_check",
                )
                .ok()?;
            let atom = lib
                .get::<unsafe extern "C" fn(*const c_char, c_int) -> Handle>(b"gdk_atom_intern")
                .ok()?;
            let get = lib
                .get::<unsafe extern "C" fn(Handle) -> Handle>(b"gtk_clipboard_get")
                .ok()?;
            let read = lib
                .get::<unsafe extern "C" fn(Handle) -> *mut c_char>(b"gtk_clipboard_wait_for_text")
                .ok()?;
            let free = lib.get::<unsafe extern "C" fn(Handle)>(b"g_free").ok()?;
            let set = lib
                .get::<unsafe extern "C" fn(Handle, *const c_char, c_int)>(
                    b"gtk_clipboard_set_text",
                )
                .ok()?;
            let store = lib
                .get::<unsafe extern "C" fn(Handle)>(b"gtk_clipboard_store")
                .ok()?;
            if init(null_mut(), null_mut()) == 0 {
                return None;
            }
            let mut written = false;
            for selection in [c"CLIPBOARD", c"PRIMARY"] {
                let clipboard = get(atom(selection.as_ptr(), 0));
                if clipboard.is_null() {
                    continue;
                }
                if let Some(value) = text {
                    set(
                        clipboard,
                        value.as_ptr().cast(),
                        value.len().try_into().ok()?,
                    );
                    store(clipboard);
                    written = true;
                } else {
                    let ptr = read(clipboard);
                    if !ptr.is_null() {
                        let value = CStr::from_ptr(ptr).to_string_lossy().trim().to_owned();
                        free(ptr.cast());
                        if !value.is_empty() {
                            return Some(value);
                        }
                    }
                }
            }
            written.then(String::new)
        })()
    };
    trace!("gtk: result=<redacted> success={}", result.is_some());
    result
}

/// Run fixed Tk operations with the clipboard bytes held in a separate variable.
/// Parameters: text - payload, absent for a read.
/// Returns: selected text, an empty receipt after writing, or None when Tk is unavailable.
pub(super) fn tk(text: Option<&str>) -> Option<String> {
    trace!("tk: text=<redacted>");
    let _guard = TOOLKIT
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner());
    // SAFETY: all symbols are from the Tk/Tcl 8.6 ABI. Interpreter-owned
    // objects are copied before destroying the interpreter on this thread.
    let result = unsafe {
        (|| {
            let lib = TCL
                .get_or_init(|| Library::new("libtcl8.6.so").ok())
                .as_ref()?;
            let tk = TK
                .get_or_init(|| Library::new("libtk8.6.so").ok())
                .as_ref()?;
            let create = lib
                .get::<unsafe extern "C" fn() -> Handle>(b"Tcl_CreateInterp")
                .ok()?;
            let delete = lib
                .get::<unsafe extern "C" fn(Handle)>(b"Tcl_DeleteInterp")
                .ok()?;
            let tcl_init = lib
                .get::<unsafe extern "C" fn(Handle) -> c_int>(b"Tcl_Init")
                .ok()?;
            let tk_init = tk
                .get::<unsafe extern "C" fn(Handle) -> c_int>(b"Tk_Init")
                .ok()?;
            let eval = lib
                .get::<unsafe extern "C" fn(Handle, *const c_char) -> c_int>(b"Tcl_Eval")
                .ok()?;
            let bytes = lib
                .get::<unsafe extern "C" fn(*const u8, c_int) -> Handle>(b"Tcl_NewByteArrayObj")
                .ok()?;
            let set =
                lib.get::<unsafe extern "C" fn(
                    Handle,
                    *const c_char,
                    *const c_char,
                    Handle,
                    c_int,
                ) -> Handle>(b"Tcl_SetVar2Ex")
                    .ok()?;
            let get = lib
                .get::<unsafe extern "C" fn(Handle) -> Handle>(b"Tcl_GetObjResult")
                .ok()?;
            let buffer = lib
                .get::<unsafe extern "C" fn(Handle, *mut c_int) -> *const u8>(
                    b"Tcl_GetByteArrayFromObj",
                )
                .ok()?;
            let interp = create();
            if interp.is_null() {
                return None;
            }
            let reply = (|| {
                if tcl_init(interp) != 0 || tk_init(interp) != 0 {
                    return None;
                }
                if let Some(value) = text {
                    let data = bytes(value.as_ptr(), value.len().try_into().ok()?);
                    if set(interp, c"payload".as_ptr(), std::ptr::null(), data, 0).is_null() {
                        return None;
                    }
                    let script=c"wm withdraw .; clipboard clear; clipboard append -- [encoding convertfrom utf-8 $payload]; update";
                    return (eval(interp, script.as_ptr()) == 0).then(String::new);
                }
                if eval(
                    interp,
                    c"wm withdraw .; encoding convertto utf-8 [clipboard get]".as_ptr(),
                ) != 0
                {
                    return None;
                }
                let mut size = 0;
                let ptr = buffer(get(interp), &mut size);
                if size == 0 {
                    return Some(String::new());
                }
                if ptr.is_null() {
                    return None;
                }
                let data = std::slice::from_raw_parts(ptr, size.try_into().ok()?);
                Some(std::str::from_utf8(data).ok()?.trim().to_owned())
            })();
            delete(interp);
            reply
        })()
    };
    trace!("tk: result=<redacted> success={}", result.is_some());
    result
}
