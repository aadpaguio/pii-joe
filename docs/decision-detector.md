# DecisionDetector behavior and limits

Implemented October 20, 2026. Algorithm verification uses deterministic scripted backends and offline transport fixtures. No live bisection accuracy or latency claim is made yet.

## API

```python
from pii_joe import DecisionConfig, DecisionDetector, Policy, redact

# The application must load its environment; the library does not load .env.
detector = DecisionDetector(
    backend="jev-1.13", allow_offsite=True,
    config=DecisionConfig(concurrency=4, max_calls=100),
)
# In an async function:
# detection = await detector.adetect(text, Policy.default())
# redaction = redact(detection, threshold=0.5)
```

A normalized `DecisionBackend` object can replace the string backend. Hosted execution needs consent at both the Detector and backend; a string backend passes the consent to its OpenRouter adapter automatically. `detect()` is the blocking wrapper; inside a running event loop use `await adetect()`. The offline [scripted example](../examples/decision_fake.py) makes no inference calls.

## Scheduling and stopping

Whitespace-delimited nonempty runs define words. Sentence roots end after terminal punctuation at a run's end, a newline, or the last run; common titles (`Dr.`, etc.) are exempt. Every character, including surrounding whitespace, keeps its original position. An email, URL, decimal, or other unbroken run is never split internally. This is a deterministic heuristic, not a multilingual sentence tokenizer; abbreviations, scripts without spaces, and long indivisible runs limit localization. Tree regions and requests retain whitespace; emitted Enclosing spans trim leading/trailing whitespace, preserving separators during redaction.

Each breadth-first wave asks presence for its current regions. Presence below 0.05 prunes; equality survives. Regions of at most three words are classified. By default (`fan_out=True`), any region of at most eight words, or an indivisible one, asks presence and Category in one `both` request, so classification reuses that answer. With `fan_out=False`, each classified region gets a separate Category-choice request. Otherwise split at the whitespace boundary closest to the character midpoint, breaking ties toward the earlier boundary. For parents of at most eight words, if **both** child presence probabilities are strictly above 0.9, classify the parent once. Otherwise reuse those child results for pruning, leaf classification, or further splitting. No child presence result is queried twice.

A `none` winner emits nothing. A winning Category emits one Enclosing span using its choice-vector probability, not provider confidence or a product with parent presence. The request ledger separately retains branch probabilities, Category vectors, returned model identities, and request IDs. `none` is reserved for decision policies. Enclosing results never propagate as Exact values, so the shared propagation option currently leaves this Detector's spans unchanged.

All requests in a wave use a fixed protection snapshot. Choice discoveries are incorporated before the next wave's payloads are built. Concurrency permits can delay a queued request but do not change that snapshot; same-wave calls cannot benefit from later completions. Results and ledger order are deterministic even when completion order differs. The concurrency limit applies per detection run; two concurrent runs each have their own semaphore and state.

## Protection, offsets, and exposure

Previously discovered Enclosing intervals become `[PII]` in subsequent sentence contexts, regardless of the later redaction threshold. Source maps distinguish synthetic markers from original characters, including literal marker-like input. Query regions must remain entirely visible and map to submitted offsets; protected content is never traversed as a fresh region. Submitted context uses the OpenRouter adapter's escaped JSON `before`/`region`/`after` representation, which sends source context once. No normalization or case folding occurs.

`Detection.requests` is a text-free ledger with original region/context intervals, visible source intervals, submitted context character count, scores, usage, cost, status, and offsite flag. Each normalized backend invocation must make one request with zero hidden retries. For an offsite request, `offsite_original_characters` counts the visible original source characters; sum it across requests to include repeats. This excludes synthetic placeholders, schema/instructions, and JSON escaping overhead. Original source interval references permit later intersection with gold spans; they are not new text copies. `submitted_characters` counts protected context string characters before JSON encoding. It is not a network-byte or token count.

Errors raise `DecisionFailure` with `.requests`; partial results are never returned as a successful Detection. Failed or cancelled invocations that may have reached a hosted provider remain in the ledger. Explicit backend pre-transport failures carry status `not_sent` and zero offsite exposure. Unstarted queued tasks create no ledger entry. External cancellation propagates as `asyncio.CancelledError` after child requests are cancelled and drained; it does not return a partial Detection or ledger. Unknown monetary usage stays unknown rather than becoming zero. No original text or backend error bodies are included in failure messages.

## Recorded defaults and budgets

| Setting | Default | Meaning |
| --- | --- | --- |
| `pruning_threshold` | 0.05 | Discovery threshold, separate from redaction |
| `leaf_words` | 3 | Maximum word count for a normal leaf |
| `dense_max_words` | 8 | Largest parent eligible for dense stopping |
| `dense_threshold` | 0.9 | Both halves must strictly exceed it |
| `concurrency` | 4 | Maximum in-flight calls per run |
| `timeout_seconds` | 30 | Per-invocation deadline; cancellation is propagated |
| `max_calls` | 1,000 | Reject a wave that would exceed the request budget |
| `max_sentence_characters` | 16,000 | Preflight character guard, not a measured backend token limit |
| `max_cost` | None | Optional observed cost stop after each completed wave |
| `cost_currency` | USD | Required currency when enabling the cost stop |
| `fan_out` | True | Regions of at most `max(leaf_words, dense_max_words)` words, or indivisible, ask presence and Category in one `both` request; classification reuses that answer. Adopted after the [fan-out probe](evaluation.md#decision-fan-out-probe) |

Configuration plus the propagation option is recorded in `Detection.settings`. Oversized roots fail before any calls; no context clipping or fallback splitting occurs. Schema/token limits still depend on the backend and policy; the character guard cannot establish token fit. No retries are performed by the OpenRouter adapter. The optional cost stop is not a hard spending cap: a whole wave is already launched before its costs arrive. With a cost stop enabled, missing or mixed-currency usage stops execution explicitly. Otherwise total cost remains unknown when any component is unknown; measured/estimated statuses remain distinct.

Next: implement Clairic extraction and windowing, then a paired authored pilot with measured character metrics and source-mapped exposure. The synthetic bisection tests do not establish live-model accuracy, empirical calibration, or the motivating sparse-case call scaling.
