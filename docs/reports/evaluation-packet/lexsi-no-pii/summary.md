# Evaluation results packet

This folder has everything needed to inspect and plot our PII detection comparison. None of the files contain raw PII text.

## Quick overview

- **Dataset:** `data/lexsi_no_pii_400.parquet` (100 documents)
- **Policy:** `v2` (plain-language rules for 8 PII categories)
- **Cutoff:** `0.5` (spans scored 0.5 or higher are redacted; see `threshold_curve.csv` for other cutoffs)
- **Documents where every tool succeeded:** 100/100

## How to read the numbers

- **Char recall** (higher is better): share of true PII characters that were hidden.
- **Over-redaction** (lower is better): share of safe, non-PII characters hidden by mistake.
- **Failures** (lower is better): documents where the tool crashed or returned invalid output.
- **Exposure** (lower is better): how many times the document's text was sent to an external server (`0.00x` means local only, `1.00x` means sent once, `4.00x` means multiple pieces were sent during bisection).

## What each tool is

- `choice:jev` and `choice:clef`: S1M decision models running bisection in `pii-joe` (narrowing sentences down to 3-word chunks).
- `extract:liquid`, `extract:liquid-ultra`, `extract:pplx`, `extract:pplx-flash`: S1M extraction models that find exact PII positions in a single pass.
- `llm`: `meta/muse-ember`, a prompted general-purpose LLM asked to rewrite the document with placeholders.
- `presidio`: Microsoft Presidio (spaCy `en_core_web_lg`), running locally on this machine for free.

## Files in this folder

| File | Use it for |
| --- | --- |
| `summary.md` | Start here. Plain-English guide and headline tables. |
| `summary.csv` | Making bar charts or tables by overall, slice, category, or author. |
| `raw_per_doc.csv` | Digging into individual documents (one row per tool and doc). |
| `threshold_curve.csv` | Plotting Recall vs. Over-redaction across cutoffs 0.0 to 1.0. |
| `metrics.json` | Full structured data if you want to script your own analysis. |

## Overall results (finished documents)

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

## Failures

Zero failures across all tools and documents.
