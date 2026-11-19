# Extraction spans use per-item confidence

Status: accepted, November 19, 2026. Supersedes the scoring decision in [ADR 0004](0004-clairic-list-field-confidence.md).

## Evidence

The `cloudflare/clairic-20261029` snapshot, called through OpenRouter Extractions, returns a `confidences` list for every list answer, with one score per item in the same order as `value` and `spans`. It still returns a field-level `confidence`. See [the probe fixture](../../tests/fixtures/clairic/clairic-probe.json). Liquid's `liquid/d1.2` returns `confidences` and `p_null` but no field-level `confidence`.

On the four probe texts, Clairic's per-item and field scores were close for single items (0.795 and 0.795) and differed for repeated or multiple items (0.932 and 0.633 for the repeated email). Liquid gave two copies of one repeated email different scores (0.981 and 0.740).

## Decision

Each extracted span takes its item's score from `confidences[i]`, with provenance source `item_confidence` and event `provider_list_item_confidence`. The adapter matches `value[i]`, `spans[i]` and `confidences[i]` by position and requires equal lengths. A field-level `confidence` is kept in request metadata when the model sends one. It never becomes a span score.

The per-item score is the provider's score for that item. It is not calibrated. Do not pool it with decision Category probabilities, and do not label curves built from it as calibrated without a held-out calibration study.

A list answer whose `value` is null, as Perplexity's decider models send for a category with nothing in it, counts as nothing found. Its `guess` is never read. An empty list may omit `spans` and `confidences`.

## Consequences

Results recorded before this date use field-level scores. Do not mix the two in one curve. The positional match drops the October 2026 shape, in which a value appeared once with several spans; no current snapshot returns it.
