"""Original/submitted source maps; protected replacements never become source text."""

from dataclasses import dataclass, field

Interval = tuple[int, int]


def union_intervals(intervals: list[Interval]) -> tuple[Interval, ...]:
    merged: list[Interval] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return tuple(merged)


@dataclass(frozen=True)
class SourceSegment:
    original: Interval
    submitted: Interval
    protected: bool = False


@dataclass(frozen=True)
class SubmittedText:
    text: str = field(repr=False)
    segments: tuple[SourceSegment, ...]

    @property
    def visible_intervals(self) -> tuple[Interval, ...]:
        return tuple(s.original for s in self.segments if not s.protected)

    def submitted_interval(self, start: int, end: int) -> Interval:
        """Map an entirely visible original region to submitted offsets."""
        for segment in self.segments:
            a, b = segment.original
            if not segment.protected and a <= start < end <= b:
                offset = segment.submitted[0] - a
                return start + offset, end + offset
        raise ValueError("Region is protected or outside the submitted source map")

    def is_protected_span(self, start: int, end: int) -> bool:
        """True when a submitted span lies entirely inside one synthetic protection marker."""
        return any(
            segment.protected and segment.submitted[0] <= start < end <= segment.submitted[1]
            for segment in self.segments
        )

    def original_interval(self, start: int, end: int) -> Interval:
        """Map an entirely visible submitted span back to original offsets."""
        for segment in self.segments:
            a, b = segment.submitted
            if not segment.protected and a <= start < end <= b:
                offset = segment.original[0] - a
                return start + offset, end + offset
        raise ValueError("Returned span intersects protection or is outside the source map")


def protect_context(text: str, context: Interval, protected: tuple[Interval, ...]) -> SubmittedText:
    start, end = context
    if not 0 <= start < end <= len(text):
        raise ValueError("Invalid context interval")
    intervals = union_intervals(
        [(max(start, a), min(end, b)) for a, b in protected if a < end and b > start]
    )
    parts: list[str] = []
    segments: list[SourceSegment] = []
    cursor, submitted = start, 0
    for a, b in (*intervals, (end, end)):
        if cursor < a:
            value = text[cursor:a]
            parts.append(value)
            segments.append(SourceSegment((cursor, a), (submitted, submitted + len(value))))
            submitted += len(value)
        if a < b:
            marker = "[PII]"
            parts.append(marker)
            segments.append(SourceSegment((a, b), (submitted, submitted + len(marker)), True))
            submitted += len(marker)
        cursor = b
    return SubmittedText("".join(parts), tuple(segments))
