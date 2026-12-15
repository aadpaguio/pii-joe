# PII-Joe

PII-Joe is a lightweight Python library for detecting and redacting personally identifiable information (PII) using **System One models (S1Ms)**. It is designed as a plug-and-play layer for text pipelines (chats, RAG, analytics, and logging).

PII-Joe supports both classes of S1Ms available through OpenRouter—**extraction models (recommended)** and **choice models**—behind a single async-first API, with local pseudonymization, masking, and restoration. **For most workloads, use an extraction model (`ExtractionDetector`)**: in our benchmarks they match LLM-level recall with ~7x lower latency, near-zero over-redaction, and a fraction of the cost of choice-model bisection.

---

## Installation

Requires Python 3.12+.

```sh
git clone https://github.com/aadpaguio/pii-joe.git
cd pii-joe
pip install -e .
```

Or with [`uv`](https://docs.astral.sh/uv/):

```sh
uv sync
```

Set your OpenRouter API key before running live detection (PII-Joe never loads `.env` automatically and requires `allow_offsite=True` before sending text over the network):

```sh
export OPENROUTER_API_KEY="your-key-here"
```

---

## Quick Start

PII-Joe splits the workflow into **detection** (calling an S1M to locate candidate spans and probabilities) and **redaction** (replacing spans locally with placeholders or `[REDACTED]`).

```python
from pii_joe import ExtractionDetector, Policy, redact, restore

text = (
    "Hi, this is James Bond. Call 617-007-0142 or email "
    "jb@mail.com; card ending in 0007 was charged twice."
)

# 1. Detect PII with an extraction S1M (recommended)
detector = ExtractionDetector(backend="liquid/d1.2", allow_offsite=True)
detection = detector.detect(text, Policy.default())
# In async code, use: detection = await detector.adetect(text, Policy.default())

# 2. Redact locally with reversible placeholders
redaction = redact(detection, threshold=0.5)
print(redaction.text)
# Hi, this is <PRIVATE_PERSON_1>. Call <PRIVATE_PHONE_1> or email
# <PRIVATE_EMAIL_1>; card ending in <ACCOUNT_NUMBER_1> was charged twice.

# 3. Restore original values locally from the in-memory lookup table
assert restore(redaction.text, redaction) == text

# Re-threshold or switch to irreversible masking with zero new model calls
strict = redact(detection, threshold=0.9)
masked = redact(detection, threshold=0.5, mode="mask")
```

Switching to a choice model only changes the detector line:

```python
from pii_joe import ChoiceDetector

detector = ChoiceDetector(backend="jev-1.13", allow_offsite=True)
```

---

## API Overview

The core API consists of four operations:

- **`detector.detect(text, policy)` / `await detector.adetect(text, policy)`** — Runs the configured S1M under `policy` and returns a `Detection` containing candidate `Span`s, categories, confidence scores, latency, cost, and a text-free request ledger.
- **`redact(detection, threshold=0.5, mode="placeholder")`** — Replaces every span at or above `threshold` with consistent placeholders (e.g., `<PRIVATE_PERSON_1>`) or `[REDACTED]` in `"mask"` mode. Returns a `Redaction` holding the masked text and restoration lookup.
- **`restore(text, redaction)`** — Swaps placeholders back to their original values locally in a single pass.
- **`propagate(detection)`** — Scans the document locally for identical, case-sensitive, whole-word matches of any exact span (enabled by default via `propagate=True`).

Because detection and redaction are separate, you can adjust thresholds, switch between pseudonymization and masking, or build confidence heat maps locally without making additional API calls.

Detections and Redactions hold original text in memory only; their default `repr()` hides raw PII and restoration tables.

---

## Detector Backends

Both detectors implement the same `Detector` interface and return the same `Detection` type. Errors propagate explicitly (`ExtractionFailure` or `ChoiceFailure`) with the attempted request ledger—an incomplete run never degrades into a clean negative.

### Extraction Models (`ExtractionDetector`) — Recommended

**Extraction models are the recommended choice for PII redaction in PII-Joe.** Extraction S1Ms return exact PII values, character offsets, and per-item confidence scores in a single pass over OpenRouter's extraction endpoint (`/api/alpha/extractions`). Because they locate spans directly without recursive bisection, they deliver higher recall, lower over-redaction, ~7x lower latency, and significantly lower cost than choice models.

Supported OpenRouter extraction models via `ExtractionDetector(backend=..., allow_offsite=True)`:
- `liquid/d1.2` (default) and `liquid/d1-ultra` (Liquid AI)
- `perplexity/pplx-decider-v1.3` and `perplexity/pplx-decider-flash-v1.3` (Perplexity)

Long documents are split into overlapping windows (4,000 characters with 512-character overlap by default), configurable via `ExtractionConfig(window_characters=..., overlap_characters=..., max_calls=..., max_cost=...)`.

### Choice Models (`ChoiceDetector`)

Choice S1Ms (TypeSafe's `typesafe/jev-1.13`, Cloudflare's `cloudflare/clef`, Liquid AI's `liquid/d1.1`, Perplexity's `perplexity/pplx-decider-flash-v1.2`, OpenAI's `openai/gpt-6-luna-decisions`) return probability distributions over fixed choices rather than character offsets.

`ChoiceDetector` locates PII using **recursive bisection**:
1. **Check and prune:** Ask whether each sentence contains any PII under the policy. Regions scoring below `pruning_threshold` (default `0.05`) are dropped.
2. **Split:** Flagged regions longer than `leaf_words` (default `3`) are split in half at word boundaries and re-evaluated in the next wave.
3. **Classify:** Regions of at most `leaf_words` (or a single unbroken token like an email or URL) are classified into the best matching category (or `none`).

Tune bisection behavior, concurrency, and budgets with `ChoiceConfig(pruning_threshold=0.05, leaf_words=3, dense_max_words=8, dense_threshold=0.9, concurrency=4, fan_out=True, max_calls=1000, max_cost=None)`.

---

## Defining Policies

A `Policy` is an ordered collection of `Category` definitions written in plain English. Because S1Ms read category descriptions as instructions, you can define custom policies for any domain without retraining a model:

```python
from pii_joe import Category, Policy

medical_policy = Policy((
    Category("patient_name", "A patient's full or partial name. Exclude doctors or public figures."),
    Category("diagnosis", "A specific medical condition or diagnosis tied to a patient."),
    Category("mrn", "A medical record number or patient ID (e.g., 'MRN-48291')."),
))

detection = detector.detect(text, medical_policy)
```

`Policy.default()` ships with the eight categories from OpenAI's Privacy Filter: `account_number`, `private_address`, `private_email`, `private_person`, `private_phone`, `private_url`, `private_date`, and `secret`. An expanded policy wording is also available via `Policy.default(version="v2")`.

---

## Built-in Optimizations

- **Exact span propagation:** Copies exact extraction matches to every identical, case-sensitive, whole-word occurrence locally (so `Ann` never matches `Annual`).
- **Source-mapped masking across waves and windows:** Previously found PII is replaced with `[PII]` in subsequent bisection waves or extraction windows to avoid sending the same sensitive text offsite repeatedly; fully masked windows are skipped.
- **Presence + category fan-out (`fan_out=True`):** In `ChoiceDetector`, regions of eight words or fewer ask both presence and category in a single request, cutting requests by 34% and cost by 10% in our probe.
- **Dense early stopping & concurrency:** If both halves of an ≤8-word region score above `0.9`, bisection stops early and classifies the parent once. Requests run concurrently (default `4`) while preserving deterministic output order.
- **Zero-call re-thresholding:** Changing thresholds or redaction modes runs entirely locally on the cached `Detection`.

---

## Evaluation Summary

We evaluated 8 models across three datasets: a 100-sample subset of NVIDIA **Nemotron-PII**, a 100-sample PII-free baseline (**`lexsi-no-pii`**), and a custom 108-sample **Challenge-Set** covering six edge-case categories (public vs. private entities, prompt injections & structured formats, long sparse documents, multiline fragments, dense multi-category records, and word-boundary repetition).

### Nemotron-PII (100 samples)

| Family | Model | Failures | Character Recall | Over-redaction | Latency | Total Cost |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Choice | `jev` (`typesafe/jev-1.13`) | 0 | 0.950 | 0.0610 | 3.12s | $0.12808 |
| Choice | `clef` (`cloudflare/clef`) | 0 | 0.943 | 0.0725 | 6.85s | $0.45802 |
| Extraction | `liquid` (`liquid/d1.2`) | 0 | 0.980 | 0.0126 | 0.39s | $0.00470 |
| Extraction | `liquid-ultra` (`liquid/d1-ultra`) | 13 | 0.980 | 0.0273 | 0.45s | $0.00857 |
| Extraction | `pplx` (`perplexity/pplx-decider-v1.3`) | 0 | 0.948 | 0.0016 | 0.40s | $0.00000 |
| Extraction | `pplx-flash` (`perplexity/pplx-decider-flash-v1.3`) | 0 | 0.967 | 0.0018 | 0.40s | $0.00000 |
| Baseline | `presidio` | 0 | 0.847 | 0.0114 | 0.03s | $0.00000 |
| Baseline | `llm` (`meta/muse-ember`) | 3 | 0.990 | 0.0016 | 2.91s | $0.05934 |

**Key findings:**
- **Extraction S1Ms are the best overall fit for PII redaction:** they match LLM-level recall while running ~7x faster and costing a fraction of LLM or bisection-based choice pipelines.
- **Zero false positives on PII-free text:** On `lexsi-no-pii`, `liquid`, `pplx`, `pplx-flash`, and `llm` achieved `0.00%` over-redaction (`liquid-ultra` `0.13%`), compared to `0.59%` for Jev, `1.57%` for Clef, and `8.26%` for Presidio.
- **Robust on edge cases:** On the 108-sample Challenge-Set, extraction models matched or beat the LLM across all six slices, whereas the LLM had 7 failures on `prompt_injection_and_format` due to text-reconstruction mismatches.

Full evaluation tables and methodology are in [docs/reports/evaluation-packet/summary.md](docs/reports/evaluation-packet/summary.md) and [docs/evaluation.md](docs/evaluation.md).

---

## Examples & Interactive Demo

Run the offline examples (no API key or network calls required):

```sh
python examples/local_redaction.py
python examples/choice_fake.py
python examples/extraction_replay.py
```

Launch the interactive Jupyter demo (replays a captured response offline with a live threshold slider):

```sh
uv run --all-extras jupyter lab notebooks/pii_joe_demo.ipynb
```

---

## Development

```sh
uv sync --all-extras
uv run --all-extras pytest
uv run --all-extras ruff check .
uv run --all-extras mypy
```

For architecture notes and deeper documentation, see:
- [GLOSSARY.md](GLOSSARY.md) — shared terminology
- [docs/extraction-detector.md](docs/extraction-detector.md) — extraction windowing, score semantics, and limits
- [docs/choice-detector.md](docs/choice-detector.md) — bisection algorithm, accounting, and defaults
- [docs/default-policy.md](docs/default-policy.md) — default policy v1 and v2 scope
- [docs/evaluation.md](docs/evaluation.md) — metrics, exposure accounting, and pilot setup
