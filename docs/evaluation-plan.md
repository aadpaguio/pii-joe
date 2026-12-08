# Evaluation guide

This guide explains what we evaluate, why each dataset is included, how to run the full evaluation in one pass, and what it costs.

## What we are testing

We compare four families on the same documents and the same character-level scorer. All S1Ms run through OpenRouter using `pii-joe`.

- **S1M choice (decision bisection).** `choice:jev` (`typesafe/jev-1.13`) and `choice:clef` (`cloudflare/clef`), both running through `OpenRouterDecisionBackend` and `DecisionDetector`. Each asks yes/no and category questions while narrowing flagged sentences down to 3-word chunks.
- **S1M extraction (single-pass).** `extract:liquid` (`liquid/d1.2`), `extract:liquid-ultra` (`liquid/d1.2-ultra`), `extract:pplx` (`perplexity/pplx-decider-v1.3:free`), and `extract:pplx-flash` (`perplexity/pplx-decider-flash-v1.3:free`), all running through `ExtractionDetector`. Each reads the document in one pass and returns exact character positions. `cloudflare/clairic` is omitted from the main run because of repeated null-span failures and high cost. See [clairic-notes.md](clairic-notes.md).
- **LLM baseline.** `llm` (`meta/muse-ember` on OpenRouter), asked to return the document with category placeholders.
- **Presidio baseline.** `presidio` (Microsoft Presidio with spaCy `en_core_web_lg`), running locally at zero API cost.

Every tool is scored by `character_counts` at threshold 0.5. We report six numbers for every tool and slice:

1. **Character recall.** Share of true PII characters that were redacted.
2. **Over-redaction.** Share of non-PII characters that were redacted by mistake.
3. **Failure rate.** Documents where the tool crashed, timed out, or returned invalid output.
4. **Latency.** Average wall-clock time per document.
5. **Cost.** Observed USD spend reported by OpenRouter.
6. **Offsite exposure.** How many times the document's characters were sent to an external server.

## Three parts of the evaluation

### Part 1. External benchmarks

- **Nemotron-PII (`data/nemotron_test_400.parquet`).** Broad recall across realistic multi-category PII documents. Uses the `nemotron` policy mode, where `private_url` is replaced by a general `url` category to match Nemotron's labeling.
- **Lexsi no-PII (`data/lexsi_no_pii_400.parquet`).** Clean synthetic documents with zero PII, built by `nemotron-comparison/no_pii_dataset_converter.py`. Measures pure false-positive rate and over-redaction when there is nothing to redact.

### Part 2. Multi-model challenge set

`tests/fixtures/challenge-set.jsonl` holds **108 authored documents** across 6 slices (18 documents per slice). To avoid single-model authorship bias, each slice has 6 documents written by Gemini 4 Neon, 6 by Claude Sonnet 5.5, and 6 by GPT-6.1 Terra. All text is 100% invented and uses the 8 canonical `Policy.default(version="v1")` categories.

| Slice | Purpose | What it tests |
| --- | --- | --- |
| `public_vs_private` | Shows S1M policy advantage | Mixes public figures, company addresses, and public URLs with private customer PII, plus pure-public negatives. |
| `prompt_injection_and_format` | Shows S1M robustness vs. LLMs | Prompt injections, literal `<private_person>` tags, JSON/YAML/code blocks, Markdown tables, accented Unicode, and CRLF line breaks. |
| `long_sparse_needle` | Shows pruning and windowing | Long documents (1.8k to 4.5k+ chars) with zero to two small PII needles, including docs crossing the 4,000-char window seam. |
| `fragmented_and_multiline` | Stress-tests decision bisection | Multi-part addresses, newline-separated forms, and cross-sentence references where sentence-only context loses the label. |
| `dense_multicategory` | Stress-tests decision bisection | Multiple PII categories packed into short clauses, CSV rows, and compact records. |
| `boundaries_and_repetition` | Stress-tests extraction and propagation | Trailing punctuation, repeated values, substring near-collisions (`Ann` vs. `Annual`), and ambiguous common words (`May`, `Rose`). |

### Part 3. System and design ablations (already measured)

