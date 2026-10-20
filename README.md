# PII-Joe

An async-first Python library for PII detection and local redaction. Decision-model bisection and extraction-model single-pass detection are separate planned contributions sharing one redaction API.

**Current milestone:** shared types, default/custom policies, redaction/restore, Exact-span propagation, and the async Detector base contract. Model adapters, bisection, windowing, evaluation, and the demo are not implemented yet. No credentials or network calls are needed for the current library.

## Development

Python 3.12+; development is pinned to 3.12.10. Install [uv](https://docs.astral.sh/uv/) and run:

```sh
uv sync --locked
uv run pytest
uv run python scripts/validate_synthetic_probes.py
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run python examples/local_redaction.py
uv build
```

Core has no runtime dependencies. `uv.lock` pins development dependencies. CI runs the same offline checks.

## Local redaction

```python
from pii_joe import Detection, ScoreProvenance, Span, redact, restore

text = "Contact Ada."
detection = Detection(text, (
    Span(8, 11, "private_person", 0.9, "exact",
         ScoreProvenance("synthetic", "item correctness", 0.9)),
))
redaction = redact(detection, threshold=0.5)
assert redaction.text == "Contact <PRIVATE_PERSON_1>."
assert restore(redaction.text, redaction) == text
```

This example supplies authored spans; it does not detect PII. `redact()` can reuse a Detection at different thresholds without model calls. `propagate(detection)` copies Exact spans to identical, case-sensitive occurrences. Overlapping intervals merge; adjacent intervals stay separate. Labels resolve by highest probability, then Category name and original offsets. Identical union values share a placeholder; conflicts resolve using the same rule across occurrences.

Keep Detections and Redactions scoped to the caller: they retain original text in memory. Their normal representations hide text and restoration values, but explicit serialization is the caller's responsibility. Mask mode uses `[REDACTED]` and retains no restoration lookup. Restore is a single replacement pass; modified/unknown placeholders are left alone.

See the [implementation plan](docs/implementation-plan.md), [default policy evidence](docs/default-policy.md), [backend gates](docs/backend-probes.md), and [access register](docs/data-and-model-access.md). Local `data/`, `results/`, environment files, and logs are ignored; do not commit raw PII or restoration tables.
