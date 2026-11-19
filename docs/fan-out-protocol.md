# Decision fan-out probe: pre-registered rule

Record this protocol, the `fan_out` implementation, and `scripts/run_fan_out_probe.py` in a commit before any probe call. The probe uses the 30 authored development documents and the pilot Policy from `configs/synthetic-mapping.json`. The five reserved hard cases are excluded. Exploratory fan-out runs on three Nemotron-PII documents informed the idea; they are not evidence here.

## What is tested

`DecisionConfig(fan_out=True)` asks presence and Category in one `both` request for every region of at most `max(leaf_words, dense_max_words)` words, or an indivisible region. Classification reuses that answer instead of a separate Category request. All other settings stay at their defaults, with `concurrency=2` and a per-document cap of 64 requests, as in the synthetic pilot.

## Conditions and order

For each document, run three full detections with `typesafe/jev-1.13`:

- **A**: separate requests (`fan_out=False`).
- **A′**: separate requests again, to measure repeat noise.
- **B**: `fan_out=True`.

`random.Random(593)` shuffles the order of A, A′, and B for each document. Documents run in source order. There are zero retries. The global budget is 900 attempted requests and an observed USD 0.03 stop. Explicit `--allow-offsite`, a clean committed tree, and a fresh output directory are required. Cells store offsets, counts, costs, and model identities, never document text.

## Metrics

At threshold 0.5, use the union of redacted characters per cell. Character recall and over-redaction use the existing micro-aggregated `character_counts`. Disagreement between two conditions is the size of the symmetric difference of their redacted character sets, summed over documents.

## Adoption gates

Adopt `fan_out=True` as the default only when **all** gates pass:

1. All 90 cells succeed, and every request returns one model identity.
2. B's character recall is at least `min(A, A′) − 0.01`, and B's over-redaction is at most `max(A, A′) + 0.01`.
3. B's mean disagreement with A and A′ is at most `max(1.5 × disagreement(A, A′), 0.01 × total gold characters)`.
4. B makes at most 85% of the mean A/A′ request count.
5. B's reported USD is at most 105% of the mean A/A′ USD.

Wall time is reported but is not a gate, because network latency varies. If any gate fails or a cell is missing, keep `fan_out=False` as the default and record the result.
