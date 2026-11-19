# Backend contract probes

Checked October 20, 2026. The OpenRouter decision probe succeeded; OpenRouter and Clairic probes succeeded; direct TypeSafe remains unprobed.

## OpenRouter / Jev

Primary documentation: [Decisions hub](https://openrouter.ai/docs/guides/community/jev) and [System One SDK compatibility](https://openrouter.ai/docs/guides/community/typesafe-sdk). We exercised **only** `POST https://openrouter.ai/api/alpha/decisions` with HTTPX 0.28.1, Python 3.12.10, Bearer authentication, and model `typesafe/jev-1.13`. This is plain HTTP, not an installed TypeSafe SDK. The separately inspected direct SDK is documented in [decision-sdk-contract.md](decision-sdk-contract.md).

Three sequential, authored synthetic inputs each asked one combined `noul` presence question and one Category `choice` question over the eight default Categories plus `none`. The response returned `model`, `answers`, `usage`, `id`, and `provider`. Every model ID was `typesafe/jev-1.13-20260917`, provider TypeSafe. Fixtures contain the exact synthetic request bodies and JSON response bodies, never authorization headers: [captured probe](../tests/fixtures/openrouter/jev-1.13-probe.json). Timestamp: 2026-10-20T18:20:27 UTC.

| Case | P(any PII) | Selected Category | Selected probability | Field confidence | Wall time (s) | USD usage.cost |
| --- | --- | --- | --- | --- | --- | --- |
| Clean negative | 0.01 | none | 1.00 | 1.00 | 0.308 | 0.000027762 |
| Email | 0.67 | private_email | 0.49 | 0.43 | 0.160 | 0.000027594 |
| Emoji / combining mark + name and email | 0.86 | private_email | 0.78 | 0.75 | 0.160 | 0.000027930 |

Observed totals: 3 actual requests, 6 questions, zero retries, 1,983 input tokens, 317 output tokens, **USD 0.000083286**. Wall time includes client setup and network; this three-case contract check is not a latency benchmark or accuracy estimate. No provider limits, timeout/rate-limit behavior, or empirical calibration were established live. Offline transport tests cover sanitized failures and consent-before-transport. No Unicode offsets are returned by a decision model; accepting Unicode state does not verify extraction offsets.

### Leaf-score convention

Freeze for the forthcoming bisection implementation: emit the winning non-`none` Category's entry from `probabilities` as the leaf probability, with event `winning_category` and source `choice_probability`. Preserve branch `noul` evidence separately. Never use `confidence` as a Category probability or multiply it by presence and claim a calibrated joint probability. Choice selects one Category even when the region contains several. An email selected at 0.49 will not pass the example 0.5 redaction threshold; contract success does not imply a good operating point.

The normalized backend supports presence-only, category-only, and combined questions. Requests encode original context once as JSON `before`/`region`/`after` strings, escaping marker-like content; instructions identify source text as data. This reduces delimiter ambiguity but does not establish adversarial robustness. No automatic retries, model fallbacks, redirects, or raw-text logging are enabled by the adapter. Errors propagate and never become a clean negative.

## Remaining gates

| Backend | Verified / pending |
| --- | --- |
| Direct TypeSafe | [Pinned SDK source](decision-sdk-contract.md) inspected; credentials, live model/usage/error envelopes unprobed. OpenRouter success does not establish direct deployment equivalence. |
| Clairic | [Cloudflare model reference](https://developers.cloudflare.com/workers-ai/models/clairic/) inspected. Replacement credentials succeeded. Empty, singleton and multi-item lists and six Python code-point/exclusive-end span pairs were observed. Field confidence is clarified in ADR 0004. Large-input truncation, multiple-pass billing, empirical score interpretation, and window limits still need verification. |

## Clairic access and successful probe

A user-provided `CLOUDFLARE_API_KEY` authenticated successfully for `GET /client/v4/accounts`; exactly one account was returned. Its ID was saved only to Git-ignored `.env` as `CLOUDFLARE_ACCOUNT_ID`. A single authored negative-text request, with all eight Categories as list-of-text fields, then received HTTP 401 / error 10000. No retries or further inference calls were made. No token values or account IDs are recorded in this document. The failure response contained no usage, so its billing is unknown rather than assumed zero.

The [Cloudflare REST setup guide](https://developers.cloudflare.com/workers-ai/get-started/rest-api/) requires an API token with Workers AI Read and Edit permissions. Listing accounts alone does not verify inference access. The token was then replaced using the dashboard's Workers AI → Use REST API → Create a Workers AI API Token flow (`CLOUDFLARE_API_KEY`; the probe also accepts `CLOUDFLARE_AUTH_TOKEN`). `scripts/probe_clairic.py --allow-offsite` loads ignored `.env`, makes at most three sequential synthetic requests, uses no retries, saves each attempt to ignored `results/`, and stops on the first error. Estimated cost uses reported input tokens at the documented $0.10/M rate; it is not an invoice measurement or provider-enforced spending cap.

After the user replaced the credential, three requests succeeded on October 20 at 18:32 UTC. [Captured authored fixtures](../tests/fixtures/clairic/cloudflare-2026-10-20-probe.json) retain the exact requests and response bodies without HTTP headers/account IDs. All eight Categories were submitted together per request, using HTTPX 0.28.1. Returned model: mutable `clairic`.

| Case | Input tokens | Schema tokens | Internal passes | Wall time (s) | Estimated USD |
| --- | --- | --- | --- | --- | --- |
| Negative | 566 | 556 | 1 | 0.347 | 0.00005660 |
| Singleton email | 563 | 556 | 1 | 0.360 | 0.00005630 |
| Emoji / combining mark + multiple emails | 569 | 556 | 1 | 0.201 | 0.00005690 |

Totals for the successful run: 3 requests, zero retries, 1,698 input tokens, zero output tokens, estimated USD 0.00016980 at the documented $0.10/M input-token price. This estimate does not deduct daily free allocation or establish invoice charges. The earlier 401 attempt is separate and had no usage; its billing remains unknown. Multiple internal passes were not exercised, so no multi-pass billing formula is established. In these single-pass responses, input tokens equal state plus schema tokens.

Every returned value matched `state[start:end]` using Python code-point indices and exclusive ends, including after an emoji and around a combining mark. All list fields returned one confidence, including empty lists; there was no `p_null` or per-item probability. [ADR 0004](adr/0004-clairic-list-field-confidence.md) preserves this distinction and constrains future calibration claims.

The negative returned `kettle` as a person (0.5284 field confidence). The mixed example also returned an email as a secret (0.1209). These errors are preserved; this probe checks contract behavior, not accuracy. No truncation was observed, but truncated/large-window behavior remains untested.

Next: implement both concrete Detectors against deterministic fakes and observed backend fixtures, preserving source mappings and separate score provenance. No further live calls are needed to repeat the offline contract checks.

## Jev batching probe — pre-registered development experiment

Checked 2026-10-20T20:43:35.566170+00:00 at code `c0c177dafde5204d1fe29b34de53bfa2301d7ee6`. The [protocol](jev-batching-protocol.md) and selected regions were committed before any probe calls. Forty real v2 split events came from 24 distinct sentence contexts within the 30 development documents; reserved hard cases were excluded. Repeated contexts mean the 80 region observations are not independent documents.

Primary complete cases: **40/40**. Actual requests: **264**, zero retries. Provider-reported USD: **0.00582347**; unknown-cost attempts: 0. The observed-cost stop was USD 0.02.

### Probability changes

| Comparison | Regions | Mean absolute ΔP | Largest ΔP | Flips @0.05 | Flips @0.5 | Flips >0.9 |
| --- | --- | --- | --- | --- | --- | --- |
| A′ vs A: repeated-request noise | 80 | 0.028250 | 0.130000 | 2 | 3 | 0 |
| B vs A: batching | 80 | 0.075875 | 0.470000 | 3 | 5 | 5 |
| B′ vs B: swapped question order | 80 | 0.023750 | 0.160000 | 0 | 1 | 0 |

Equality survives pruning at 0.05 and thresholding at 0.5; dense stopping requires strictly above 0.9. These are observed flips, not a statistical equivalence or calibration guarantee.

### Cost per answered question

| Condition | Valid requests | Questions | Input tokens / question | USD / question |
| --- | --- | --- | --- | --- |
| A | 80 | 80 | 405.88 | 0.00001705 |
| A_repeat | 80 | 80 | 405.88 | 0.00001705 |
| B | 40 | 80 | 263.54 | 0.00001107 |
| B_swap | 40 | 80 | 263.54 | 0.00001107 |
| C_category | 6 | 6 | 489.50 | 0.00002056 |
| C_both | 6 | 12 | 301.25 | 0.00001265 |

B vs A observed cost-per-question reduction: **35.07%**. The 30% gate was set before execution; fixed overhead was measured rather than assumed.

### Decision

| Pre-registered gate | Passed |
| --- | --- |
| all_40_pairs_complete_same_model | yes |
| prune_flips_no_more_than_noise | no |
| order_flips_no_more_than_noise | yes |
| order_mean_max_no_more_than_noise | no |
| cost_reduction_at_least_30_percent | yes |

**Do not adopt sibling batching.** Keep production requests separate. The pre-registered rule was not relaxed after seeing the results.

### Combined-leaf exploratory condition C

6 preselected leaf regions: Category choice agreed in **6/6**. Presence mean/max ΔP were 0.035000/0.090000; prune flips were 1 versus 1 repeat-noise flips. Cost per question was USD 0.00001875 separate versus 0.00001265 combined (reduction 32.53%). A's existing presence request was reused for the separate baseline; C added one Category and one both request per leaf. This six-region condition is descriptive, not an independent adoption test; production leaf scoring is unchanged.

### Question-count limits

One fixed longer input was composed from the first 32 development sentence roots. Every count used that same full state and asked about its first N fields, twice. Complete requested answers determine validity; absent `truncated` metadata is reported as unreported, not a measured false flag.

| Questions | Repeat | HTTP | Complete | Truncation flag | Input tokens | Seconds | USD |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 1 | 200 | yes | unreported | 995 | 0.235 | 4.179e-05 |
| 1 | 2 | 200 | yes | unreported | 995 | 0.149 | 4.179e-05 |
| 2 | 1 | 200 | yes | unreported | 1109 | 0.156 | 4.6578e-05 |
| 2 | 2 | 200 | yes | unreported | 1109 | 0.243 | 4.6578e-05 |
| 4 | 1 | 200 | yes | unreported | 1337 | 0.157 | 5.6154e-05 |
| 4 | 2 | 200 | yes | unreported | 1337 | 0.154 | 5.6154e-05 |
| 8 | 1 | 200 | yes | unreported | 1793 | 0.134 | 7.5306e-05 |
| 8 | 2 | 200 | yes | unreported | 1793 | 0.157 | 7.5306e-05 |
| 16 | 1 | 200 | yes | unreported | 2712 | 0.139 | 0.000113904 |
| 16 | 2 | 200 | yes | unreported | 2712 | 0.194 | 0.000113904 |
| 32 | 1 | 200 | yes | unreported | 4552 | 0.190 | 0.000191184 |
| 32 | 2 | 200 | yes | unreported | 4552 | 0.251 | 0.000191184 |

API capacity on this one composed input does not establish answer equivalence or justify one-request-per-document scheduling. The primary sibling/noise gates still govern adoption. Limits and score behavior may change with provider/model versions.

[Summary](reports/jev-batching-v1.json), [manifest](../configs/runs/jev-batching-v1.json), [authored fixtures](../tests/fixtures/openrouter/jev-batching-examples.json). Raw request/response bodies remain in ignored `results/jev-batching-probe.json`; authorization headers and credentials were not saved.
