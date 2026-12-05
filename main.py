"""Compatibility entry point for running phrase automation from the repository."""

from src.app import build_interceptor, main

__all__ = ["build_interceptor", "main"]


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nExiting cleanly.")
