# Jev batching probe: pre-registered rule

Record this protocol and executable/spec before any batching probe call. It uses the 30 authored development documents only, with the six-Category pilot Policy. The five reserved hard cases are excluded. No detection algorithm, prompt threshold, or production batching API changes are adopted before reviewing this probe.

## Available cases and fixed selection

The v2 request ledger contains 47 actual split events across 24 distinct sentence contexts. There are not 40 distinct split sentences. Use 40 observed sibling events: first one per context in corpus/region order, then deeper observed splits in that order until 40. This is 80 region comparisons, with some repeated sentence contexts; treat results as development evidence, not 80 independent documents. `configs/jev-batching-probe.json` freezes the exact regions, source-visible intervals and source hashes before execution. No gold labels or observed scores are used for this selection beyond requiring an actually traversed v2 split.

Reconstruct each sibling's actual v2 submitted context from its visible original intervals, restoring `[PII]` in the complement. Both siblings must have shared the same context/protection snapshot. A/A′ use the existing adapter's exact presence request body, repeated byte-for-byte. B uses the same submitted text once in serialized JSON fields `before`, `r1`, `r2`, `after`, and two `noul` questions, each explicitly scoped to its own region with all other fields as context. B′ reverses question insertion order only; region/state order stays fixed. Measure outputs by field name, never response ordering.

For each of 40 cases: A has two separate requests, A′ repeats those two, B has one batched request and B′ swaps its questions in one request. Seed 593 counterbalances the blocks [A,A′] and [B,B′] across cases, preserving order inside each block. This controls some temporal order bias without changing the noise comparison.

For the first six eligible leaf-size regions (at most three whitespace-delimited words), reuse the already measured A presence result, add one separate Category request and one `both` request. Category agreement and presence changes are descriptive; sibling batching acceptance does not automatically authorize combined-leaf scoring. C thus adds 12 requests, not a second full set of separate presence calls.

For question limits, compose one longer input from the first 32 development sentence roots. Keep that whole composed state fixed and request one `noul` per first 1, 2, 4, 8, 16, or 32 sentence fields, repeating each size twice. This is a composed development input, not an invented claim that an existing probe document has 32 sentences. Record validity/errors/truncation, input tokens, latency and cost. These 12 requests test feasibility, not detection accuracy.

Total planned: **264 requests** (240 A/A′/B/B′ + 12 C + 12 limit tests), zero retries. Explicit `--allow-offsite` is required. The observed post-response cost stop is **USD 0.02**, not a provider-enforced cap. Unknown/invalid cost stops further requests. Raw authored request/response bodies are atomically saved under ignored results; no authorization headers or credentials are persisted.

## Fixed metrics and adoption gates

For the same 80 regions, measure mean/max absolute probability differences for A′ vs A (noise), B vs A (batching), B′ vs B (order). Report flips at:

- 0.05: below prunes, equality survives (`>=` keeps).
- 0.5: equality passes redaction (`>=`).
- 0.9: dense stopping requires strictly above (`>`).

Also report input tokens and provider-reported USD **per answered question**, not just per request. Verify rather than assume fixed overhead or savings. C records chosen-Category agreement and separate/both costs. Model identities must be recorded and consistent for primary comparisons.

Adopt sibling batching only when **all** gates pass:

1. All 40 primary cases are valid and use one returned model identity.
2. B vs A causes no more prune-threshold flips than A′ vs A.
3. B′ vs B causes no more flips at each of the three thresholds than A′ vs A, and its mean and max absolute changes are no larger than noise. This makes “no order effect beyond noise” concrete before observing results.
4. B's cost per question is at least 30% lower than A's.

Invalid or missing primary answers prevent adoption; never silently drop them and call the experiment complete. The small C subset is descriptive and does not establish a combined-leaf adoption rule. If sibling batching passes, record ADR 0005 and implement/test the expanded backend/ledger contract explicitly before using it in a new evaluation run. If it fails, retain separate production requests and report the failed gates. Do not tune the rule after observing results.
