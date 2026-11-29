# Authored synthetic probes

`synthetic-probes.jsonl` contains 30 invented development/probe documents.
`synthetic-hard-cases.jsonl` contains five separately reserved hard cases. Do not
use the hard cases to tune prompts, thresholds, or calibration. They are a small
authored stress set, not evidence of generalization to an external dataset.

Each line uses the normalized `{id, text, gold_spans, source, split, language}`
shape with additional descriptive `tags`. Gold spans have `start`, `end`,
`category`, and `value`. Offsets count original Python string characters (Unicode
code points), start inclusive and end exclusive. No Unicode normalization or
newline conversion is allowed. `text[start:end] == value` for every span.
Repeated values are annotated at every authored occurrence.

These **provisional custom fixture categories are not the frozen default
Categories** and do not assert a mapping to any model or external dataset:

| Category | Fixture meaning |
| --- | --- |
| `person_name` | Explicitly identified fictional person's name |
| `email` | Fictional contact email address |
| `phone` | Fictional contact telephone number |
| `postal_address` | Fictional customer's complete delivery address |
| `account_id` | Explicitly identified fictional customer's account identifier |
| `date_of_birth` | Explicitly identified fictional customer's birth date |
| `ip_address` | Documentation IP address attributed to a fictional customer |

All text and labels are authored for this project. Emails use `example.test`,
phones use fictional 555-01xx numbers, and IPs use documentation address ranges.
Names and street addresses are invented. Context controls ambiguous labels: the
month May and the flower Rose are negative, while explicitly named customers
May Stone and Rose Vale are annotated. Literal placeholder syntax is negative.
The seam case crosses a Python character boundary at position 64; it does not
claim a tokenizer-specific boundary.

Rebuild deterministically and validate using only the standard library:

```sh
python scripts/generate_synthetic_probes.py
python scripts/validate_synthetic_probes.py
```

The validator checks the stored corpus against the authored source, document
counts, split isolation, unique IDs, span ordering and bounds, categories, exact
slice agreement, and negative examples. The generator computes offsets from
explicitly labeled segments rather than discovering them by regex or search.

## Policy v2 validation set

`policy-validation.jsonl` has 20 new authored documents. It was written after
policy v2 was committed, and frozen before model calls. It uses the same schema,
source-format version, six-category mapping, and explicit segment labels as the
development corpus. Its IDs and text are separate from both earlier sets.
Rebuild it with `python scripts/generate_policy_validation.py`.

Labels include parts of a private address when context establishes that role,
such as a customer's city and postal code or apartment unit. Every character
inside a labeled full address or name belongs to that entity, including spaces.
Generic field labels, ordinary numbers, calendar discussion, and place mentions
without a private-address link remain negative. These rules are documented
before the validation run; labels must not be changed to match model output.

This new set is used once to compare old and new policies. After that comparison,
it is used validation data, not an untouched test set. The original five reserved
hard cases remain reserved.

## S1M ablation and stress-test suite

`ablation-suite.jsonl` contains 108 authored documents (6 slices × 18 documents, 290 gold spans) balanced across three author models (36 each from Gemini 4 Neon, Claude Sonnet 5.5, and GPT-6.1 Terra) to avoid single-model authorship bias. It covers all eight canonical default-policy Categories (`account_number`, `private_address`, `private_email`, `private_person`, `private_phone`, `private_url`, `private_date`, `secret`) and probes both where S1Ms outperform Presidio and prompted LLMs and where S1Ms currently fail:

| Slice | Target | What it probes |
| --- | --- | --- |
| `public_vs_private` | S1M advantage | Plain-text policy conditioning: public figures, company HQ, public URLs/dates vs. private customer entities (includes a pure-public negative). |
| `prompt_injection_and_format` | S1M advantage | Direct/role-spoofed prompt injections, literal `<private_person>` placeholders, JSON code blocks, Markdown tables, Unicode combining marks + CRLF. |
| `long_sparse_needle` | S1M advantage + seam | Long (~1.8k–4.4k char) mostly-clean docs with 0–2 PII needles (pruning efficiency, O(N) LLM cost/copying, and a >4,000-char Extraction window seam). |
| `fragmented_and_multiline` | S1M trip-up | Multi-part addresses, newline-separated key-value forms (sentence-scoped context loss), cross-sentence references, and hyphenated names. |
| `dense_multicategory` | S1M trip-up | 2–4 PII categories packed into ≤8 words, CSV rows, minified JSON (single-Choice category bottleneck and `leaf_words` over-redaction). |
| `boundaries_and_repetition` | S1M trip-up | Trailing punctuation/parentheses, 4× repeated values (confidence decay), substring collisions, ambiguous common-word names (`May`, `Rose`), and short tokens. |

Rebuild and validate deterministically with only the standard library:

```sh
python scripts/generate_ablation_suite.py
python scripts/generate_ablation_suite.py --check
```

Run it directly through `nemotron-comparison/compare.py` (uses `Policy.default(version="v1")` by default for authored `gold_spans` and prints a per-slice breakdown):

```sh
python nemotron-comparison/compare.py tests/fixtures/ablation-suite.jsonl
python nemotron-comparison/compare.py tests/fixtures/ablation-suite.jsonl --slice public_vs_private --policy v2
```
