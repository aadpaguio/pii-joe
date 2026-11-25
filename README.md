# PII-Joe

PII-Joe is a Python library that finds personal information (PII) in text and replaces it with placeholders on your machine. You can restore the original text from the placeholders later.

The library finds PII in two ways. Both ways use the same redaction API.

- **Decision bisection** asks a decision model, such as Jev on OpenRouter, whether a region contains PII. It divides the region until it locates the spans.
- **Single-pass extraction** asks an extraction model, Cloudflare Clairic, to return the PII values and their offsets in one request.

The library is async first. The core has no runtime dependencies. Core imports and offline tests need no credentials and make no network calls.

## Status

These parts work now:

- Shared types, policies, redaction, and restore
- Propagation of Exact spans to identical occurrences
- The async Detector base contract
- `DecisionDetector` with a live-probed OpenRouter decision backend
- `ExtractionDetector` with Clairic and sequential windows
- A paired synthetic pilot on 30 documents
- An interactive Jupyter demo

Both detectors use source-mapped protection. Both keep a request ledger that contains no text.

These parts are not done: baselines, calibration, integration, and the local web app.

For the plan and the evidence behind it, read the [implementation plan](docs/implementation-plan.md), [default policy evidence](docs/default-policy.md), [backend gates](docs/backend-probes.md), and [access register](docs/data-and-model-access.md).

## Install and check

You need Python 3.12 or newer. Development uses Python 3.12.10.

