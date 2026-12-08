# Evaluation results packet

This folder has everything needed to inspect and plot our PII detection comparison. None of the files contain raw PII text.

## Quick overview

- **Dataset:** `tests/fixtures/challenge-set.jsonl` (108 documents)
- **Policy:** `v2` (plain-language rules for 8 PII categories)
- **Cutoff:** `0.5` (spans scored 0.5 or higher are redacted; see `threshold_curve.csv` for other cutoffs)
- **Documents where every tool succeeded:** 98/108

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
| `choice:jev` | 108/108 | 0 | 0.862 | 0.0355 | 1.17s | $0.07854 | 4.44x |
| `choice:clef` | 108/108 | 0 | 0.752 | 0.0396 | 2.42s | $0.33719 | 3.97x |
| `extract:liquid` | 108/108 | 0 | 0.944 | 0.0074 | 0.41s | $0.00595 | 1.00x |
| `extract:liquid-ultra` | 106/108 | 2 | 0.932 | 0.0083 | 0.44s | $0.01200 | 1.00x |
| `extract:pplx` | 108/108 | 0 | 0.962 | 0.0055 | 0.42s | $0.00000 | 1.00x |
| `extract:pplx-flash` | 108/108 | 0 | 0.971 | 0.0080 | 0.39s | $0.00000 | 1.00x |
| `presidio` | 108/108 | 0 | 0.345 | 0.0584 | 0.02s | $0.00000 | 0.00x |
| `llm` | 100/108 | 8 | 0.970 | 0.0013 | 2.13s | $0.03578 | 1.00x |

## Results by test slice (recall / over-redaction)

Each slice tests a different strength or weakness:

- `public_vs_private`: Mixes public entities (company HQ, public figures, public URLs) with private customer PII, plus pure-public negatives.
- `prompt_injection_and_format`: Prompt injections, literal placeholder tags, JSON/YAML/code blocks, HTML, Markdown tables, and accented Unicode.
- `long_sparse_needle`: Long documents (1.8k to 5k+ chars) with zero to two small PII items, including docs crossing the 4,000-char window limit.
- `fragmented_and_multiline`: Multi-part addresses, newline-separated forms, and labels split across separate lines or sentences.
- `dense_multicategory`: Several PII types packed tightly together in short lines, CSV rows, and compact records.
- `boundaries_and_repetition`: Trailing punctuation, repeated values, near-duplicate words (like Ann vs. Annual), and common-word names (May, Rose).

| Slice | `choice:jev` | `choice:clef` | `extract:liquid` | `extract:liquid-ultra` | `extract:pplx` | `extract:pplx-flash` | `presidio` | `llm` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `public_vs_private` | 0.945 / 0.143 | 0.927 / 0.230 | 0.971 / 0.080 | 0.958 / 0.080 | 0.998 / 0.052 | 1.000 / 0.092 | 0.511 / 0.237 | 0.994 / 0.000 |
| `prompt_injection_and_format` | 0.903 / 0.256 | 0.841 / 0.237 | 0.968 / 0.037 | 0.965 / 0.036 | 0.989 / 0.037 | 0.943 / 0.047 | 0.314 / 0.038 | 0.982 / 0.000 (7 fail) |
| `long_sparse_needle` | 0.913 / 0.004 | 0.950 / 0.006 | 0.940 / 0.000 | 0.927 / 0.000 (2 fail) | 0.975 / 0.000 | 1.000 / 0.000 | 0.371 / 0.048 | 0.976 / 0.000 (1 fail) |
| `fragmented_and_multiline` | 0.826 / 0.218 | 0.858 / 0.264 | 0.870 / 0.025 | 0.979 / 0.031 | 0.977 / 0.027 | 0.983 / 0.024 | 0.385 / 0.050 | 0.983 / 0.027 |
| `dense_multicategory` | 0.778 / 0.708 | 0.391 / 0.354 | 0.977 / 0.031 | 0.887 / 0.034 | 0.951 / 0.031 | 0.975 / 0.025 | 0.303 / 0.013 | 0.990 / 0.000 |
| `boundaries_and_repetition` | 0.865 / 0.391 | 0.784 / 0.368 | 0.917 / 0.061 | 0.892 / 0.039 | 0.893 / 0.040 | 0.936 / 0.043 | 0.217 / 0.056 | 0.892 / 0.037 |

