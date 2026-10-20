"""Model-free redaction and non-recursive restoration."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Literal

from .types import Detection, Span, probability

Mode = Literal["placeholder", "mask"]


@dataclass(frozen=True)
class RedactedInterval:
    start: int
    end: int
    category: str
    replacement: str


@dataclass(frozen=True, repr=False)
class Redaction:
    text: str = field(repr=False)
    mode: Mode
    intervals: tuple[RedactedInterval, ...] = field(repr=False)
    _lookup: Mapping[str, str] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_lookup", MappingProxyType(dict(self._lookup)))

    def __repr__(self) -> str:
        return f"Redaction(mode={self.mode!r}, intervals={len(self.intervals)})"


def _winner(spans: list[Span]) -> Span:
    return min(spans, key=lambda s: (-s.probability, s.category, s.start, s.end))


def redact(detection: Detection, threshold: float = 0.5, mode: Mode = "placeholder") -> Redaction:
    probability(threshold)
    if mode not in ("placeholder", "mask"):
        raise ValueError("Mode must be placeholder or mask")
    selected = sorted(
        (s for s in detection.spans if s.probability >= threshold),
        key=lambda s: (s.start, s.end, s.category),
    )
    groups: list[list[Span]] = []
    group_end = -1
    for span in selected:
        if groups and span.start < group_end:
            groups[-1].append(span)
            group_end = max(group_end, span.end)
        else:
            groups.append([span])
            group_end = span.end

    # Assign each distinct value one label, even when occurrences disagree on Category.
    labels: dict[str, list[Span]] = {}
    unions: list[tuple[int, int, str]] = []
    for group in groups:
        start, end = group[0].start, max(s.end for s in group)
        value = detection.text[start:end]
        labels.setdefault(value, []).extend(group)
        unions.append((start, end, value))

    lookup: dict[str, str] = {}
    replacements: dict[str, str] = {}
    counter = 0
    for _, _, value in unions:
        if value in replacements:
            continue
        label = _winner(labels[value]).category.upper()
        replacement = "[REDACTED]"
        if mode == "placeholder":
            while True:
                counter += 1
                replacement = f"<{label}_{counter}>"
                if replacement not in detection.text and replacement not in lookup:
                    break
            lookup[replacement] = value
        replacements[value] = replacement

    parts: list[str] = []
    intervals: list[RedactedInterval] = []
    cursor = 0
    for start, end, value in unions:
        replacement = replacements[value]
        parts.extend((detection.text[cursor:start], replacement))
        intervals.append(RedactedInterval(start, end, _winner(labels[value]).category, replacement))
        cursor = end
    parts.append(detection.text[cursor:])
    return Redaction("".join(parts), mode, tuple(intervals), lookup)


def restore(text: str, redaction: Redaction) -> str:
    if not redaction._lookup:
        return text
    pattern = "|".join(re.escape(key) for key in sorted(redaction._lookup, key=len, reverse=True))
    return re.sub(pattern, lambda match: redaction._lookup[match.group()], text)
