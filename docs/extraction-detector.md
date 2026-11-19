# ExtractionDetector behavior and limits

Implemented October 20, 2026. Moved from Cloudflare's endpoint to OpenRouter Extractions on November 19, 2026. The production adapter is checked offline against the captured live Clairic responses, and windowing is verified with deterministic fakes. No paired live accuracy or window-limit claim is made yet.

## API and installation

Install `pii-joe[clairic]` for HTTP inference. Core imports and fake-backend detection work without HTTP dependencies. Applications load credentials; importing the library never loads `.env`. The backend reads `OPENROUTER_API_KEY`. The key can also be passed directly to `ClairicBackend`, and `model` defaults to `cloudflare/clairic`.

```python
from pii_joe import ExtractionConfig, ExtractionDetector, Policy, redact

detector = ExtractionDetector(
    backend="clairic", allow_offsite=True,
    config=ExtractionConfig(window_characters=4000, overlap_characters=512, max_calls=100),
)
# In an async function:
# detection = await detector.adetect(text, Policy.default())
# redaction = redact(detection, threshold=0.5)
```

The blocking wrapper is `detect()`. In an existing event loop, use `await adetect()`. A normalized `ExtractionBackend` object can replace the string backend; hosted backends require explicit consent at both layers. The [fixture replay example](../examples/extraction_replay.py) demonstrates detection/redaction/restore offline.

## Provider normalization

`ClairicBackend.extract()` submits all Policy Categories together as list-of-text fields through OpenRouter's fixed extraction endpoint, `https://openrouter.ai/api/alpha/extractions`. OpenRouter routes Clairic to Cloudflare. One invocation makes one HTTP request with no retries, redirects, model fallbacks, or raw-input logging. Request errors are sanitized; a missing key fails before transport.

The adapter requires a response with no `error`, an explicit boolean truncation flag, nonempty returned model identity, every requested field, list types, grounded value/span collections, and finite field confidence in [0,1]. Each value must be a nonempty string. Every supplied span must match one returned value at valid Python code-point offsets with an exclusive end, and every returned value must have a supplied matching span. Repeated values may be deduplicated in `value` while `spans` lists all occurrences, so positional array alignment is not assumed. Since the `clairic-20261029` snapshot, Clairic returns a null span when a value "has no unique match in the input", per Cloudflare's output schema. A repeated value therefore fails the response. It never normalizes Unicode, searches for a replacement occurrence when offsets disagree, or turns a scalar `guess`/null result into detected PII. Unexpected or incomplete responses fail explicitly. Empty lists emit no spans.

Every Clairic item gets Exact precision and the **shared field confidence**, tagged `field_confidence` / `provider_list_answer_confidence`, with source field, OpenRouter generation ID, and local request ordinal. This is not an independently scored item-correctness probability. [ADR 0004](adr/0004-clairic-list-field-confidence.md) governs its use: do not pool calibration with decision choice scores or claim calibrated item-probability curves. The shared `Span.probability` name is retained for compatibility; consumers must inspect provenance. Empty-list confidences are retained separately in request metadata and never interpreted as PII presence.

## Sequential windows, propagation, and offsets

A fitting nonempty input produces one request; empty input produces zero. Longer inputs use fixed original-character windows with overlap. All fields are submitted together for each actual window request. Windows are processed sequentially so earlier discoveries can protect later submissions. Windows whose source is already entirely protected are skipped and counted in settings. Request counts reflect actual backend invocations, not planned windows or provider-internal passes.

After each successful response, identical case-sensitive occurrences at word boundaries of discovered Exact values are protected in later windows, independently of the redaction threshold and the output propagation option. Source maps replace protected source intervals with `[PII]`, track which submitted characters are synthetic, and map new visible spans back to original offsets. A returned span that intersects synthetic protection is an explicit failure, not a guessed original entity. Literal `[PII]` in original input remains ordinary visible source data until independently detected. Replacement may change submitted length; windows are sized in original characters, so this does not establish provider token fit.

Output `propagate=True` adds identical, case-sensitive Exact occurrences at word boundaries globally and preserves score provenance. With `propagate=False`, only directly emitted spans remain in the output; internal protection still suppresses later transmissions of identical known values. Thus an occurrence protected before its later window will not be independently emitted in the disabled ablation. This scheduling/protection convention must be disclosed in propagation comparisons.

Deduplicate identical `(start, end, category)` results using the highest probability, preferring direct evidence on ties, then stable request order. Retain distinct overlapping Categories. Request records retain all normalized direct item evidence before deduplication; the final span identifies the selected evidence. Propagation preserves the source request and marks copied occurrences. Protection means a later window normally cannot re-score a previously discovered value; include that limitation when interpreting overlap and score effects.

Overlap can recover values crossing a seam, but cannot guarantee recovery of arbitrarily long entities. False or partial Exact predictions may also protect context needed for later discoveries. These are evaluation targets, not solved accuracy guarantees.

## Usage, exposure, and failures

The shared text-free `Detection.requests` ledger records each extraction window's visible original source intervals, protected-context character count, status, model identity, generation ID, input/output tokens, field confidences, normalized spans, reported cost, and provider passes. Sum `offsite_original_characters` over requests for repeated source transmissions. Provider passes are internal work and do not multiply client transmissions. Character counts exclude schema/instructions and JSON/network encoding; see the [decision ledger explanation](decision-detector.md).

Cost is OpenRouter's reported `usage.cost` in USD, marked **measured**. Missing cost remains unknown. On November 19, 2026 a short authored text used 11,800 input tokens and 6 provider passes and cost $0.00118, the same tokens as a direct Cloudflare call. The October 20 fixtures used about 566 tokens and 1 pass. Original research evidence is in [backend-probes.md](backend-probes.md).

Truncated responses retain available usage metadata but expose no usable spans. The Detector rejects truncation immediately with zero automatic retries; it does not shrink windows silently. `ExtractionFailure.requests` retains prior successful attempts and the failed attempt; no partial successful Detection is returned. Backend failures that may have reached the provider conservatively count as exposure. Explicit pre-transport rejection uses `not_sent` and zero exposure. External cancellation propagates and does not return a partial Detection/ledger. Unknown usage on malformed failures is not silently treated as free.

| Setting | Default | Meaning |
| --- | --- | --- |
| `window_characters` | 4,000 | Original-character window size; not a measured token limit |
| `overlap_characters` | 512 | Original-character overlap; must be smaller than the window |
| `max_calls` | 1,000 | Stop before the next request would exceed this budget |
| `timeout_seconds` | 30 | Deadline per request |
| `max_cost` | None | Optional observed cost stop after a successful response |
| `cost_currency` | USD | Required currency when enabling cost stop |

Configuration, propagation, planned-window count, and skipped protected-window count are recorded in settings. The cost stop is a post-response control, not a provider-enforced cap; one request may cross it. With cost stopping enabled, unknown/mixed-currency usage fails explicitly. Each concurrent detection run owns independent windows, protection, and lookup state.

Next: a bounded paired authored evaluation using explicit fixture-to-policy mappings, character metrics, real Detector calls, run manifests, and source-mapped exposure. Do not use the five reserved hard cases for tuning.
