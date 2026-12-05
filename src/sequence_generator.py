"""Generate unique, prefix-safe hotkey sequences for project bindings.

This module provides utilities for building collision-free key sequences from
project directory names. It handles tokenization, candidate generation, and
prefix-conflict detection.

Classes:
    SequenceGenerator: Builds unique sequences while avoiding conflicts with reserved ones.
"""

import re

from .base_component import BaseComponent


class SequenceGenerator(BaseComponent):
    """Generates prefix-safe hotkey sequences for project directory bindings.

    Takes a project name and a set of already-reserved sequences, then produces
    the shortest unique candidate that doesn't conflict with any existing binding.

    Attributes:
        min_candidate_length: Minimum length for fallback candidates (default 2).
        max_suffix_attempts: Maximum numeric suffix attempts before giving up (default 9).
    """

    def __init__(self, logger=None):
        """
        Initialize the sequence generator with debug logging.

        Args:
            logger: Debug logger instance used for entry logs.
        """
        super().__init__(logger)
        self.log_entry("sequence_generator.py_SequenceGenerator.__init__")

    def generate_sequence(self, name: str, reserved_sequences: set[str]) -> str | None:
        """Construct a prefix-safe sequence for a single project directory.

        Args:
            name: The project directory name to build a sequence from.
            reserved_sequences: Set of already-reserved sequences that must not conflict.

        Returns:
            A unique sequence string, or None if no valid sequence could be generated.
        """
        tokens = self.tokenize_name(name)
        self.log_entry(
            "sequence_generator.py_generate_sequence",
            name=name,
            token_count=len(tokens),
        )
        if not tokens:
            return None

        base = self.initial_sequence(tokens)
        slug = "".join(tokens)

        for candidate in self.candidate_sequences(base, slug):
            if not self.has_prefix_conflict(candidate, reserved_sequences):
                return candidate
        return None

    def tokenize_name(self, name: str) -> list[str]:
        """Split a directory name into alphanumeric tokens for sequence building.

        Args:
            name: The raw directory name to tokenize.

        Returns:
            List of lowercase alphanumeric tokens extracted from the name.
        """
        tokens = [token for token in re.split(r"[^A-Za-z0-9]+", name.lower()) if token]
        self.log_entry(
            "sequence_generator.py_tokenize_name",
            name=name,
            tokens_count=len(tokens),
        )
        return tokens

    def initial_sequence(self, tokens: list[str]) -> str:
        """Construct an initial sequence guess based on folder name tokens.

        For single-token names, returns the first two characters (or the full token
        if shorter). For multi-token names, concatenates the first character of each token.

        Args:
            tokens: List of alphanumeric tokens from tokenize_name().

        Returns:
            An initial sequence string derived from the tokens.
        """
        self.log_entry(
            "sequence_generator.py_initial_sequence",
            tokens_count=len(tokens),
        )
        if len(tokens) == 1:
            token = tokens[0]
            return token[:2] if len(token) > 1 else token
        return "".join(token[0] for token in tokens if token)

    def candidate_sequences(self, base: str, slug: str) -> list[str]:
        """Return candidate sequences ordered from preferred to fallback options.

        Candidates are generated in this order:
        1. The normalized base sequence (lowercased)
        2. Progressive prefixes of the slug (from min_len up to full length)
        3. Base + numeric suffixes (base2, base3, ..., base9)

        Args:
            base: The initial preferred sequence from initial_sequence().
            slug: The concatenated tokens used for fallback prefixes.

        Returns:
            Ordered list of candidate sequence strings.
        """
        self.log_entry(
            "sequence_generator.py_candidate_sequences",
            base=base,
            slug=slug,
        )
        candidates = []
        normalized_base = base.lower()

        if normalized_base:
            candidates.append(normalized_base)

        min_len = max(len(normalized_base), 2)
        for length in range(min_len, len(slug) + 1):
            candidate = slug[:length].lower()
            if candidate not in candidates:
                candidates.append(candidate)

        for suffix in range(2, 10):
            candidate = f"{normalized_base}{suffix}"
            if candidate not in candidates:
                candidates.append(candidate)

        return candidates

    def has_prefix_conflict(self, candidate: str, reserved_sequences: set[str]) -> bool:
        """Return True when the candidate overlaps with any reserved sequence.

        A conflict exists when either string is a prefix of the other (bidirectional).

        Args:
            candidate: The sequence to check for conflicts.
            reserved_sequences: Set of already-reserved sequences.

        Returns:
            True if there is a prefix conflict, False otherwise.
        """
        self.log_entry(
            "sequence_generator.py_has_prefix_conflict",
            candidate=candidate,
            reserved_count=len(reserved_sequences),
        )
        for existing in reserved_sequences:
            if candidate.startswith(existing) or existing.startswith(candidate):
                return True
        return False