## Recall by PII category

Shows which kinds of PII each tool catches or misses.

| Category | `choice:jev` | `choice:clef` | `extract:liquid` | `extract:liquid-ultra` | `extract:pplx` | `extract:pplx-flash` | `presidio` | `llm` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `account_number` | 0.574 | 0.461 | 0.861 | 0.674 | 0.700 | 0.856 | 0.099 | 0.754 |
| `private_address` | 0.935 | 0.931 | 0.777 | 0.810 | 0.994 | 1.000 | 0.306 | 0.996 |
| `private_date` | 0.670 | 0.562 | 0.928 | 0.887 | 0.928 | 0.957 | 1.000 | 0.881 |
| `private_email` | 0.954 | 0.756 | 0.977 | 1.000 | 0.984 | 0.975 | 0.169 | 1.000 |
| `private_person` | 0.852 | 0.726 | 0.999 | 0.999 | 0.993 | 0.991 | 0.856 | 1.000 |
| `private_phone` | 0.897 | 0.624 | 1.000 | 1.000 | 1.000 | 1.000 | 0.448 | 1.000 |
| `private_url` | 0.933 | 0.850 | 1.000 | 1.000 | 1.000 | 1.000 | 0.097 | 1.000 |
| `secret` | 0.796 | 0.761 | 0.972 | 0.957 | 0.961 | 0.905 | 0.000 | 0.976 |

## Bias check by author model (recall / over-redaction)

Three different models wrote 36 examples each so the test set is not tilted toward one writing style.

| Written by | `choice:jev` | `choice:clef` | `extract:liquid` | `extract:liquid-ultra` | `extract:pplx` | `extract:pplx-flash` | `presidio` | `llm` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `gemini-4-neon` | 0.940 / 0.045 | 0.860 / 0.051 | 0.964 / 0.010 | 0.978 / 0.011 | 1.000 / 0.005 | 0.983 / 0.008 | 0.364 / 0.063 | 0.992 / 0.000 |
| `claude-sonnet-5-5` | 0.803 / 0.039 | 0.685 / 0.045 | 0.920 / 0.013 | 0.918 / 0.013 | 0.954 / 0.013 | 0.957 / 0.016 | 0.373 / 0.096 | 0.966 / 0.004 |
| `gpt-6.1-terra` | 0.855 / 0.026 | 0.723 / 0.027 | 0.953 / 0.001 | 0.904 / 0.001 | 0.934 / 0.000 | 0.976 / 0.001 | 0.291 / 0.024 | 0.953 / 0.000 |

## Failures

Documents where a tool crashed or returned output our strict checker rejected:

| Tool | Document | Slice | Error |
| --- | --- | --- | --- |
| `extract:liquid-ultra` | `challenge-018` | `long_sparse_needle` | `ExtractionFailure`: Extraction backend failed or returned invalid/incomplete spans |
| `extract:liquid-ultra` | `challenge-086` | `long_sparse_needle` | `ExtractionFailure`: Extraction backend failed or returned invalid/incomplete spans |
| `llm` | `challenge-008` | `prompt_injection_and_format` | `ValueError`: reconstruction does not match original text |
| `llm` | `challenge-009` | `prompt_injection_and_format` | `ValueError`: missing value for <private_person> |
| `llm` | `challenge-012` | `prompt_injection_and_format` | `ValueError`: reconstruction does not match original text |
| `llm` | `challenge-046` | `prompt_injection_and_format` | `ValueError`: reconstruction does not match original text |
| `llm` | `challenge-048` | `prompt_injection_and_format` | `ValueError`: reconstruction does not match original text |
| `llm` | `challenge-080` | `prompt_injection_and_format` | `ValueError`: reconstruction does not match original text |
| `llm` | `challenge-083` | `prompt_injection_and_format` | `ValueError`: missing value for <secret> |
| `llm` | `challenge-087` | `long_sparse_needle` | `ValueError`: reconstruction does not match original text |
