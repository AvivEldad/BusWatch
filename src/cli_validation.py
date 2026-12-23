"""Syntactic validators for command-line identifiers."""

import argparse


def non_empty_text(value: str) -> str:
    """Keep identifiers as text (including leading zeros), rejecting blanks."""
    cleaned = value.strip()
    if not cleaned:
        raise argparse.ArgumentTypeError("Expected a non-empty value")
    return cleaned
