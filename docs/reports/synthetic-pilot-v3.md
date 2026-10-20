# Authored synthetic paired pilot

Run created: 2026-10-20T20:38:37.154090+00:00. Code: `34011785a15a5d2a893ff6b2438ca5b81a387f1d`.

30 paired successful documents out of 30 requested; 60 completed cells. Six default Categories were evaluated. Annotated IP address positions are unscorable. The five reserved hard cases were excluded.

## Fixed threshold 0.5

| Method | Character recall | Over-redaction | p50 / p95 seconds | Requests |
| --- | --- | --- | --- | --- |
| decision | 87.44% | 33.79% | 1.093 / 2.262 | 201 |
| extraction | 81.39% | 2.36% | 0.337 / 0.674 | 29 |

Micro character counts use the common successful document intersection; failures and missing cells are listed below, not scored as clean negatives. Latency is one original uncached end-to-end observation per cell, including client setup/network; this pilot does not isolate cold/warm inference or establish a general latency benchmark.

## Cost, exposure and failures

| Method | Cost groups (USD) | Gold PII transmissions / equivalents | Original characters transmitted | Failures / missing |
| --- | --- | --- | --- | --- |
| decision | measured_USD: 0.00365883 | 3074 / 6.892 | 9264 | 0 / 0 |
| extraction | estimated_USD: 0.00132110 | 446 / 1.000 | 1508 | 0 / 0 |

Scorable gold: 446 characters; excluded annotated positions: 47 characters. Transmission counts include repeated visible source in context/windows and exclude synthetic markers. They do not multiply client exposure by provider-internal passes.

Cost groups preserve OpenRouter's reported USD versus Clairic's dated $0.10/M input-token estimate. Free allowances/invoices are not reconciled. Any unknown-cost attempts are explicit in the JSON summary. Observed budget proxy: USD 0.00497993; actual attempted requests: 230. Stop reason: none.

## Threshold curve

| Threshold | Decision recall / over-redaction | Extraction recall / over-redaction |
| --- | --- | --- |
| 0.0 | 89.24% / 34.68% | 100.00% / 5.32% |
| 0.1 | 89.24% / 34.68% | 98.21% / 4.43% |
| 0.2 | 89.24% / 34.68% | 87.89% / 4.33% |
| 0.3 | 89.24% / 34.68% | 86.32% / 3.15% |
| 0.4 | 89.24% / 34.68% | 86.32% / 3.15% |
| 0.5 | 87.44% / 33.79% | 81.39% / 2.36% |
| 0.6 | 84.53% / 31.63% | 71.08% / 2.27% |
| 0.7 | 76.01% / 29.06% | 71.08% / 2.27% |
| 0.8 | 34.30% / 16.26% | 63.45% / 0.99% |
| 0.9 | 19.96% / 11.82% | 44.17% / 0.30% |
| 1.0 | 4.71% / 0.10% | 0.00% / 0.00% |

The threshold grid was fixed before execution; no calibration or threshold tuning was fitted here. Decision scores are winning Category probabilities on Enclosing regions; extraction scores are shared field confidence on Exact items. Their numeric thresholds are not equivalent calibrated correctness events.

This is a small authored development pilot, not a held-out accuracy estimate. It excludes unsupported Categories and cannot establish generalization, fairness, adversarial robustness, or sparse-case scaling. Gold labels are never sent to the models. Both methods use the same text, six-Category Policy, propagation setting, and shared redaction rules. Missing/unsupported annotations are not silently scored as non-PII. No confidence intervals or model-ranking significance claims are made.

## Reproduction

See [evaluation instructions](../evaluation.md). The [manifest](../../configs/runs/synthetic-pilot-v3.json) pins code, fixtures, mapping, Policy, prompt sources, lockfile and settings. The [JSON summary](synthetic-pilot-v3.json) retains full micro counts and exposure. Per-document text-free span/request ledgers remain in ignored local results. Re-running live calls incurs new costs and may produce different outputs because hosted deployments are mutable. Resume/replay uses stored accuracy and original latency records, not fresh latency measurements.

## Span corrections versus model changes

V3 applies two implementation fixes: trim whitespace only from emitted Enclosing spans, and propagate Exact values only at word boundaries. The over-redaction improvement reflects these corrections, not an intentionally upgraded model. The returned Jev snapshot remains `typesafe/jev-1.13-20260917`; Clairic remains the mutable `clairic` identity.

To isolate the deterministic output effect, rescore the **same stored v2 outputs** with the fixes, making zero model calls. This does not replay later request-context or scheduling changes, so differences between that counterfactual and live v3 may also reflect model noise and changed protection context.

| Method | V2 recall / over-redaction | V2 outputs + fixes | Live V3 |
| --- | --- | --- | --- |
| decision | 88.57% / 35.96% | 87.44% / 33.40% | 87.44% / 33.79% |
| extraction | 81.39% / 2.36% | 81.39% / 2.36% | 81.39% / 2.36% |

The v2 report and manifest are unchanged. [Same-output rescore counts](synthetic-pilot-v3-v2-replay.json) retain every threshold. Regenerate with `uv run --all-extras python scripts/report_span_fixes.py` when the ignored v2/v3 cell caches are available.
