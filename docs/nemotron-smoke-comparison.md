# Nemotron-PII smoke comparison

Run on 13 November 2026. This records what we learned when we first ran pii-joe and three baselines on Nemotron-PII documents. It also covers the TypeSafe patterns review that led to decision fan-out.

The comparison used **three documents and 12 gold spans**. It shows that the pipeline works and where each tool breaks. It does not rank the tools. The script and a shorter README are in `nemotron-comparison/` on `JulianBranch`.

## Starting point: Julian's branch

`JulianBranch` added three things:

- A script that samples 400 Nemotron-PII test documents: `ds["test"].shuffle(seed=2).select(range(400))`.
- A converter to our JSONL format.
- `src/pii_joe/evaluator.ipynb`, which runs Presidio on all 400 documents and a free Nemotron LLM on five.

It computed no metrics. To score the baselines against pii-joe, these changes are still needed:

- Its Nemotron Category mapping is all `null`.
- `load_synthetic` rejects non-synthetic documents.
- The Presidio cell saves the row number instead of `uid`, so its predictions cannot be joined to the gold.
- The download script under `src/` fails `mypy`. Files there also ship in the package.

The baselines do not have to become pii-joe Detectors. `character_counts` ignores which Category a span claims. Any tool that returns character offsets can be scored the same way as pii-joe.

## Setup

| Tool | What it is | Where it runs |
| --- | --- | --- |
| pii-joe decision | Bisection with `typesafe/jev-1.13` | OpenRouter |
| pii-joe extraction | Clairic, single pass | Cloudflare |
| Presidio | `presidio-analyzer` with spaCy `en_core_web_lg` | Local |
| Prompted LLM | `meta/muse-ember`, after `nvidia/nemotron-3.5-lightning:free` failed | OpenRouter |

The documents are the first three of Julian's sample. Every tool was scored with `character_counts` at threshold 0.5, except Clairic (see below). Nemotron labels without a mapped Category were excluded from both the PII and non-PII counts, as [evaluation.md](evaluation.md) does for IP addresses.

## Nemotron's `url` label means any URL

Nemotron labels every URL as PII. Julian's 400-document sample contains 156 `url` spans. A scan of all of them found none linked to a person. They are company and public pages, such as `https://mckinsey.com/reports?...` and `https://adobe.com`. The dataset card lists 55+ entity types without defining them. The labels were assigned when the text was generated.

Our `private_url` Category covers only "a private or person-linked URL", so Jev skipped those URLs, correctly under our policy. The scorer still counted them as misses. On the first document, 168 of 180 gold characters were one company URL that appeared twice. pii-joe's recall there was 0.07, although it caught the only personal item, a fax number. Policy v2 gave the same recall.

We chose to follow the dataset. The comparison policy is v1 with `private_url` replaced by a general Category:

```python
Category("url", "Any URL or web address, including company, public, and internal links.")
```

With that one change, pii-joe found every gold span on all three documents. No code or model changed. This demonstrates the policy flexibility we want to show.

Some other Nemotron labels may describe a type of data, not whether it is private: `date`, `company_name`, `city` and `customer_id`. Check each one the same way before a full run. The mapping in `compare.py` is a first draft, and the team should agree on it.

## The prompted LLM

### The free Nemotron model failed for two reasons

**It ignores the reasoning setting.** The notebook sends `reasoning: {"effort": "minimal"}`, but the model ignored it. On the 2,678-character document, it spent 7,462 of 8,000 output tokens on reasoning and stopped with `finish_reason: "length"`. If reasoning uses every token, the content is empty, and `json.loads` reports `Expecting value: char 0`. If it uses most of them, the JSON stops mid-string. No code checked `finish_reason`, so both failures looked like JSON bugs. This also explains the notebook's 70–100 second latencies.

`reasoning: {"enabled": false}` fixed the truncation. The same document then took 416 output tokens and 5 seconds instead of 84.

**It cannot copy a document back exactly.** The prompt asks for the whole document with each value replaced by a placeholder. The parser rebuilds the original text to recover offsets. With reasoning off, the parser still rejected two of three replies:

- One reply dropped a markdown heading and a paragraph.
- Another had four `<private_person>` placeholders but only three names.

The parser is right to reject these, because they would produce wrong offsets. Any slip discards every detection in the document.

Two smaller problems:

- Output varied at `temperature: 0`. One document parsed on one run and failed on the next.
- NVIDIA made both the model and the dataset. Whether this model saw this data during training is undocumented, so its results could be inflated.

### `meta/muse-ember` works

The new settings were `max_tokens: 16000`, `reasoning: {"effort": "low"}` and `seed: 0`. Pricing is $0.10 per million input tokens and $0.50 per million output tokens. All three replies parsed:

| Document | Input tokens | Output tokens (reasoning) | Cost | Time |
| --- | --- | --- | --- | --- |
| 786fa466 | 742 | 1,708 (1,099) | $0.00092 | 2.6 s |
| ad288ad9 | 401 | 761 (574) | $0.00042 | 2.1 s |
| 081122675 | 499 | 1,214 (860) | $0.00065 | 2.8 s |

Across the three documents, recall was 1.000 and over-redaction 0.0008.

### Next change for the LLM baseline

