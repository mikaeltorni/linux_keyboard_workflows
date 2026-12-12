"""Codex model choices for the Notes picker, independent of UI mechanics."""

# Fields: model ID, display label (None uses ID), aliases, effort tier count.
# Retain the first row: existing send and preset flows initially select it.
CODEX_MODELS = (
    ("gpt-6-astra", None, ("6astra", "6", "gpt-6"), 6),
    ("gpt-6.1-sol", "GPT-6.1 Sol", ("61sol", "gpt-6-sol"), 5),
    ("gpt-6-luna", "GPT-6 Luna", ("luna", "6luna"), 5),
    ("gpt-6.1-terra", "GPT-6.1 Terra", ("terra", "61terra"), 5),
    ("gpt-6.2-astra", "GPT-6.2 Astra", ("62astra",), 6),
    ("gpt-6.2-sol", "GPT-6.2 Sol", ("sol", "62sol"), 6),
    ("gpt-6.3-astra", "GPT-6.3 Astra", ("astra",), 5),
    ("gpt-5.5", None, (), 4),
    ("gpt-5.4", None, (), 4),
    ("gpt-5.4-mini", None, (), 4),
    ("gpt-5.3-codex-spark", None, (), 4),
)
