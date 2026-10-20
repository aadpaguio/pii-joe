"""Offline demonstration with authored spans, not model output."""

from pii_joe import Detection, ScoreProvenance, Span, propagate, redact, restore

text = "Contact Ada. Ada can help."
score = ScoreProvenance("synthetic", "item correctness", 0.9)
detection = propagate(Detection(text, (Span(8, 11, "private_person", 0.9, "exact", score),)))
redaction = redact(detection)
print(redaction.text)
assert restore(redaction.text, redaction) == text
assert detection.calls == 0
