# Clairic failure notes

Recorded November 25, 2026, from the 36-document authored challenge set run (`tests/fixtures/challenge-set.jsonl`, Policy v1, threshold 0.5, local results in `results/ablation-suite-v1.json`).

## Summary

`cloudflare/clairic` failed on 5 of 36 challenge set documents, cost more than every other extraction model ($0.05867 vs. $0.00165 for `liquid/d1.2` and $0.00 for the free Perplexity deciders), and had the lowest recall among extraction models on finished documents (0.831 vs. 0.988 to 0.997). Because `ClairicBackend` supports `liquid/d1.2` and `perplexity/pplx-decider-v1.3:free` through the same OpenRouter extraction endpoint, we will document Clairic's failures rather than adding workarounds for its wire-format quirks.

## Measured comparison on the 36-document challenge set

| Model | Finished | Failures | Char recall | Over-redaction | Avg latency | Total cost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `perplexity/pplx-decider-v1.3:free` | 36/36 | 0 | 0.997 | 0.0030 | 0.49s | $0.00000 |
| `perplexity/pplx-decider-flash-v1.3:free` | 36/36 | 0 | 0.988 | 0.0044 | 0.35s | $0.00000 |
| `liquid/d1.2` | 36/36 | 0 | 0.988 | 0.0082 | 0.44s | $0.00165 |
| `liquid/d1.2-ultra` | 35/36 | 1 | 0.984 | 0.0156 | 0.39s | $0.00347 |
| `cloudflare/clairic` | 31/36 | 5 | 0.831 | 0.0022 | 3.14s | $0.05867 |

## Why Clairic failed

1. **Null spans on repeated or substring-ambiguous values (`challenge-031` through `challenge-034`).** Clairic returns `spans=[None]` whenever an extracted string appears more than once in the input, including as a substring of another token. Direct diagnostic calls confirmed all four cases:
   - `challenge-031` returned `private_person: value=['jkim'], spans=[None]` because `jkim` appeared inside both a URL and an email.
   - `challenge-032` returned `private_email: value=['iris.chen@example.test'], spans=[None]` because the email repeated four times.
   - `challenge-033` returned `account_number: value=['ACCT-41', 'ACCT-4109'], spans=[None, [107, 116]]` (`ACCT-41` is a prefix of `ACCT-4109`) and `private_person: value=['Ann'], spans=[None]` (`Ann` is a prefix of `Annual`).
   - `challenge-034` returned `private_person: value=['May'], spans=[None]` because `May` appeared as both a month and a person's name.
2. **Window-overlap `[PII]` marker echo (`challenge-018`).** On the 4,392-character document, Window 0 (`0:4000`) succeeded and masked three spans with `[PII]` before sending Window 1 (`3488:4392`). Both `cloudflare/clairic` and `liquid/d1.2-ultra` extracted the `[PII]` markers themselves in Window 1. `liquid/d1.2-ultra` failed offset mapping against the protected segment, and Clairic failed response normalization because `[PII]` appeared three times and produced a null span.

## Decision

Keep `ClairicBackend` strict on null spans and do not add heuristic text-search recovery for Clairic. Use `liquid/d1.2`, `perplexity/pplx-decider-v1.3:free`, or `perplexity/pplx-decider-flash-v1.3:free` for extraction runs instead, and retain Clairic only as a documented comparison point.
