# Authored paired evaluation

The first pilot evaluates both real Detectors on the same 30 authored development probes with a fixed threshold grid (0.0 to 1.0 in steps of 0.1). Five reserved hard cases remain outside tuning and this pilot. No external dataset text is used. Gold labels are used locally for scoring and are never included in model requests.

## Explicit Policy intersection

[synthetic-mapping.json](../configs/synthetic-mapping.json) maps person_name, email, phone, postal_address, account_id and date_of_birth to private_person, private_email, private_phone, private_address, account_number and private_date. This is an authored-fixture mapping, not evidence that external datasets or baselines share those semantics. The fictional customer account identifiers match our stated account-identifier Policy instruction. Private URLs and secrets are outside this six-Category pilot Policy rather than treated as fully annotated default Categories.

IP addresses have no corresponding default Category. Their annotated positions are excluded from both the gold-PII and non-PII denominators and from redacted-character counts. This does not silently label unsupported PII as benign. Other positions, including authored negatives, remain scorable under this pilot's six-Category annotation policy. The loader rejects unknown mappings, invalid slices, duplicate IDs, other sources and reserved splits.

## Metrics and failure handling

For each threshold, use the union of selected original-character spans (the same intervals covered by shared redaction). Character recall is redacted gold characters / gold characters. Over-redaction is redacted non-PII characters / non-PII characters. Aggregate integer counts before division (micro aggregation). Zero denominators stay N/A. Primary paired comparisons use the common successful document intersection; report failures and missing cells separately. Per-document counts and full span/request ledgers remain in local cell files.

Exposure intersects actual visible original source intervals from every offsite request with gold spans, including repeated contexts/windows. Known pre-transport rejections and local execution count as zero offsite transmission. Failed requests that may have reached the provider remain counted; internal model passes do not multiply client transmissions. Counts exclude synthetic markers, Policy/schema text and network encoding. Gold PII exposure covers the evaluated Category intersection, not excluded IP spans.

OpenRouter monetary costs are provider-reported USD. Runs before November 19, 2026 called Clairic through Cloudflare and recorded estimates at its dated $0.10/M input-token price. Preserve these statuses, unknown usage and provider-pass counts separately. Latencies are original uncached end-to-end samples including client setup/network; p50 is median, p95 is nearest rank. A small authored pilot does not isolate cold/warm performance or establish a general benchmark. Resume uses existing accuracy and original latency samples without new calls.

Decision choice probabilities and Clairic item confidence score different events. Clairic runs before November 19, 2026 used field confidence; do not mix the two. Curves are operating-score comparisons, not a joint calibration claim. No calibration fitting, post-hoc threshold selection, bootstrap intervals, exact-entity F1, or external-data generalization is included in this initial pilot.

## Reproducible bounded execution

Commit implementation changes first. Live runs require a clean working tree so every behavior-changing source file is pinned by the revision. Ensure ignored `.env` contains the two provider credentials and Cloudflare account ID, then:

```sh
uv sync --locked --all-extras
uv run --all-extras python scripts/run_synthetic_pilot.py --allow-offsite --max-calls 285 --stop-after-usd 0.0475
```

Defaults: 30 documents in fixed source order; decision then extraction per document; documents sequential; decision request concurrency 2; 400 total attempted-request limit; USD 0.05 combined observed-cost stop. Decision and extraction also retain per-document caps of 64 and 16 requests. There are zero automatic retries. A request reservation enforces the global call limit across methods. The cost stop combines reported/estimated amounts after responses and cannot prevent an in-flight request from exceeding it; it is not a provider-enforced cap. Unknown cost or backend failures stop further live execution. Cancelled calls propagate cancellation. Failed cells are stored, never silently dropped or auto-retried.

Each cell is atomically saved without original text or restoration tables. Its key includes the run fingerprint and original text hash. The manifest fingerprints code revision, dataset/mapping/Policy/prompt-source/lockfile hashes, model identities requested, endpoints (account-ID template only), Python/HTTPX/platform, Detector settings, propagation, threshold grid, run order, and budgets. Returned model identities are retained per request. A changed manifest cannot reuse cells; choose a new output directory. Hosted aliases remain mutable and cannot guarantee exact model reproduction.

To resume an interrupted run, keep the exact code revision and arguments and rerun the command. All cached usage is restored before new requests, so restarts cannot bypass budgets. Failed cached cells stop the run for review. The offline test proves cached success cells trigger no backend calls and changed settings are rejected. Resuming after later repository commits requires checking out the original manifest revision in a separate checkout, with a copy of the local result cache and locally supplied credentials.

After execution:

```sh
uv run --all-extras python scripts/report_synthetic_pilot.py
```

This exports only a text-free JSON summary, run manifest and Markdown report. Raw per-document ledgers remain ignored under `results/`. No secrets or account IDs belong in exported artifacts. Run new live measurements in a fresh directory; do not confuse cached replay with fresh latency observations.

## Initial stopped run and corrected repeat

The first live run (`results/synthetic-pilot-v1`, code aca046e) stopped at document 16 after the Clairic parser rejected unequal value/span counts. It completed 15 pairs, 32 cells and 114 attempts, with USD 0.00244914 in known reported/estimated usage plus one unknown-cost failed attempt. A separate one-request diagnostic on that authored repeated-value input returned one unique value with two valid occurrence spans. Its 449 input tokens imply estimated USD 0.00004490. Both outputs are retained; the diagnostic is not scored as a replacement for the failed cell.

