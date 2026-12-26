//! State and rules of the `hotkey` package.
//!
//! Python holds native state by handle, so a key press passes numbers across the
//! boundary and never copies a buffer or a document.

pub mod api_command;
pub mod editor;
pub mod focused_launcher;
pub mod handle;
pub mod keys;
pub mod models;
pub mod paste;
pub mod saved;
pub mod screen;
pub mod screen_handle;
pub mod router;
pub mod router_handle;
pub mod wheel;