1. Install [uv](https://docs.astral.sh/uv/) **0.13.4 or newer**.
2. Run these commands from the repository root:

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

CI runs the same offline checks. `uv.lock` pins the development dependencies.

The October 2026 certificate update changed TLS setup. Read the [TLS incident assessment](docs/tls-security.md) before you create a new environment. It gives the local upgrade steps and explains the old-pip trap.

## Redact and restore text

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

This example supplies the spans by hand. It does not detect PII.

- You can call `redact()` again on the same Detection with a different threshold. This makes no model calls.
- `propagate(detection)` copies Exact spans to identical, case-sensitive occurrences at word boundaries. It checks boundaries at letter, digit, and underscore edges. Spans that were already detected stay.
- Overlapping intervals merge. Adjacent intervals stay separate.
- The label with the highest probability wins. Ties go to the Category name, then to the original offsets. The same rule applies to every occurrence.
- Identical values in the merged result share one placeholder.

### Keep redaction data private

Detections and Redactions keep the original text in memory, so keep them inside the caller's scope. Their normal representations hide the text and the restoration values. If you serialize them, you are responsible for that data.

Mask mode writes `[REDACTED]` and keeps no restoration lookup. `restore()` does one replacement pass. It leaves changed or unknown placeholders as they are.

Do not commit raw PII or restoration tables. Git ignores local `data/`, `results/`, environment files, and logs.

## Score regions with a decision model

Install `pii-joe[openrouter]`. The library reads `OPENROUTER_API_KEY` from the environment. It never loads `.env` automatically. You must enable offsite execution explicitly:

```python
from pii_joe import Policy
from pii_joe.backends import OpenRouterDecisionBackend

backend = OpenRouterDecisionBackend(allow_offsite=True)
# Inside an async function:
# result = await backend.decide(text, 0, len(text), Policy.default(), question="both")
```

The default model is `typesafe/jev-1.13`. Pass `model=` to use a different OpenRouter decision model. The [decision model lineup](docs/adr/0005-decision-model-lineup.md) lists the models we compare.

`decide()` scores one region in its context. It does not locate spans. Each call makes one request with zero retries and rejects incomplete responses. It keeps the returned model ID, the raw probability vector, the usage, and the measured USD cost when the provider reports it. You can ask the presence question and the Category question separately. The scores are not empirically calibrated.

### Repeat the authored probe

1. Put `OPENROUTER_API_KEY` in a `.env` file. Git ignores this file.
2. Run the probe:

```sh
uv run --all-extras python scripts/probe_openrouter.py --allow-offsite
```

Only this script loads `.env`. It sends three small synthetic texts and saves the response bodies, without HTTP headers, in `results/`. Before each request, it stops if the observed cost reached $0.01 or is missing. This is a check after each response, not a spending cap from the provider. CI never makes live calls. The [probe evidence](docs/backend-probes.md) gives the measured results and the remaining gates.

## Locate spans with decision bisection

`DecisionDetector(backend="jev-1.13", allow_offsite=True)` locates Enclosing spans with the OpenRouter backend. In async code, call `await detector.adetect(text, Policy.default())`. In other code, call `detector.detect(...)`.

`DecisionConfig` sets concurrency, pruning and stopping rules, request and character guards, the timeout, and an optional stop on observed cost. Errors propagate. An incomplete run never becomes a clean negative. Read [algorithm, accounting and limits](docs/decision-detector.md) for details.

To run a complete offline example with a scripted backend:

```sh
uv run --all-extras python examples/decision_fake.py
```

## Extract spans with Clairic

1. Install `pii-joe[clairic]`.
2. Set `OPENROUTER_API_KEY` in your application's environment. Clairic runs through OpenRouter's extraction endpoint, with the same key as Jev.
3. Create `ExtractionDetector(backend="clairic", allow_offsite=True)`.

The extraction detector has the same async and blocking interface as the decision detector. It sends one request for each input or window that fits, and it returns validated Exact spans.

Each span's score is the model's confidence for that item, labeled `item_confidence`. It is not calibrated. To use Liquid's d1.2 instead, pass `ExtractionDetector(ClairicBackend(model="liquid/d1.2", allow_offsite=True), allow_offsite=True)`. If the input is truncated or an offset is invalid, the call fails. The detector never returns a partial result and never retries silently. Read [windowing, score semantics and limits](docs/extraction-detector.md) for details.

To replay the captured synthetic fixture offline:

```sh
uv run --all-extras python examples/extraction_replay.py
```

## Run the paired pilot

The pilot compares both methods on the 30 development probes. It excludes the five reserved hard cases. The [evaluation guide](docs/evaluation.md) describes the six-Category fixture mapping, character metrics, source-mapped exposure, run manifests, resumable cells, and global budgets.

Live runs are opt-in. Commit all changes before you start one:

```sh
uv run --all-extras python scripts/run_synthetic_pilot.py --allow-offsite
uv run --all-extras python scripts/report_synthetic_pilot.py
```

Offline tests never make live inference calls.

The [latest pilot report](docs/reports/synthetic-pilot-v3.md) includes all 30 pairs. It reports the first run, which stopped early, and the diagnostic separately. Scores are not calibrated across methods. The results are authored development evidence.

## Try the Jupyter demo

```sh
uv sync --locked --all-extras
uv run --all-extras jupyter lab notebooks/pii_joe_demo.ipynb
```

[The notebook](notebooks/pii_joe_demo.ipynb) follows one authored email through **detect → redact → restore** in six short code cells. Run All replays a captured synthetic response offline. A slider reuses the stored Detection and makes zero new model calls. The real-provider setup appears only as reference code, and the notebook links to the detailed pilot report.

`notebooks/demo_support.py` holds the replay code. The notebook is saved with verified offline outputs. CI runs it with HTTP blocked and checks that threshold changes make no backend calls.

## What the experiments showed

### Span fixes

Decision results trim surrounding whitespace when they are emitted. Traversal and request regions do not change. Exact propagation checks word boundaries, so `Ann` does not spread into `Annual`. The [v3 pilot](docs/reports/synthetic-pilot-v3.md) rescored the stored v2 outputs with zero calls to isolate these fixes. The v2 artifacts are unchanged.

### Batching

**Different regions stay in separate requests.** The [pre-registered Jev batching probe](docs/jev-batching-protocol.md) completed 264 requests. Batching two regions saved 35.1% per question, but it caused three pruning flips where repeat noise caused two. The full noise, order, cost, and question-limit results are in [backend-probes.md](docs/backend-probes.md#jev-batching-probe--pre-registered-development-experiment).

**One region's two questions now share a request.** With `fan_out=True`, the default, presence and Category for the same region go in one request. The [pre-registered fan-out probe](docs/fan-out-protocol.md) passed all five gates, with 34% fewer requests and 10% lower cost. The results are in [evaluation.md](docs/evaluation.md#decision-fan-out-probe).

### Nemotron-PII smoke comparison

The [smoke comparison](docs/nemotron-smoke-comparison.md) ran pii-joe, Clairic, Presidio and a prompted LLM on three Nemotron-PII documents. Nemotron labels every URL as PII, so we added a general `url` Category. pii-joe then found every gold span. The free Nemotron LLM failed on ignored reasoning settings and inexact copying, and `meta/muse-ember` worked. Clairic must be scored at threshold 0, because its scores are per field.

### Why Jev misses PII

The [saved-result analysis](docs/reports/jev-misses.md) explains the v2 misses. The category step rejected 43 PII characters, and eight more scored below the redaction cutoff. Early stopping lost none.

### Smaller chunks

The [chunk-size study](docs/reports/jev-chunks-v1.md) compares one-, two-, and three-word chunks on all 30 development documents. Smaller chunks hid less innocent text. They also missed more PII and needed more requests. The report gives the counts, request evidence, cost, and a paper-ready chart.

## Write category descriptions as model instructions

**Default policy v2** is available through `Policy.default(version="v2")`. `Policy.default()` still uses v1. V2 improved Jev on the new-document test but reduced Clairic redaction at the same cutoff, so it has not replaced the shared default.

Each model reads the descriptions differently. Jev reads each description in its search question and in its category question. Clairic reads it as a field instruction.

A good description says what the category includes, which partial values count, and when context is needed. It gives a short invented example and a clear exclusion. For example, a customer's city and ZIP code can be part of their private address. A city in travel notes is not automatically private.

Write these rules from your labeling guide. Never copy evaluation values into the instructions. Never keep changing the wording until known failures disappear. Check the annotation rules of each dataset before you choose a policy. When you change the descriptions, run both methods again and record the complete policy fingerprint. Read [policy scope](docs/default-policy.md) and the [v2 comparison](docs/reports/policy-v2.md) for details.
