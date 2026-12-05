#!/usr/bin/env python3
"""Configure deadline overlay RGB and primary-monitor corner placement."""

from __future__ import annotations

import argparse
import json
import os
import sys
import termios
import tty
from pathlib import Path

CORNERS = ("top-left", "top-right", "bottom-right", "bottom-left")
DEFAULT = {"rgb": [220, 70, 50], "corner": "top-right", "poll_seconds": 15}


def load_config(path: Path) -> dict:
    """Load an existing config while preserving valid timing settings."""
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError):
        return dict(DEFAULT)
    merged = dict(DEFAULT)
    if isinstance(value, dict):
        for key in DEFAULT:
            if key in value:
                merged[key] = value[key]
    return merged


def parse_rgb(value: str) -> list[int]:
    """Parse ``R,G,B`` with strict 0–255 channel bounds."""
    channels = [int(part.strip()) for part in value.split(",")]
    if len(channels) != 3 or any(channel < 0 or channel > 255 for channel in channels):
        raise argparse.ArgumentTypeError("RGB must be three comma-separated values from 0 to 255")
    return channels


def save_config(path: Path, config: dict) -> None:
    """Atomically save normalized notification configuration."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def interactive_edit(config: dict) -> dict:
    """Run the single-key RGB/corner editor on the controlling terminal."""
    rgb = list(config["rgb"])
    corner = config["corner"] if config["corner"] in CORNERS else DEFAULT["corner"]
    channel = 0
    names = "RGB"
    fd = sys.stdin.fileno()
    previous = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        while True:
            preview = f"\x1b[48;2;{rgb[0]};{rgb[1]};{rgb[2]}m    \x1b[0m"
            line = (
                f"\r\x1b[2KDeadline overlay {preview}  "
                f"R={rgb[0]:3d} G={rgb[1]:3d} B={rgb[2]:3d}  corner={corner}  "
                f"selected={names[channel]}"
            )
            sys.stdout.write(line)
            sys.stdout.flush()
            key = os.read(fd, 1)
            if key in (b"\r", b"\n"):
                break
            if key == b"\x03":
                raise KeyboardInterrupt
            if key.lower() in (b"r", b"g", b"b"):
                channel = (b"r", b"g", b"b").index(key.lower())
                continue
            if key == b"\x1b":
                sequence = os.read(fd, 2)
                if sequence == b"[A":
                    rgb[channel] = min(255, rgb[channel] + 1)
                elif sequence == b"[B":
                    rgb[channel] = max(0, rgb[channel] - 1)
                elif sequence == b"[C":
                    corner = CORNERS[(CORNERS.index(corner) + 1) % len(CORNERS)]
        sys.stdout.write("\r\n")
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, previous)
    return {**config, "rgb": rgb, "corner": corner}


def main() -> int:
    """Apply overrides, optionally edit interactively, and persist the result."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--rgb", type=parse_rgb)
    parser.add_argument("--corner", choices=CORNERS)
    parser.add_argument("--non-interactive", action="store_true")
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    config = load_config(args.config)
    if args.status:
        print(f"RGB {','.join(str(value) for value in config['rgb'])}; {config['corner']}")
        return 0
    if args.rgb is not None:
        config["rgb"] = args.rgb
    if args.corner is not None:
        config["corner"] = args.corner
    if not args.non_interactive and args.rgb is None and args.corner is None and sys.stdin.isatty():
        print("Press R/G/B to select a channel, ↑/↓ to adjust, → to cycle corner, Enter to save.")
        config = interactive_edit(config)
    save_config(args.config, config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
