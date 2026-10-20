"""Literal propagation of Exact spans, with no new inference."""

from dataclasses import replace

from .types import Detection, Span


def propagate(detection: Detection) -> Detection:
    spans: dict[tuple[int, int, str], Span] = {}
    # Prefer higher score, then original evidence, then stable input order.
    for span in sorted(detection.spans, key=lambda s: (-s.probability, s.provenance.propagated)):
        spans.setdefault((span.start, span.end, span.category), span)
    for span in detection.spans:
        if span.precision != "exact":
            continue
        value = detection.text[span.start : span.end]
        cursor = 0
        while (start := detection.text.find(value, cursor)) != -1:
            candidate = replace(
                span,
                start=start,
                end=start + len(value),
                provenance=replace(span.provenance, propagated=True),
            )
            key = (candidate.start, candidate.end, candidate.category)
            existing = spans.get(key)
            if existing is None or candidate.probability > existing.probability:
                spans[key] = candidate
            cursor = start + 1  # Include overlapping literal occurrences.
    return replace(detection, spans=tuple(spans[key] for key in sorted(spans)))
