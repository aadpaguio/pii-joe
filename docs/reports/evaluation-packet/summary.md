# PII-Joe full evaluation packet

This packet contains all **308 evaluated documents** across our three evaluation datasets. None of the files contain raw PII text.

## What is inside

| Folder | Dataset | Docs | Policy | What it measures |
| --- | --- | ---: | --- | --- |
| [`nemotron/`](nemotron/summary.md) | Nemotron-PII (base benchmark) | 100 | `nemotron` | General recall and over-redaction across realistic multi-category PII documents. |
| [`lexsi-no-pii/`](lexsi-no-pii/summary.md) | Lexsi no-PII (clean negatives) | 100 | `v2` | False-positive rate and over-redaction on documents with zero PII. |
| [`challenge-set-108/`](challenge-set-108/summary.md) | Multi-model challenge set (6 slices) | 108 | `v2` | Targeted stress tests written by 3 models (Gemini, Sonnet, Terra) across 6 slices. |

## Files at the top level

| File | Use it for |
| --- | --- |
| `summary.md` | Start here. Plain-English guide and headline tables for all runs. |
| `all_summary.csv` | One combined CSV across all datasets for quick charts. |
| `<dataset>/summary.md` | Full breakdown (slices, categories, failures). |
| `<dataset>/raw_per_doc.csv` | Every individual document row for debugging. |
| `<dataset>/threshold_curve.csv` | Recall vs. over-redaction across 0.0 to 1.0. |

## How to read the numbers

- **Char recall** (higher is better): share of true PII characters that were hidden (`n/a` on pure no-PII datasets).
- **Over-redaction** (lower is better): share of safe, non-PII characters hidden by mistake.
- **Failures** (lower is better): documents where the tool crashed or returned invalid output.
- **Exposure** (lower is better): how many times the document's text was sent to an external server (`0.00x` local only, `1.00x` sent once, `~4x` sent across bisection steps).

## What each tool is

- `choice:jev` and `choice:clef`: S1M decision models running bisection in `pii-joe` (narrowing sentences down to 3-word chunks).
- `extract:liquid`, `extract:liquid-ultra`, `extract:pplx`, `extract:pplx-flash`: S1M extraction models that return exact PII positions in a single pass.
- `llm`: `meta/muse-ember`, a prompted general-purpose LLM asked to rewrite the document with placeholders.
- `presidio`: Microsoft Presidio (spaCy `en_core_web_lg`), running locally for free.

Note: `cloudflare/clairic` was dropped from the main run after 5/36 failures on repeated values and higher cost. See [clairic-notes.md](../../clairic-notes.md).

## Nemotron-PII (base benchmark) (100 docs, policy `nemotron`)

General recall and over-redaction across realistic multi-category PII documents. See [`nemotron/summary.md`](nemotron/summary.md) for full details.

| Tool | Finished | Failures | Char recall | Over-redaction | Avg latency | Total cost | Exposure |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `choice:jev` | 100/100 | 0 | 0.950 | 0.0610 | 3.12s | $0.12808 | 5.24x |
| `choice:clef` | 100/100 | 0 | 0.943 | 0.0725 | 6.85s | $0.45802 | 4.10x |
| `extract:liquid` | 100/100 | 0 | 0.980 | 0.0126 | 0.39s | $0.00470 | 1.00x |
| `extract:liquid-ultra` | 87/100 | 13 | 0.980 | 0.0273 | 0.45s | $0.00857 | 1.00x |
| `extract:pplx` | 100/100 | 0 | 0.948 | 0.0016 | 0.40s | $0.00000 | 1.00x |
| `extract:pplx-flash` | 100/100 | 0 | 0.967 | 0.0018 | 0.40s | $0.00000 | 1.00x |
| `presidio` | 100/100 | 0 | 0.847 | 0.0114 | 0.03s | $0.00000 | 0.00x |
| `llm` | 97/100 | 3 | 0.990 | 0.0016 | 2.91s | $0.05934 | 1.00x |

## Lexsi no-PII (clean negatives) (100 docs, policy `v2`)

False-positive rate and over-redaction on documents with zero PII. See [`lexsi-no-pii/summary.md`](lexsi-no-pii/summary.md) for full details.

| Tool | Finished | Failures | Char recall | Over-redaction | Avg latency | Total cost | Exposure |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `choice:jev` | 100/100 | 0 | n/a | 0.0059 | 0.24s | $0.01109 | 1.23x |
| `choice:clef` | 100/100 | 0 | n/a | 0.0157 | 0.78s | $0.05195 | 1.19x |
| `extract:liquid` | 100/100 | 0 | n/a | 0.0000 | 0.37s | $0.00504 | 1.00x |
| `extract:liquid-ultra` | 100/100 | 0 | n/a | 0.0013 | 0.37s | $0.01058 | 1.00x |
| `extract:pplx` | 100/100 | 0 | n/a | 0.0000 | 0.36s | $0.00000 | 1.00x |
| `extract:pplx-flash` | 100/100 | 0 | n/a | 0.0000 | 0.28s | $0.00000 | 1.00x |
| `presidio` | 100/100 | 0 | n/a | 0.0826 | 0.01s | $0.00000 | 0.00x |
| `llm` | 100/100 | 0 | n/a | 0.0000 | 1.24s | $0.01277 | 1.00x |

## Multi-model challenge set (6 slices) (108 docs, policy `v2`)

Targeted stress tests written by 3 models (Gemini, Sonnet, Terra) across 6 slices. See [`challenge-set-108/summary.md`](challenge-set-108/summary.md) for full details.

| Tool | Finished | Failures | Char recall | Over-redaction | Avg latency | Total cost | Exposure |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `choice:jev` | 108/108 | 0 | 0.862 | 0.0355 | 1.17s | $0.07854 | 4.44x |
| `choice:clef` | 108/108 | 0 | 0.752 | 0.0396 | 2.42s | $0.33719 | 3.97x |
| `extract:liquid` | 108/108 | 0 | 0.944 | 0.0074 | 0.41s | $0.00595 | 1.00x |
| `extract:liquid-ultra` | 106/108 | 2 | 0.932 | 0.0083 | 0.44s | $0.01200 | 1.00x |
| `extract:pplx` | 108/108 | 0 | 0.962 | 0.0055 | 0.42s | $0.00000 | 1.00x |
| `extract:pplx-flash` | 108/108 | 0 | 0.971 | 0.0080 | 0.39s | $0.00000 | 1.00x |
| `presidio` | 108/108 | 0 | 0.345 | 0.0584 | 0.02s | $0.00000 | 0.00x |
| `llm` | 100/108 | 8 | 0.970 | 0.0013 | 2.13s | $0.03578 | 1.00x |