The corrected parser validates grounded membership rather than positional alignment, with a captured repeated-value regression fixture. A fresh 30-document run uses its own code-pinned manifest under `results/synthetic-pilot-v2`. Its 285-request cap reserves the previous 114 attempts plus one diagnostic within 400 combined requests. Its USD 0.0475 observed-cost stop reserves prior known usage; the earlier failed attempt still has unknown cost, so this is not a claim of a hard all-attempt billing cap. Results from different revisions are not silently mixed.

The corrected run completed all 30 pairs / 60 cells with no failures at revision `aad799f`. It made 233 requests (204 decision, 29 extraction; the empty document makes no calls), with USD 0.005031002 in reported/estimated usage. A real resume check replayed all 60 cached cells without additional calls. At threshold 0.5: decision character recall 88.57%, over-redaction 35.96%; extraction character recall 81.39%, over-redaction 2.36%. These are development results, not held-out estimates.

The [published report](reports/synthetic-pilot-v2.md) and JSON summary keep the corrected run separate from initial attempts. To regenerate the report including historical accounting from local caches, run:

```sh
uv run --all-extras python scripts/report_synthetic_pilot.py \
  --prior-run results/synthetic-pilot-v1 \
  --diagnostic results/clairic-diagnostic-016.json
```

## Notebook

[pii_joe_demo.ipynb](../notebooks/pii_joe_demo.ipynb) now focuses on one authored email and six short code cells: detect, redact, restore, and reuse the result at different thresholds. Recorded-response setup is isolated in `notebooks/demo_support.py`. A slider adds no backend calls. Real-provider setup is reference Markdown only; Run All never loads credentials or makes hosted calls. The detailed pilot results, regression evidence, and accounting remain in the linked reports/tests rather than the beginner walkthrough. CI executes the notebook with HTTP blocked and checks restoration and zero-call threshold changes. Refresh verified offline outputs with `uv run --all-extras python scripts/check_notebook.py --write`.

## V3: implementation corrections, same model targets

The fixes were committed at `3401178` before running `synthetic-pilot-v3`: trim emitted decision spans only, and bound Exact propagation at word-character edges. The fresh run completed all 30 pairs with 230 requests and USD 0.00497993 in reported/estimated usage. Jev returned the same `typesafe/jev-1.13-20260917` snapshot. At threshold 0.5, decision recall/over-redaction were 87.44%/33.79%, and extraction remained 81.39%/2.36%.

The [v3 report](reports/synthetic-pilot-v3.md) attributes the implementation improvement separately from ordinary live-response variation: the same stored v2 decision outputs rescore from 365 to 339 excess-redacted characters after trimming, with no model calls; live v3 has 343. No upgraded model is claimed. The [counterfactual counts](reports/synthetic-pilot-v3-v2-replay.json) do not pretend to replay changed protection/scheduling. V2 reports/manifests remain unchanged. Regenerate from local caches using `uv run --all-extras python scripts/report_span_fixes.py`.

## Jev batching experiment

[The pre-registered protocol](jev-batching-protocol.md) and selected cases were committed at `c0c177d` before execution. Forty split events across 24 sentence contexts supplied the sibling test. Six leaf regions and a composed 32-sentence development input supplied descriptive combined-leaf and limit checks. All 264 planned requests completed for provider-reported USD 0.005823468, below the USD 0.02 observed stop. No reserved hard cases or external data were used.

The [results](backend-probes.md#jev-batching-probe--pre-registered-development-experiment) failed the adoption rule despite 35.07% savings per question: batching caused three prune flips versus two for repeat noise, and the largest order delta exceeded noise. Production scheduling and the single-region backend contract therefore remain unchanged. Combined-leaf agreement (6/6) and successful limit tests up to 32 questions do not override those gates. No ADR 0005 is warranted for adoption.

Reproduce the analysis (no model calls) from the ignored raw artifact with `uv run --all-extras python scripts/report_jev_batching.py`. A new live run requires explicit `--allow-offsite`, a clean committed tree, the committed case spec, a fresh `--output`, and the same pre-registered USD 0.02 stop. The script refuses to overwrite/repeat an existing raw artifact.

## Decision fan-out probe

[The pre-registered protocol](fan-out-protocol.md), the `fan_out` implementation, and the probe script were committed at `e115c83` before execution. Each of the 30 authored development documents ran three times with `typesafe/jev-1.13`: A and A′ with separate requests, and B with `fan_out=True`. All 90 cells succeeded, and every request returned `typesafe/jev-1.13-20260917`.

| Condition | Requests | Reported USD | Wall time | Recall @0.5 | Over-redaction @0.5 |
| --- | --- | --- | --- | --- | --- |
| A (separate) | 197 | 0.003581 | 30.8 s | 87.44% | 33.60% |
| A′ (separate) | 198 | 0.003602 | 30.3 s | 89.24% | 36.65% |
| B (fan-out) | 130 | 0.003230 | 19.5 s | 86.55% | 35.17% |

Fan-out made 34% fewer requests than the A/A′ mean and cost 10% less. Its redacted characters differed from A and A′ by 44.5 characters on average, against 39 characters of repeat noise between A and A′. All five gates passed, so `fan_out=True` is now the default. The recall gate passed narrowly: B's 86.55% cleared the 86.44% floor by 0.11 points. These are development results, not held-out estimates.

Rerun with `uv run --all-extras python scripts/run_fan_out_probe.py --allow-offsite --output <fresh directory>` from a clean committed tree.
