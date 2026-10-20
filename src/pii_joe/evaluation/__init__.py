"""Authored pilot data loading and character/exposure metrics."""

from .datasets import Document, GoldSpan, load_synthetic
from .metrics import CharacterCounts, character_counts, exposure

__all__ = [
    "Document",
    "GoldSpan",
    "load_synthetic",
    "CharacterCounts",
    "character_counts",
    "exposure",
]
