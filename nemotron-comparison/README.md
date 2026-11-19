# Nemotron-PII comparison: findings

This folder holds a small script that runs pii-joe and three baselines on the same Nemotron-PII documents and scores them the same way. It also records what we learned in the first smoke runs on 13 November 2026, most of it about the prompted LLM baseline.

These are smoke-test results on **three documents and 12 gold spans**. They show that the pipeline works and where each tool breaks. They do not rank the tools.

## What was compared

| Tool | What it is | Where it runs |
| --- | --- | --- |
| pii-joe decision | Bisection with `typesafe/jev-1.13` | OpenRouter |
| pii-joe extraction | Clairic, single pass | Cloudflare |
| Presidio | `presidio-analyzer` with spaCy `en_core_web_lg` | Local |
| Prompted LLM | `meta/muse-ember` (first tried `nvidia/nemotron-3.5-lightning:free`) | OpenRouter |

The documents are the first three of Julian's 400-document test sample: `ds["test"].shuffle(seed=2).select(range(400))`, with uids `786fa466…`, `ad288ad9…` and `081122675…`.

Every tool is scored by pii-joe's own `character_counts`. Recall is the share of gold PII characters that were redacted. Over-redaction is the share of non-PII characters that were redacted. The scorer ignores which Category a tool assigns, so the baselines do not need to be part of pii-joe. They only need to return character offsets.

## Finding 1: Nemotron's `url` label means any URL

Nemotron labels every URL as PII. The 400-document sample has 156 `url` spans, and in a scan of all of them none was linked to a person. They are company and public pages such as `https://mckinsey.com/reports?...` and `https://adobe.com`. The dataset card lists 55+ entity types but does not define them, and the labels were assigned when the text was generated.

Our default `private_url` Category covers only "a private or person-linked URL", so under the default policy pii-joe correctly skipped those URLs and was scored as missing them. On the first document, 168 of 180 gold characters were one company URL repeated twice. pii-joe's recall there was 0.07, though it caught the only personal item, a fax number.

We chose to follow the dataset. The script uses a custom policy: v1 with `private_url` replaced by a general `url` Category ("Any URL or web address, including company, public, and internal links."). With that one change, pii-joe found every gold span on all three documents. No code or model changed, only the Category description. This demonstrates the policy flexibility we want to show.

Other Nemotron labels describe a type of data, not whether it is private: `date`, `company_name`, `city` and `customer_id`. They need the same check before a full run. The mapping in `compare.py` is a first draft and needs team sign-off.

## Finding 2: the prompted LLM

### `nvidia/nemotron-3.5-lightning:free` failed for two reasons

**Reasoning used up the token budget.** The notebook sends `reasoning: {"effort": "minimal"}`, but the model ignores it. On the 2,678-character document it spent 7,462 of its 8,000 output tokens on reasoning, and the provider stopped it (`finish_reason: "length"`). When all the tokens go to reasoning, the content is empty and `json.loads` fails with `Expecting value: char 0`. When most of them do, the JSON is cut off mid-string with `Unterminated string`. Neither the notebook nor the first version of the script checked `finish_reason`, so both failures looked like JSON bugs. This also explains the 70–100 second latencies in the notebook.

Setting `reasoning: {"enabled": false}` fixed the truncation. The same document then took 416 output tokens and 5 seconds instead of 84.

**The model cannot copy a document back exactly.** The prompt asks the model to return the whole document with each PII value replaced by a placeholder, and the parser rebuilds the original to recover offsets. With reasoning off, the parser still rejected two of three replies. On one document the model dropped a markdown heading and a paragraph. On another it wrote four `<private_person>` placeholders but listed only three names. The parser is right to reject these, because accepting them would produce wrong offsets. The format is the weak point: any copying slip discards every detection in that document.

Two smaller problems:

- Output varied at `temperature: 0`. The second document parsed on one run and failed on another.
- NVIDIA produced both the model and the dataset. Training-data overlap is undocumented, so a strong result from this model could be inflated.

### `meta/muse-ember` worked

We switched to `meta/muse-ember` ($0.10 per million input tokens, $0.50 per million output tokens) with `max_tokens: 16000`, `reasoning: {"effort": "low"}` and `seed: 0`. All three replies parsed.

| Document | Input tokens | Output tokens (reasoning) | Cost | Time |
| --- | --- | --- | --- | --- |
| 786fa466 | 742 | 1,708 (1,099) | $0.00092 | 2.6 s |
| ad288ad9 | 401 | 761 (574) | $0.00042 | 2.1 s |
| 081122675 | 499 | 1,214 (860) | $0.00065 | 2.8 s |

Its recall was 1.00 and its over-redaction 0.0008 across the three documents. The LLM baseline in `compare.py` uses these settings. It also raises an error when `finish_reason` is not `stop`.

### Recommended next change

Ask the LLM only for the values it found, such as `{"private_email": ["s.m@…"]}`, and locate each value in the original text in code. Reject any value that does not occur in the text. The reply gets much shorter, copying errors disappear, and it still meets the plan's rule that the LLM adapter must ground its offsets and reject invented strings. This is not implemented yet.

