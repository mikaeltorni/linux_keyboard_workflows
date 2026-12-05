# Focused-window history coverage

Run from the task checkout: `python3 -m pytest -q tests/test_event_router_notes.py tests/test_focused_transfer_launcher.py tests/test_focus_probe.py tests/test_overlay_controller.py tests/test_overlay_protocol.py tests/test_overlay_helper_placement.py`.

| Public path | Saved case | Independent expectation |
| --- | --- | --- |
| § then H → history worker → overlay | test_prompt_history_hotkey_uses_focused_window_dimensions | 1000×600 focused console gives 900×540 viewport; page navigation uses 13 rows; Esc closes |
| default §+H launcher | test_default_history_worker_probes_focused_window_geometry | Default EventRouter wires the window dimensions provider into its worker |
| controller protocol | test_history_center_command_includes_scoped_viewport_dimensions | Enqueues CENTER_AT with optional width/height; legacy two-coordinate command preserved |
| background viewport | test_history_background_fills_the_fixed_viewport | History blue background fills the requested panel and is cleared for other consumers |
| helper stdin protocol | test_history_viewport_protocol_size_is_scoped_to_one_presentation | CENTER_AT 700 400 900 540 centers at (250,130), caps wrapping to884; updates preserve size; malformed geometry preserves viewport; HIDE and later ordinary SHOW reset size |
| GTK window sizing | test_history_window_fixed_size_survives_content_updates | 900×540 request independent of content; scroll viewport stops natural propagation and resets for other consumers |
| focused geometry probe | test_focused_history_geometry_retains_window_dimensions | X11 width/height and negative offsets preserved; malformed/missing geometry fails open |
| existing history/overlay public paths | retained files in runner | title JSON queries, errors, worker deferral, turns, metadata, navigation, monitor clamps and ordinary overlays unchanged |

No key bindings or history command operands change. Existing center-only protocol remains accepted. New optional viewport operands reject missing, extra, noninteger and nonpositive dimensions without changing an armed viewport. Tests mock external commands/GTK and use temporary notes; no live notes or input capture.
