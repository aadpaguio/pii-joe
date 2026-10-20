# Authored synthetic paired pilot

Run created: 2026-10-20T19:05:40.886156+00:00. Code: `aad799f9041ff469ce316b8ce29b2d66a29ea2bf`.

30 paired successful documents out of 30 requested; 60 completed cells. Six default Categories were evaluated. Annotated IP address positions are unscorable. The five reserved hard cases were excluded.

## Fixed threshold 0.5

| Method | Character recall | Over-redaction | p50 / p95 seconds | Requests |
| --- | --- | --- | --- | --- |
| decision | 88.57% | 35.96% | 0.992 / 2.252 | 204 |
| extraction | 81.39% | 2.36% | 0.321 / 0.503 | 29 |

Micro character counts use the common successful document intersection; failures and missing cells are listed below, not scored as clean negatives. Latency is one original uncached end-to-end observation per cell, including client setup/network; this pilot does not isolate cold/warm inference or establish a general latency benchmark.

## Cost, exposure and failures

| Method | Cost groups (USD) | Gold PII transmissions / equivalents | Original characters transmitted | Failures / missing |
| --- | --- | --- | --- | --- |
| decision | measured_USD: 0.00370990 | 3074 / 6.892 | 9215 | 0 / 0 |
| extraction | estimated_USD: 0.00132110 | 446 / 1.000 | 1508 | 0 / 0 |

Scorable gold: 446 characters; excluded annotated positions: 47 characters. Transmission counts include repeated visible source in context/windows and exclude synthetic markers. They do not multiply client exposure by provider-internal passes.

Cost groups preserve OpenRouter's reported USD versus Clairic's dated $0.10/M input-token estimate. Free allowances/invoices are not reconciled. Any unknown-cost attempts are explicit in the JSON summary. Observed budget proxy: USD 0.00503100; actual attempted requests: 233. Stop reason: none.

## Threshold curve

| Threshold | Decision recall / over-redaction | Extraction recall / over-redaction |
| --- | --- | --- |
| 0.0 | 90.36% / 39.01% | 100.00% / 5.32% |
| 0.1 | 90.36% / 39.01% | 98.21% / 4.43% |
| 0.2 | 90.36% / 39.01% | 87.89% / 4.33% |
| 0.3 | 90.36% / 39.01% | 86.32% / 3.15% |
| 0.4 | 90.36% / 39.01% | 86.32% / 3.15% |
| 0.5 | 88.57% / 35.96% | 81.39% / 2.36% |
| 0.6 | 87.67% / 32.22% | 71.08% / 2.27% |
| 0.7 | 72.65% / 29.85% | 71.08% / 2.27% |
| 0.8 | 41.70% / 21.48% | 63.45% / 0.99% |
| 0.9 | 20.63% / 11.92% | 44.17% / 0.30% |
| 1.0 | 4.48% / 1.18% | 0.00% / 0.00% |

The threshold grid was fixed before execution; no calibration or threshold tuning was fitted here. Decision scores are winning Category probabilities on Enclosing regions; extraction scores are shared field confidence on Exact items. Their numeric thresholds are not equivalent calibrated correctness events.

This is a small authored development pilot, not a held-out accuracy estimate. It excludes unsupported Categories and cannot establish generalization, fairness, adversarial robustness, or sparse-case scaling. Gold labels are never sent to the models. Both methods use the same text, six-Category Policy, propagation setting, and shared redaction rules. Missing/unsupported annotations are not silently scored as non-PII. No confidence intervals or model-ranking significance claims are made.

## Reproduction

See [evaluation instructions](../evaluation.md). The [manifest](../../configs/runs/synthetic-pilot-v2.json) pins code, fixtures, mapping, Policy, prompt sources, lockfile and settings. The [JSON summary](synthetic-pilot-v2.json) retains full micro counts and exposure. Per-document text-free span/request ledgers remain in ignored local results. Re-running live calls incurs new costs and may produce different outputs because hosted deployments are mutable. Resume/replay uses stored accuracy and original latency records, not fresh latency measurements.

## Prior stopped run and diagnostic

The first run stopped on the older parser's repeated-value contract rejection. Its [summary](synthetic-pilot-initial-incomplete.json) and [manifest](../../configs/runs/synthetic-pilot-initial-incomplete.json) remain separate. The diagnostic is preserved as a synthetic regression fixture and was not substituted into the failed evaluation cell.

Across prior run, diagnostic and corrected run: **348 attempts**, **USD 0.007525042 in known reported/estimated usage**, plus 1 earlier unknown-cost attempt. Results above use only the corrected run. Cached replay added no calls.
