# Diagnosis: Logitech secondary-mouse slowdown vs phrase_automation

**Date:** 2026-07-24  
**Machine evidence:** live `/proc/bus/input/devices`, process FDs, `.log/phrase_automation.log`, shipped source under `/home/mk/projects/phrase_automation`  
**Scratch artifacts:** `devices.txt`, `grab-evidence.log`, `hotpath-metrics.txt`, `recent-input-commits.txt`, `ab-test.txt`, `process-fds.txt`

---

## Verdict (short)

| Question | Answer |
|----------|--------|
| **(a) Is it this program?** | **Yes — heavily causal** for the Logitech X2 path. The interceptor permanently exclusive-grabs the hybrid node and software-relays every `REL_X`/`REL_Y` on the hotkey thread. Pure mice (Razer/Keychron) do **not** get that permanent grab. |
| **(b) Why Logitech specifically?** | **Logitech X2 SUPERSTRIKE is a single hybrid node** (`kbd` + `mouse2` on `/dev/input/event10`) with letter keys + `REL_X`/`REL_Y`/`REL_WHEEL`. Keyboard finder treats it as a keyboard. Razer/Keychron mice are separate pure-mouse nodes. Candy is keyboard-only. |
| **(c) Which recent changes matter?** | Menu-scoped wheel capture **improved pure mice** but left hybrids on the permanent keyboard path. Overlay write offload and mouse-while-overlay **mitigated** unrelated freezes. Topology rediscovery and foreign-relay grab are **aggravating**. See classification below. |
| **(d) Implemented fix** | As of 2026-08-15, pointer-first hybrids reporting `REL_X`+`REL_Y` are excluded from the permanent keyboard grab whenever a normal keyboard is available. §-scoped pointer forwarding now flushes once per incoming `SYN_REPORT`, not once per axis event. |

---

## Root mechanism (“move a bit, then slow for a moment”)

### Device topology (gating)

From `/proc/bus/input/devices` (saved in `devices.txt`):

| Device | Handlers | Role |
|--------|----------|------|
| **Logitech X2 SUPERSTRIKE** | `sysrq kbd mouse2 event10 leds` | **Hybrid** kbd+mouse; `REL=0x1943` → `REL_X`, `REL_Y`, `REL_HWHEEL`, `REL_WHEEL`, hi-res wheels |
| **Logitech Candy** | `sysrq kbd event9 leds` | Keyboard only (no mouse handlers / no REL movement) |
| **Razer Naga … Mouse** | `mouse1 event6` | Pure mouse |
| **Keychron K17 Pro Mouse** | `mouse4 event16` | Pure mouse |
| `section-interceptor` / `section-wheel-interceptor` | virtual | phrase_automation uinput relays |
| `ctrl-back-window-tiler` | `mouse3 event29` | Third-party relay output |

### Permanent grab of the hybrid (gating)

Live log (`interceptor.py_keyboard_connected`):

```text
devices=['/dev/input/event15', '/dev/input/event19', '/dev/input/event5',
         '/dev/input/event10', '/dev/input/event8', '/dev/input/event9']
```

`event10` (X2) is **always** in the permanent keyboard set. Finder debug:

```text
device=InputDevice(..., name=Logitech X2 SUPERSTRIKE)
selected_devices=[..., '/dev/input/event10', ...]
```

Process FDs (`process-fds.txt`):

- `phrase_automation` `main.py` (PID ~1364293) has `/dev/input/event10` open among grabbed keyboards.
- Outside § menus, **Razer `event6` and Keychron `event16` are only opened by gnome-shell** — not by phrase_automation.

Pointer capture (only while § menus need wheel) **excludes** keyboard paths including `event10`:

```text
excluded_paths=[..., '/dev/input/event10', ...]
attached devices=['/dev/input/event16', '/dev/input/event29', '/dev/input/event6']
```

So pure mice are ungrabbed for normal movement; the Logitech hybrid never gets that luxury.

### Software relay path (gating)

Shipped path for every event on a grabbed keyboard device (including hybrid `REL_*`):

1. `HotkeyInterceptor._event_loop` (`src/interceptor.py`) — `select` → `dev.read()` → `_handle_keyboard_event`
2. `HotkeySequenceTracker.handle_event` → `EventRouter.route`
3. Non-`EV_KEY` always forwards (`event_router.py` ~393–395)
4. `_forward_event` → `ui.write(type, code, value)` + **`ui.syn()` per event** (`interceptor.py` ~957–975)

Code intentionally merges hybrid `EV_REL` onto the `section-interceptor` uinput so the kernel does not drop movement while the device is grabbed (`_build_uinput_capabilities` docstring ~839–847).

**Why that feels like “move then hitch”:**

- High-rate mouse reports many `REL_X`/`REL_Y` packets; each crosses Python + a synchronous `syn` on the **same hotkey thread** that also drains agent refresh, external-edit completion, API commands, and (when open) pointer-capture attach/detach and menu routing.
- Any stall on that thread (topology rediscovery ungrab→regrab ~0.5–0.8s in the log window; brief work during § attach/detach; residual hotkey-thread work) **pauses only devices that are exclusively grabbed** — i.e. the hybrid Logitech — while pure mice keep talking to the compositor.
- A later 2026-08-15 check found the temporary `PHRASE_AUTOMATION_DEBUG=1`
  service override had remained enabled since 2026-07-15. That made the same
  hotkey thread synchronously write every route/forward/modifier trace and
  perform a `chmod` after every record. The resulting log reached 3.0 GB, so
  debug I/O was a real additional stall source even though the permanent
  hybrid relay remained the device-specific gating cause.

