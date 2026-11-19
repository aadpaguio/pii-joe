# Clairic list confidence remains field-level evidence

Status: scoring decision superseded by [ADR 0006](0006-extraction-item-confidence.md) on November 19, 2026. Originally accepted for initial adapter development, October 20, 2026. This clarifies score provenance; it does not establish empirical calibration or replace the separate-contributions decision.

## Evidence

Three successful authored synthetic requests using all eight default Categories as list-of-text fields returned `value`/`spans` arrays (parallel in these initial examples) and a single `confidence` per field. They exposed neither `p_null` nor per-item probabilities. Empty lists also carried field confidence. Exact requests and responses are in [the probe fixture](../../tests/fixtures/clairic/cloudflare-2026-10-20-probe.json). The [model reference](https://developers.cloudflare.com/workers-ai/models/clairic/) shows the same shape.

A subsequent paired-pilot diagnostic found that a repeated value can appear once in `value` with multiple occurrence spans in `spans`. See [the repeated-value fixture](../../tests/fixtures/clairic/repeated-value-probe.json). Equal lengths and positional alignment are not universal contracts. Ground every supplied span against returned values, and require each returned value to be represented by a supplied span; never search for or invent offsets.

On November 19, 2026, pii-joe moved Clairic to OpenRouter Extractions, which returned the snapshot `cloudflare/clairic-20261029`. [The new probe fixture](../../tests/fixtures/clairic/clairic-probe.json) shows two changes. Each list answer now also carries per-item `confidences` and `p_null`. A value that occurs more than once now gets a null span; Cloudflare's output schema says a span is null "when the value has no unique match in the input". The adapter still uses the field-level `confidence` and still rejects a null span. Whether to use per-item confidences is a separate decision.

## Decision

The initial Clairic adapter may attach the provider's field confidence to each emitted item's score, explicitly using provenance source `field_confidence`, event `provider_list_answer_confidence`, and its source field/request. Preserve the raw value. Every item in a field shares this evidence; it is not an independently measured probability of item correctness. Never invent per-item probabilities, fabricate `p_null`, derive presence from empty-list confidence, or silently assign certainty. Empty lists emit no spans regardless of confidence.

Field-confidence results must be identified in the API, demo, and reports. Do not pool their calibration with decision Category probabilities or label their curves as calibrated item-correctness probabilities. Confidence-based thresholding can be explored as an explicitly labeled operating score; calibration requires a separately defined target event and held-out validation. The shared Span field is named `probability` for compatibility, so provenance and this limitation must accompany any such adapter output. A future verified per-item score needs its own provenance and tests.

## Offset evidence and limits

All six emitted item/span pairs matched Python string slices with exclusive ends, including positions after a non-BMP emoji and within text containing a combining mark. The initial adapter should use Python code-point offsets without normalization and check exact slice/value agreement on every item. Mismatches fail explicitly; this small probe is not a universal guarantee across model versions. The returned model was only `clairic`, so record request date and mutable identity.

The clean negative incorrectly returned `kettle` as a person at confidence 0.5284. The multi-item example also returned an email as a secret at confidence 0.1209. Retain these outputs and do not equate successful schema validation with correct detection. No extraction Detector, confidence curves, or calibration results are delivered by this ADR.
