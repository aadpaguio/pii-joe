# Evaluation results packet

This folder has everything needed to inspect and plot our PII detection comparison. None of the files contain raw PII text.

## Quick overview

- **Dataset:** `data/nemotron_test_400.parquet` (100 documents)
- **Policy:** `nemotron` (plain-language rules for 8 PII categories)
- **Cutoff:** `0.5` (spans scored 0.5 or higher are redacted; see `threshold_curve.csv` for other cutoffs)
- **Documents where every tool succeeded:** 85/100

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
| `choice:jev` | 100/100 | 0 | 0.950 | 0.0610 | 3.12s | $0.12808 | 5.24x |
| `choice:clef` | 100/100 | 0 | 0.943 | 0.0725 | 6.85s | $0.45802 | 4.10x |
| `extract:liquid` | 100/100 | 0 | 0.980 | 0.0126 | 0.39s | $0.00470 | 1.00x |
| `extract:liquid-ultra` | 87/100 | 13 | 0.980 | 0.0273 | 0.45s | $0.00857 | 1.00x |
| `extract:pplx` | 100/100 | 0 | 0.948 | 0.0016 | 0.40s | $0.00000 | 1.00x |
| `extract:pplx-flash` | 100/100 | 0 | 0.967 | 0.0018 | 0.40s | $0.00000 | 1.00x |
| `presidio` | 100/100 | 0 | 0.847 | 0.0114 | 0.03s | $0.00000 | 0.00x |
| `llm` | 97/100 | 3 | 0.990 | 0.0016 | 2.91s | $0.05934 | 1.00x |

## Recall by PII category

Shows which kinds of PII each tool catches or misses.

| Category | `choice:jev` | `choice:clef` | `extract:liquid` | `extract:liquid-ultra` | `extract:pplx` | `extract:pplx-flash` | `presidio` | `llm` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `account_number` | 0.718 | 0.820 | 0.917 | 0.960 | 0.746 | 0.984 | 0.400 | 0.984 |
| `private_address` | 0.787 | 0.721 | 0.924 | 0.943 | 0.924 | 0.863 | 0.376 | 0.924 |
| `private_date` | 1.000 | 0.923 | 1.000 | 1.000 | 1.000 | 0.923 | 1.000 | 1.000 |
| `private_email` | 0.997 | 0.988 | 0.985 | 0.981 | 0.985 | 0.985 | 0.985 | 0.984 |
| `private_person` | 0.898 | 0.843 | 0.993 | 0.989 | 0.873 | 0.871 | 0.957 | 1.000 |
| `private_phone` | 0.994 | 0.994 | 0.966 | 0.871 | 1.000 | 1.000 | 0.685 | 0.964 |
| `secret` | 0.860 | 0.771 | 0.864 | 0.957 | 0.780 | 0.850 | 0.019 | 0.972 |
| `url` | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.941 | 1.000 |

## Failures

Documents where a tool crashed or returned output our strict checker rejected:

| Tool | Document | Slice | Error |
| --- | --- | --- | --- |
| `extract:liquid-ultra` | `2e60817e7dac483bb81a02aa31ad2218` | `` | `ExtractionFailure`: Extraction backend failed or returned invalid/incomplete spans |
| `extract:liquid-ultra` | `f8d56dcddf304abf824dc7ed4cf34fc4` | `` | `ExtractionFailure`: Extraction backend failed or returned invalid/incomplete spans |
| `extract:liquid-ultra` | `4d8304860bdc4fddac616b8bacd776a0` | `` | `ExtractionFailure`: Extraction backend failed or returned invalid/incomplete spans |
| `extract:liquid-ultra` | `3346801422d0457da6db4a82734d121f` | `` | `ExtractionFailure`: Extraction backend failed or returned invalid/incomplete spans |
| `extract:liquid-ultra` | `a9f2303422b14bdca4b36a3a308fd178` | `` | `ExtractionFailure`: Extraction backend failed or returned invalid/incomplete spans |
| `extract:liquid-ultra` | `4f1f9a0857d548bd9e0a221dac8525ec` | `` | `ExtractionFailure`: Extraction backend failed or returned invalid/incomplete spans |
| `extract:liquid-ultra` | `a271bb2a424f4c17b2229d77944b4fa3` | `` | `ExtractionFailure`: Extraction backend failed or returned invalid/incomplete spans |
| `extract:liquid-ultra` | `448e4453c478447285f7981c654271e9` | `` | `ExtractionFailure`: Extraction backend failed or returned invalid/incomplete spans |
| `extract:liquid-ultra` | `03c5ef1fcc04403e8640e30b8a63a4cd` | `` | `ExtractionFailure`: Extraction backend failed or returned invalid/incomplete spans |
| `extract:liquid-ultra` | `9a589ea6f87948a5afebcca46ba832ec` | `` | `ExtractionFailure`: Extraction backend failed or returned invalid/incomplete spans |
| `extract:liquid-ultra` | `8e0014b54e6f47abb703d68b588241ad` | `` | `ExtractionFailure`: Extraction backend failed or returned invalid/incomplete spans |
| `extract:liquid-ultra` | `f6f8b91ec4b64112b5da05e083f52ee1` | `` | `ExtractionFailure`: Extraction backend failed or returned invalid/incomplete spans |
| `extract:liquid-ultra` | `fc44630be9ac453abad311007c412398` | `` | `ExtractionFailure`: Extraction backend failed or returned invalid/incomplete spans |
| `llm` | `a4e9ede5e3ed49558b72caae26062096` | `` | `ValueError`: unused category values |
| `llm` | `586b9432a46c41e4871706feda2e1b5b` | `` | `ValueError`: reconstruction does not match original text |
| `llm` | `4d8304860bdc4fddac616b8bacd776a0` | `` | `ValueError`: reconstruction does not match original text |
