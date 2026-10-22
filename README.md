# PII-Joe

An async-first Python library for PII detection and local redaction. Decision-model bisection and extraction-model single-pass detection are separate planned contributions sharing one redaction API.

**Current milestone:** shared types, policies, redaction/restore, Exact-span propagation, the async Detector base contract, a live-probed OpenRouter decision backend, DecisionDetector bisection, and Clairic ExtractionDetector with sequential windows. Both paths use source-mapped protection and a text-free request ledger. The 30-document paired synthetic pilot and an interactive Jupyter demo are available; baselines, calibration, integration and the local web app remain pending. Core imports and offline tests require no credentials or network calls.

## Development

Python 3.12+; development is pinned to 3.12.10. Install [uv](https://docs.astral.sh/uv/) **0.13.4 or newer** and run:

```sh
uv sync --locked --all-extras
uv run --all-extras pytest
uv run --all-extras python scripts/validate_synthetic_probes.py
uv run --all-extras ruff check .
uv run --all-extras ruff format --check .
uv run --all-extras mypy
uv run --all-extras python examples/local_redaction.py
uv build
```

See the [TLS incident assessment](docs/tls-security.md) for the October 2026
certificate update, local upgrade steps, and the old-pip trap when creating new environments.

Core has no runtime dependencies. `uv.lock` pins development dependencies. CI runs the same offline checks.

## Local redaction

```python
from pii_joe import Detection, ScoreProvenance, Span, redact, restore

text = "Contact Ada."
detection = Detection(text, (
    Span(8, 11, "private_person", 0.9, "exact",
         ScoreProvenance("synthetic", "item correctness", 0.9)),
))
redaction = redact(detection, threshold=0.5)
assert redaction.text == "Contact <PRIVATE_PERSON_1>."
assert restore(redaction.text, redaction) == text
```

This example supplies authored spans; it does not detect PII. `redact()` can reuse a Detection at different thresholds without model calls. `propagate(detection)` copies Exact spans to identical, case-sensitive occurrences at word boundaries. Boundary checks apply at alphanumeric/underscore edges; already detected spans are retained. Overlapping intervals merge; adjacent intervals stay separate. Labels resolve by highest probability, then Category name and original offsets. Identical union values share a placeholder; conflicts resolve using the same rule across occurrences.

Keep Detections and Redactions scoped to the caller: they retain original text in memory. Their normal representations hide text and restoration values, but explicit serialization is the caller's responsibility. Mask mode uses `[REDACTED]` and retains no restoration lookup. Restore is a single replacement pass; modified/unknown placeholders are left alone.

See the [implementation plan](docs/implementation-plan.md), [default policy evidence](docs/default-policy.md), [backend gates](docs/backend-probes.md), and [access register](docs/data-and-model-access.md). Local `data/`, `results/`, environment files, and logs are ignored; do not commit raw PII or restoration tables.

## OpenRouter decision backend

Install `pii-joe[openrouter]` for hosted inference. The library reads `OPENROUTER_API_KEY` from the environment; it never loads `.env` automatically. Enable offsite execution explicitly:

```python
from pii_joe import Policy
from pii_joe.backends import OpenRouterDecisionBackend

backend = OpenRouterDecisionBackend(allow_offsite=True)
# Inside an async function:
# result = await backend.decide(text, 0, len(text), Policy.default(), question="both")
```

`decide()` scores a region in its supplied context; it does not locate spans. It makes one request with zero retries, rejects incomplete responses, and preserves the returned model ID, raw probability vector, usage, and measured USD cost when supplied. Presence and Category questions can be requested separately. Scores do not establish empirical calibration.

To repeat the three-request authored probe, create a Git-ignored `.env` containing `OPENROUTER_API_KEY`, then run:

```sh
uv run --all-extras python scripts/probe_openrouter.py --allow-offsite
```

This script alone loads `.env`. It sends three small synthetic texts, stores response bodies without HTTP headers in ignored `results/`, and stops before the next request if observed cost reaches $0.01 or is missing. This is a post-response cost check, not a provider-enforced spending cap. Live calls never run in CI. See [probe evidence](docs/backend-probes.md) for measured results and remaining gates.

## Decision bisection

`DecisionDetector(backend="jev-1.13", allow_offsite=True)` locates Enclosing spans with the working OpenRouter backend. Use `await detector.adetect(text, Policy.default())` in async code or `detector.detect(...)` otherwise. `DecisionConfig` exposes concurrency, pruning/stopping rules, request/character guards, timeout, and an optional observed cost stop. Errors propagate; incomplete runs never become clean negatives. See [algorithm, accounting and limits](docs/decision-detector.md).

Run a complete offline example with a scripted backend:

```sh
uv run --all-extras python examples/decision_fake.py
```

## Clairic extraction

Install `pii-joe[clairic]` and configure `CLOUDFLARE_ACCOUNT_ID` plus `CLOUDFLARE_AUTH_TOKEN` or `CLOUDFLARE_API_KEY` in your application's environment. `ExtractionDetector(backend="clairic", allow_offsite=True)` exposes the same async/blocking detection interface. It returns validated Exact spans from one request per fitting input/window and explicitly identifies **field-level confidence**, which is not an independent probability for each item. Truncation or invalid offsets fail; no partial successful result or silent retry is returned.

See [windowing, score semantics and limits](docs/extraction-detector.md). Run the captured synthetic fixture offline with:

```sh
uv run --all-extras python examples/extraction_replay.py
```

## Paired authored pilot

The [evaluation guide](docs/evaluation.md) describes the six-Category fixture mapping, character metrics, source-mapped exposure, run manifests, resumable cells and global budgets. Live execution is opt-in and requires a clean committed revision:

```sh
uv run --all-extras python scripts/run_synthetic_pilot.py --allow-offsite
uv run --all-extras python scripts/report_synthetic_pilot.py
```

The 30 development probes are used; five reserved hard cases are excluded. Offline tests never make live inference calls.

## Jupyter demonstration

Open [notebooks/pii_joe_demo.ipynb](notebooks/pii_joe_demo.ipynb):

```sh
uv sync --locked --all-extras
uv run --all-extras jupyter lab notebooks/pii_joe_demo.ipynb
```

The notebook follows one authored email through **detect → redact → restore** in six short code cells. Run All replays a captured synthetic response offline. A slider reuses the stored Detection with zero new model calls. Real-provider setup is shown only as reference code, and the detailed pilot report is linked separately. The replay plumbing lives in `notebooks/demo_support.py`. The notebook is saved with verified offline outputs; CI executes it with HTTP blocked and checks that threshold changes make no backend calls.

The [latest pilot report](docs/reports/synthetic-pilot-v3.md) includes all 30 pairs and separately accounts for the initial stopped run and diagnostic. Scores are not calibrated across methods; results are authored development evidence.

## Span fixes and batching evidence

Decision results trim surrounding whitespace at emission; traversal and request regions remain intact. Exact propagation checks word boundaries, so `Ann` does not spread into `Annual`. The [v3 pilot](docs/reports/synthetic-pilot-v3.md) includes a zero-call rescore of stored v2 outputs isolating these implementation fixes; v2 artifacts remain unchanged.

The [pre-registered Jev batching probe](docs/jev-batching-protocol.md) completed 264 requests. Batching saved 35.1% per question but caused three pruning flips versus two from repeat noise, so **production requests remain separate**. Full noise/order/cost and question-limit results are in [backend-probes.md](docs/backend-probes.md#jev-batching-probe--pre-registered-development-experiment). No batching ADR or backend API expansion was adopted.

## Why Jev misses PII, and what smaller chunks change

The [saved-result analysis](docs/reports/jev-misses.md) explains the v2 misses:
43 PII characters were rejected by the category step, and eight scored below
the redaction cutoff. None were lost by stopping the search too early.

The [chunk-size study](docs/reports/jev-chunks-v1.md) compares one-, two-, and
three-word settings on all 30 development documents. Smaller chunks hid less
innocent text, but they also missed more PII and required more requests. The
report includes the counts, request evidence, cost, and a paper-ready chart.

## Write category descriptions as model instructions

**Default policy v2** is available through `Policy.default(version="v2")`.
`Policy.default()` still uses v1. V2 improved Jev in the new-document test, but
reduced Clairic redaction at the same cutoff, so it has not replaced the shared default.

Jev reads each description in both its search and category questions. Clairic
reads it as a field instruction. Say what a category includes, which partial
values count, and when context is needed. Give a short invented example and a
clear exclusion. For example, a customer's city and ZIP can be part of their
private address; a city mentioned in travel notes is not automatically private.

Write these rules from your labeling guide. Never copy evaluation values into
the instructions or keep changing the wording until known failures disappear.
Check each dataset's annotation rules before choosing a policy. When you change
the descriptions, rerun both methods and record the complete policy fingerprint.
See [policy scope](docs/default-policy.md) and the [v2 comparison](docs/reports/policy-v2.md).