### Topology rediscovery (aggravating)

In the last ~50MB of log: two `keyboard_rediscovery_requested` (`input device topology changed`) with reconnect ~0.5–0.8s later. During that window all keyboard grabs including `event10` are released and re-acquired — a full hitch for the Logitech path.

### Third party (separate contributor)

`ctrl_back_tile_right.py` also has `event10` (and Razer `event4`) open and publishes `ctrl-back-window-tiler` (`event29`). Exclusive grab can only fully own one process; phrase_automation’s permanent grab of the hybrid is still the primary structural difference vs pure mice. Report does **not** claim tiler-only causation; dual ownership is an aggravating risk to audit separately.

---

## Recent input-related changes — classification

| Change | Commit (approx) | Verdict | Why |
|--------|-----------------|--------|-----|
| Capture wheel only during § menus | `78c85b6` (2026-07-10) | **Aggravating contrast / not root of hybrid grab** | Greatly reduced permanent grab for **pure** mice. Hybrids stayed on permanent keyboard grab, so Logitech symptom became relatively unique. |
| Keep mouse working while § overlay open | `1ba3de7` (2026-07-09) | **Unrelated / mitigates pure-mouse freeze** | Fixed dropped REL/BTN on uinput during overlays; not the permanent hybrid selection. |
| Allow § wheel to grab foreign relays | `689e749` (2026-07-10) | **Aggravating (menus)** | Can attach tiler `event29` during menus → more FDs/work on hotkey thread while menus open. Does not create permanent hybrid grab. |
| Rearm notes-menu pointer capture | `7394f15` | **Aggravating (menus)** | More attach/detach cycles; hybrid still permanent. |
| Overlay writes on background thread | `aae72b9` / `2fe5fde` | **Mitigating (unrelated path)** | Removed a known hotkey-thread stall source for notes nav; good for all input but does not ungrab hybrid. |
| Docs: hotkey-thread input safety | `b8c8cb5` | **Unrelated (docs)** | Documents the risk class that hybrids hit hardest. |
| Wait for keys released before grab | `ddb92e9` | **Aggravating on rediscovery** | Can lengthen ungrab→regrab stalls if keys held. |
| Permanent multi-keyboard grab design | older (`10c3f06` etc.) | **Causal (architecture)** | Grabbing every “keyboard-like” node is what pulls hybrid mice into the relay forever. |

**Bottom line on “recent changes”:** Recent menu-scoped pointer work did **not invent** hybrid software relay, but it **made the Logitech case stand out** by freeing pure mice most of the time. Overlay offload reduced other stalls. No recent commit looks like “unrelated pure hardware only.”

---

## Hot-path metrics (sampled)

Original window: last ~25–50MB of `phrase_automation.log` (~905MB total).
Follow-up on 2026-08-15 sampled the same log at 3.0 GB:

- `keyboard_connected`: always includes `event10`
- `pointer_capture_attached` / `detached`: frequent during § usage; attached set is pure/foreign mice only
- `keyboard_rediscovery_requested`: 2 in window (momentary full re-grab)
- With the leftover debug override active, the final 100,000 lines contained
  about 12,000 event-router/forward traces and 52,000 repeated sorted-note
  reads. The log path was therefore both unbounded and synchronous with input.

---

## A/B test

Not run (optional; would release all keyboard grabs mid-session). Static + live grab/FD + code path evidence is sufficient for the verdict. See `ab-test.txt`.

---

## Implemented fix (2026-08-15)

1. **Pointer-first selection:** `KeyboardFinder` keeps devices with keyboard keys plus `REL_X`+`REL_Y` off the permanent grab when a normal keyboard exists. It retains the hybrid only as a logged last-resort fallback on systems with no ordinary keyboard node.
2. **Packet-preserving relay:** §-scoped pointer capture writes movement/button events as they arrive and calls `ui.syn()` only for the physical packet's `SYN_REPORT`, reducing relay overhead and jitter.
3. **Regression tests:** `tests/test_hybrid_pointer_keyboard_path.py` covers normal-keyboard preference and the hybrid-only fallback; `tests/test_interceptor_lifecycle.py` covers one-sync-per-packet forwarding.
4. **Secondary:** The window tiler can continue owning the physical hybrid and publishing its relay; Phrase Automation consumes that relay only during § wheel menus rather than stacking a second permanent grab on the hardware.
5. **Bounded diagnostics:** Logs rotate at 25 MiB with two backups; file mode is
   applied when a file opens rather than on every record. Per-input-event,
   modifier, translation, and repeated browse traces now require the explicit
   key-logging component instead of ordinary debug mode.

---

## Evidence index

| Artifact | Path |
|----------|------|
| Device list | `{SCRATCH}/devices.txt` |
| Grab log excerpts | `{SCRATCH}/grab-evidence.log` |
| Hot-path counts | `{SCRATCH}/hotpath-metrics.txt` |
| Commit list | `{SCRATCH}/recent-input-commits.txt` |
| Process FDs | `{SCRATCH}/process-fds.txt` |
| A/B limit | `{SCRATCH}/ab-test.txt` |
| Durable tests | worktree `tests/test_hybrid_pointer_keyboard_path.py` |
| Live log | `/home/mk/projects/phrase_automation/.log/phrase_automation.log` |
| Key source | `src/interceptor.py`, `src/keyboard/finder.py`, `src/hotkey/event_router.py` |