Ask only for the values found, such as `{"private_email": ["s.m@…"]}`. Locate each value in the original text in code, and reject any value that does not occur there. This makes the reply shorter and removes copying errors. It still meets the [plan's](implementation-plan.md) rule that the LLM adapter must ground its offsets and reject invented strings. This is not yet implemented.

## Clairic must not be cut at 0.5

Clairic returns one confidence per Category, shared by every value in it. [ADR 0004](adr/0004-clairic-list-field-confidence.md) already says this is not a per-item probability. On these documents, the confidences did not track correctness:

| Document | Field | What Clairic returned | Confidence |
| --- | --- | --- | --- |
| 786fa466 | `url` | The company URL, correct | 0.08 |
| 786fa466 | `private_phone` | The fax number, correct | 0.40 |
| 081122675 | `private_person` | "Victoria Luco", correct | 0.00001 |
| ad288ad9 | `private_phone` | Nothing; the document has no phone number | 0.996 |
| 081122675 | `url` | Nothing; the document has no URL | 0.97 |

At threshold 0.5, Clairic's recall was 0.077. That number misrepresents it. Counting every span it returns (threshold 0), its recall was 1.00, 1.00 and 0.94, with over-redaction of 0.3–1.2% per document. It made one request per document. Its remaining flaw is span edges. It sometimes includes a trailing period (`…format=pdf.`) or returns fragments such as `MKT-62` and `3`.

The earlier synthetic pilot hid this problem, because Clairic's confidences there were higher (81% recall at 0.5).

## Results

All totals cover the three documents.

| Tool | Recall | Over-redaction | Requests | Cost |
| --- | --- | --- | --- | --- |
| pii-joe decision (Jev) | 1.000 | 0.037 | ~270 | ~$0.0053 |
| Clairic, threshold 0 | 0.99 | 0.003–0.012 per document | 3 | Estimated, very small |
| Presidio | 0.929 | 0.003 | 0 (local) | $0 |
| Prompted LLM (muse-ember) | 1.000 | 0.0008 | 3 | $0.0020 |

Recall by gold label:

| Nemotron label | Spans | Characters | pii-joe | Presidio | LLM |
| --- | --- | --- | --- | --- | --- |
| url | 3 | 224 | 1.00 | 1.00 | 1.00 |
| email | 2 | 53 | 1.00 | 1.00 | 1.00 |
| first_name | 2 | 16 | 1.00 | 1.00 | 1.00 |
| last_name | 2 | 8 | 1.00 | 1.00 | 1.00 |
| phone_number | 1 | 12 | 1.00 | 1.00 | 1.00 |
| fax_number | 1 | 12 | 1.00 | 0.00 | 1.00 |
| password | 1 | 12 | 1.00 | 0.00 | 1.00 |

The LLM column follows from its total recall of 1.000: every gold character was redacted. Presidio has no password recognizer, and it missed the fax number. URLs are two-thirds of the gold characters, so they dominate the totals.

## What this means for pii-joe

On these easy documents, the cheap LLM matched pii-joe's recall, over-redacted less, and cost less than half as much. So pii-joe should not rest its case on raw accuracy on documents like these. Its advantages are elsewhere:

- It sends only the regions it needs. `exposure` already measures how much text leaves the machine, so add that to the comparison table.
- It scores each span, so users can trade recall against over-redaction with a threshold.
- Its policy is plain text, as the `url` change showed.

Over-redaction is its clear weakness, about 4% here and 34–37% on the synthetic set. The smallest regions pull neighbouring words in with the PII, as in `"phone at"`, `"My first name"` and `"is Victoria"`. Trimming spans to the PII itself would help.

## TypeSafe patterns review

We compared the [TypeSafe patterns page](https://docs.typesafe.ai/patterns) with `backends/jev.py` and `detectors/decision.py`.

**Already followed:**

- pii-joe reads Choice probabilities, not `confidence`. The page says confidence on a fixed Choice adds nothing.
- The pruning threshold of 0.05 is far below the page's 0.3 screening cut-off. This is deliberate: in privacy, a miss costs more than an extra redaction.

**Adopted: speculative fan-out.** The page recommends sending every question you may need in one request. Category questions were 20–33% of pii-joe's requests. With `fan_out`, presence and Category share one request for regions that may be classified. On the three Nemotron documents, fan-out cut requests by 26% and wall time by 33% at the same cost. The [pre-registered probe](fan-out-protocol.md) on the 30 authored documents passed all five gates, with 34% fewer requests and 10% lower cost. Fan-out is now the default. The probe results are in [evaluation.md](evaluation.md#decision-fan-out-probe).

**Not yet tested:**

1. **The `none` option in the Category Choice.** The page's Companion Noul pattern advises against a catch-all option, because it "competes with the product options for probability". pii-joe's Category Choice includes `none` (`jev.py`), and a span's score is the winning Category's probability. Any probability that goes to `none` lowers that score. The presence Noul is already the companion the page describes.
2. **No criteria on the presence Noul.** The page's Nouls name what counts as "no". pii-joe's presence question lists only the Categories. A `false` criterion, such as organization names, field labels and boilerplate, might reduce over-redaction. The page does not show the full request schema, so check the API reference first.
3. **One Noul per Category.** The page suggests this when an input can match several options. A region can hold several Categories, but a Choice picks one.

The page shows Jev examples as `jev-1.14.0`. We still use `typesafe/jev-1.13`, and [models.yaml](../configs/models.yaml) lists `typesafe/jev-1.14` as optional.

Any of these would change requests, so test each one with a pre-registered probe like the fan-out probe.