## Finding 3: Clairic's scores are not per-span probabilities

Clairic returns one confidence per Category, shared by every value in that Category. ADR 0004 already says this is not an item-correctness probability. On these documents the confidences were low and did not track correctness. A correct company URL scored 0.08, and the correct name "Victoria Luco" scored 0.00001. Meanwhile the phone field scored 0.996 on a document with no phone number.

At a 0.5 threshold Clairic's recall was 0.077, which misrepresents it. Counting every span it returns (threshold 0), its recall was 1.00, 1.00 and 0.94, with over-redaction of 0.3–1.2%, from one request per document. `compare.py` now scores Clairic at threshold 0 and every other tool at 0.5. Clairic's remaining flaw is span edges: it sometimes includes a trailing period (`…format=pdf.`) or returns fragments such as `MKT-62` and `3`.

## Results

All four tools, threshold 0.5 (Clairic at 0), totals over the three documents:

| Tool | Recall | Over-redaction | Requests | Cost |
| --- | --- | --- | --- | --- |
| pii-joe decision (Jev) | 1.000 | 0.037 | ~270 | ~$0.0053 |
| Clairic (threshold 0) | 0.99 | 0.003–0.012 per document | 3 | estimated, very small |
| Presidio | 0.929 | 0.003 | 0 (local) | $0 |
| Prompted LLM (muse-ember) | 1.000 | 0.0008 | 3 | $0.0020 |

The Clairic row comes from a diagnosis rerun at threshold 0. The other rows come from one `compare.py` run. Recall by gold label:

| Nemotron label | Spans | Characters | pii-joe | Presidio | LLM |
| --- | --- | --- | --- | --- | --- |
| url | 3 | 224 | 1.00 | 1.00 | 1.00 |
| email | 2 | 53 | 1.00 | 1.00 | 1.00 |
| first_name | 2 | 16 | 1.00 | 1.00 | 1.00 |
| last_name | 2 | 8 | 1.00 | 1.00 | 1.00 |
| phone_number | 1 | 12 | 1.00 | 1.00 | 1.00 |
| fax_number | 1 | 12 | 1.00 | 0.00 | 1.00 |
| password | 1 | 12 | 1.00 | 0.00 | 1.00 |

The LLM column follows from its total recall of 1.000, which means every gold character was redacted. Presidio has no password recognizer, and it did not flag the fax number as a phone number. URLs are two-thirds of the gold characters here, so they dominate the totals.

## What this means for pii-joe

On these easy documents, the cheap LLM matched pii-joe's recall, over-redacted less, and cost less than half as much. pii-joe's case is not raw accuracy on documents like these. Its advantages are elsewhere:

- It sends only the regions it needs, and our scorer already measures how much text leaves the machine.
- It returns a score per span, so users can trade recall against over-redaction with a threshold.
- Its policy is plain text, as Finding 1 showed.

pii-joe's clear weakness is over-redaction, about 4% here. Its smallest regions drag neighbouring words in with the PII, as in `"phone at"`, `"My first name"` and `"is Victoria"`. Trimming spans to the PII itself would help.

## Decision fan-out

TypeSafe's patterns page recommends asking several questions in one request. pii-joe asked presence and Category in separate requests. We added `DecisionConfig.fan_out`, which asks both in one request for regions that may be classified. On these three documents it cut requests by 26% and wall time by 33% at the same cost. A pre-registered probe on the 30 authored development documents then passed all five gates, with 34% fewer requests and 10% lower cost. Fan-out is now the default on `main` (PR #1). This branch predates that merge, so `compare.py` here runs the older separate-request detector.

## Notes for the evaluator notebook

- The Presidio cell saves `"id": idx` (the row number). The LLM output and the gold use `uid`, so Presidio's predictions cannot be joined to the gold as written.
- The Presidio map sends `LOCATION` to `private_address` and `DATE_TIME` to `private_date`. Those flag every city and date, which the scorer counts as over-redaction.
- `src/pii_joe/pii_data_test.py` fails `mypy`, and files under `src/` ship in the package. The notebook and download script belong in `notebooks/` and `scripts/`.

## Running it

From the repo root, with `.env` holding `OPENROUTER_API_KEY`, `CLOUDFLARE_API_KEY` and `CLOUDFLARE_ACCOUNT_ID`:

```bash
uv venv .venv-compare
uv pip install -p .venv-compare -e ".[openrouter]" python-dotenv presidio-analyzer pandas pyarrow "certifi>=2026.10.19"
.venv-compare/bin/python -m spacy download en_core_web_lg
.venv-compare/bin/python nemotron-comparison/compare.py data/nemotron_test_400.parquet 3
```

The second argument is the number of documents. Each tool (Jev, Clairic, Clef) has its own budget of 200 requests and $0.02 per document, so one tool failing cannot stop the others. The script prints why each budget stopped. Three documents cost about $0.008 in total across all tools. Document text is synthetic. It is sent to OpenRouter and Cloudflare, and nothing is written to disk.