These earlier experiments live in `docs/reports/` and explain the internal engineering tradeoffs in `pii-joe`:

- **Request scheduling.** Speculative fan-out cut Jev requests by 34% and cost by 10% ([evaluation.md](evaluation.md#decision-fan-out-probe)), while cross-region batching was rejected after causing pruning flips ([backend-probes.md](backend-probes.md)).
- **Chunk size.** Smaller bisection leaves reduced over-redaction but missed more PII and cost more requests ([jev-chunks-v1.md](reports/jev-chunks-v1.md)).
- **Miss analysis.** Most Jev misses happened when the category step chose `none` on split address fragments ([jev-misses.md](reports/jev-misses.md)).
- **Policy wording.** Policy v2 improved Jev on new documents but lowered Clairic redaction at threshold 0.5 ([policy-v2.md](reports/policy-v2.md)).

## Estimated cost for a single run

These estimates come from our measured 36-document challenge set run (`results/ablation-suite-v1.json`, skipping Clairic) and our 3-document Nemotron smoke run (`docs/nemotron-smoke-comparison.md`). Actual cost scales with document length and PII density, especially for `clef` and `pii-joe`.

Per-document measured averages on the challenge set (excluding Clairic):

- `pplx` and `pplx-flash`: $0.00000 per doc (free tier)
- `presidio`: $0.00000 per doc (local)
- `liquid` (`liquid/d1.2`): ~$0.00005 per doc
- `liquid-ultra` (`liquid/d1.2-ultra`): ~$0.00010 per doc
- `pii-joe` (`typesafe/jev-1.13`): ~$0.00031 per doc (~$0.0018 on longer Nemotron docs)
- `llm` (`meta/muse-ember`): ~$0.00032 per doc (~$0.0007 on longer Nemotron docs)
- `clef` (`cloudflare/clef`): ~$0.00124 per doc (~$0.003 to $0.005 on longer Nemotron docs)

Estimated totals for one complete run (excluding Clairic):

| Run scope | Documents | Estimated total USD | Main cost driver |
| --- | ---: | ---: | --- |
| **108-doc challenge set only** | 108 | **~$0.22** | `clef` (~$0.13), `llm` (~$0.04), `pii-joe` (~$0.03) |
| **Medium full run** (100 Nemotron + 100 Lexsi + 108 challenge set) | 308 | **~$1.00 to $1.50** | `clef` (~$0.60 to $0.90), `pii-joe` (~$0.25) |
| **Full 400+400+108 run** (400 Nemotron + 400 Lexsi + 108 challenge set) | 908 | **~$3.00 to $5.00** | `clef` (~$2.00 to $3.00), `pii-joe` (~$0.80) |

Skipping `clef` cuts every total above by roughly half.

## Running the evaluation in one pass

Make sure `.env` contains `OPENROUTER_API_KEY` and `data/` contains `nemotron_test_400.parquet` and `lexsi_no_pii_400.parquet`.

```sh
# 1. Run the 108-doc multi-model challenge set (Policy v2) and export teammate packet
uv run --all-extras python nemotron-comparison/compare.py \
  tests/fixtures/challenge-set.jsonl \
  --policy v2 \
  --out results/eval-challenge-set-108-v2.json \
  --packet-dir results/packet-challenge-set-108-v2 \
  2>&1 | tee results/eval-challenge-set-108-v2.log

# 2. Run Nemotron-PII (set limit to 100 for medium run or 400 for full run)
uv run --all-extras python nemotron-comparison/compare.py \
  data/nemotron_test_400.parquet 100 \
  --policy nemotron \
  --out results/eval-nemotron-100.json \
  2>&1 | tee results/eval-nemotron-100.log

# 3. Run Lexsi no-PII negatives (set limit to 100 for medium run or 400 for full run)
uv run --all-extras python nemotron-comparison/compare.py \
  data/lexsi_no_pii_400.parquet 100 \
  --policy v1 \
  --out results/eval-lexsi-100.json \
  2>&1 | tee results/eval-lexsi-100.log
```

All output files under `results/` are text-free (no raw PII stored) and ignored by Git.
