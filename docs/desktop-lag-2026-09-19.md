# Desktop input lag: 2026-09-19 17:56 EEST

The user reported system-wide pointer lag while coding agents were running.
The existing desktop-stall recorder and journal confirmed lost input, rather
than merely slow agent output:

- 17:55:44: Razer Naga input processing was 43–44 ms behind.
- 17:56:00–01: five logged `SYN_DROPPED` events (then rate limiting).
- 17:56:14: another 32 ms input-processing delay.
- 17:56: 233 complete NVIDIA output-probe cycles; 17:57: 404 cycles.
- The 17:56:45 snapshot showed an agent running the session-open, workspace,
  and notes-controller tests. CPU pressure was modest; GPU utilization was 7%.
  A later memory sample had 46 GiB available and no swap use.

## Confirmed mechanism

A bounded live comparison found `xrandr --current --listmonitors` took 65 ms
and emitted one complete NVIDIA DFP probe cycle. `xrandr --current --query`
took 3 ms and emitted none. These are observations on this NVIDIA X11 machine,
not timing guarantees for other drivers. `--current` does not prevent hardware
probing when combined with monitor-enumeration flags.

A diagnostic test run intercepted subprocesses before they could execute.
Within 754 completed tests it caught 592 monitor-enumeration attempts despite
`PHRASE_AUTOMATION_PRIMARY_MONITOR=1`: the cached resolver still requested a
layout signature after accepting the override. It also caught unmocked sizing
and workspace queries. The diagnostic was stopped after locating these callers.

## Repair and verification

All Phrase Automation monitor-enumeration callers now use cached query output.
Launcher placement and review sizing share a geometry parser that handles
rotation, signed offsets, primary preference and optional first-output fallback.
Explicit monitor overrides bypass both discovery and fingerprinting, including
when an automatic result is already cached.

Tests pin notes geometry/workspace state and the review probe worker. Real
`xrandr` subprocesses raise an assertion; probe-specific tests inject their own
runners. Regression tests cover cold and populated caches, override changes,
query arguments and geometry parsing. Runtime uses the editable live checkout;
no new packages, copied modules or installation steps are required. Reload
only the app pane using the procedure in `AGENTS.md` after merging.

The journal also contained Discord AppArmor denials, a reconnecting MFG USB
pedal and GNOME animation errors. They are separate observations, not established
causes of this incident. This repair removes the reproduced probe storm; it
does not prove that every possible source of desktop latency is eliminated.
