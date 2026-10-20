"""Character-union metrics and source-mapped exposure, with explicit N/A ratios."""

from collections.abc import Iterable
from dataclasses import asdict, dataclass

from ..offsets import Interval, union_intervals
from ..types import Detection, RequestRecord, probability
from .datasets import Document


def intersection_size(left: Iterable[Interval], right: Iterable[Interval]) -> int:
    a, b = union_intervals(list(left)), union_intervals(list(right))
    i = j = total = 0
    while i < len(a) and j < len(b):
        total += max(0, min(a[i][1], b[j][1]) - max(a[i][0], b[j][0]))
        if a[i][1] <= b[j][1]:
            i += 1
        else:
            j += 1
    return total


def size(intervals: Iterable[Interval]) -> int:
    return sum(b - a for a, b in union_intervals(list(intervals)))


def ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


@dataclass(frozen=True)
class CharacterCounts:
    gold: int
    non_pii: int
    true_redacted: int
    excess_redacted: int

    def metrics(self) -> dict[str, int | float | None]:
        return {
            **asdict(self),
            "character_recall": ratio(self.true_redacted, self.gold),
            "over_redaction": ratio(self.excess_redacted, self.non_pii),
        }


def character_counts(document: Document, detection: Detection, threshold: float) -> CharacterCounts:
    probability(threshold)
    if detection.text != document.text:
        raise ValueError("Detection and gold must address identical original text")
    gold = union_intervals([(span.start, span.end) for span in document.gold_spans])
    excluded = union_intervals(list(document.excluded))
    redacted = union_intervals(
        [(span.start, span.end) for span in detection.spans if span.probability >= threshold]
    )
    # Unscorable positions are removed from BOTH PII and non-PII counts.
    gold_size = size(gold) - intersection_size(gold, excluded)
    true_redacted = intersection_size(redacted, gold)
    # Gold and exclusions are disjoint in normalized pilot data; validate rather than guess.
    if intersection_size(gold, excluded):
        raise ValueError("Scorable gold overlaps excluded annotations")
    redacted_size = size(redacted) - intersection_size(redacted, excluded)
    return CharacterCounts(
        gold_size,
        len(document.text) - size(excluded) - gold_size,
        true_redacted,
        redacted_size - true_redacted,
    )


def exposure(
    document: Document, requests: tuple[RequestRecord, ...]
) -> dict[str, int | float | None]:
    gold = [(span.start, span.end) for span in document.gold_spans]
    original = pii = calls = 0
    for record in requests:
        if record.offsite and record.status != "not_sent":
            calls += 1
            original += record.original_characters
            pii += intersection_size(record.visible_intervals, gold)
    return {
        "offsite_requests": calls,
        "original_characters_transmitted": original,
        "gold_pii_characters_transmitted": pii,
        "document_equivalents": ratio(original, len(document.text)),
        "gold_pii_equivalents": ratio(pii, size(gold)),
    }
