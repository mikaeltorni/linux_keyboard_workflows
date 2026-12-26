"""Sizes and colors of the activity graph, for layout and painting.

The native library draws the graph itself, in rust/src/overlay/graph.rs. These
values must match it.
"""

from __future__ import annotations

# Fill of every square, and the dark text on it.
COMMIT_GRAPH_BASE_HEX = "7fd4ff"
COMMIT_GRID_LABEL_HEX = "0a1626"
# A square holds a blank, a star with its digits, three commit digits, a blank and tokens.
COMMIT_GRID_STAR_LEFT_PAD = 1
COMMIT_GRID_STAR_DIGITS = 2
COMMIT_GRID_TOKEN_WIDTH = 5
COMMIT_GRID_CELL_WIDTH = COMMIT_GRID_STAR_LEFT_PAD + 1 + COMMIT_GRID_STAR_DIGITS + 3 + 1 + COMMIT_GRID_TOKEN_WIDTH
COMMIT_GRID_CELL_GUTTER = 1
COMMIT_GRID_CELL_STRIDE = COMMIT_GRID_CELL_WIDTH + COMMIT_GRID_CELL_GUTTER
# Weekday captions such as "Sun", and the gap after them.
COMMIT_GRID_LABEL_STRIDE = 3 + COMMIT_GRID_CELL_GUTTER
# Seven days under one line of week numbers.
COMMIT_GRID_LINES = 8
