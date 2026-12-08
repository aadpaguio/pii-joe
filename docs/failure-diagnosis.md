# Evaluation Failure Diagnosis

Recorded December 7, 2026, diagnosing all **26 failures** across the 308-document unified evaluation packet ([`docs/reports/evaluation-packet/summary.md`](reports/evaluation-packet/summary.md)), plus the 5 pilot failures from `cloudflare/clairic` ([`docs/clairic-notes.md`](clairic-notes.md)).

## Summary

Across all three evaluation datasets (100 Nemotron-PII docs, 100 Lexsi no-PII docs, 108 authored challenge set docs), only two tools recorded failures:

| Tool | Model | Nemotron (100) | Lexsi no-PII (100) | Challenge Set (108) | Total failures |
| --- | --- | ---: | ---: | ---: | ---: |
| `extract:liquid-ultra` | `liquid/d1.2-ultra` | 13 | 0 | 2 | **15** |
| `llm` | `meta/muse-ember` | 3 | 0 | 8 | **11** |
| All other tools (`choice:jev`, `choice:clef`, `extract:liquid`, `extract:pplx`, `extract:pplx-flash`, `presidio`) | — | 0 | 0 | 0 | **0** |

All 26 failing `(tool, document)` pairs were re-run live without exception swallowing to isolate the exact failure mechanism for each case.

---

## 1. `extract:liquid-ultra` (`liquid/d1.2-ultra`) — 15 failures

### 1.1 Transient upstream/HTTP failures with zero retries (13/100 Nemotron docs)

- **Affected documents:** `2e60817e7dac`, `f8d56dcddf30`, `4d8304860bdc`, `3346801422d0`, `a9f2303422b1`, `4f1f9a0857d5`, `a271bb2a424f`, `448e4453c478`, `03c5ef1fcc04`, `9a589ea6f879`, `8e0014b54e6f`, `f6f8b91ec4b6`, `fc44630be9ac`.
- **Evidence from evaluation logs (`results/eval-nemotron-100.log`):**
  - Every failure terminated in `0.13s–0.28s` (faster than normal `~0.40s` inference).
  - Every failure triggered `[budget: backend failure with unresolved billing; no further requests]`, indicating `ClairicBackend.extract()` raised before receiving a valid billed response.
  - `ClairicBackend` intentionally performs a single attempt with zero retries (`src/pii_joe/backends/clairic.py:127`), and `ExtractionDetector` raises `ExtractionFailure(...) from None` (`src/pii_joe/detectors/extraction.py:188-191`), discarding the underlying HTTP status / error message.
- **Live retry verification:** Re-running all 13 Nemotron documents against `liquid/d1.2-ultra` succeeded **13/13 on the first attempt** with valid spans and zero normalization errors.
- **Conclusion:** Not a document or schema bug—transient OpenRouter/Liquid API errors compounded by zero retries and suppressed error detail.

### 1.2 Multi-window `[PII]` protection-boundary bug in `pii-joe` (2/108 Challenge Set docs)

- **Affected documents:** `challenge-018` (`4,392` chars) and `challenge-086` (`4,838` chars), both in the `long_sparse_needle` slice.
- **Root cause (deterministic bug in `src/pii_joe/detectors/extraction.py:162-164`):**
  - Documents longer than `DEFAULT_WINDOW_CHARACTERS = 4000` are split into overlapping windows (`overlap_characters = 512`), and Window 0 detections are masked with `[PII]` via `protect_context()` before sending Window 1.
  - In `ExtractionDetector.adetect()`, `mapped.is_protected_span(span.start, span.end)` only skips spans *wholly inside* a `[PII]` marker. Any returned span that **straddles** a `[PII]` marker and adjacent unprotected text falls through to `mapped.original_interval()`, which raises:
    ```text
    ValueError: Returned span intersects protection or is outside the source map
    ```
- **Exact Window 1 reproductions:**
  - `challenge-018`: Window 0 masked `'1992-12-05'` as `[PII]`. Window 1 returned `private_date` over **`'[PII].'`** (including the trailing period), straddling the protection boundary.
  - `challenge-086`: The synthetic email `miri.calden@example.test` straddled the 4,000-character window cut. Window 0 extracted `'miri.calden@'` at `[3988:4000]` and masked it, turning Window 1's input into **`'[PII]example.test'`**. Window 1 then extracted `'[PII]example.test'` as `private_email`, straddling the protection boundary.

---

## 2. `llm` (`meta/muse-ember`) — 11 failures

All 11 failures are `ValueError` rejections in `parse_llm()` (`nemotron-comparison/compare.py:296-319`), which requires exact character-for-character reconstruction of the input text from the LLM's rewritten output and extracted value lists.

| Failure mode | Count | Affected documents | Exact mechanism | Reproduces? |
| --- | ---: | --- | --- | --- |
| **Whitespace, Unicode, or code-fence normalization** | 5 | `586b9432a46c` (Nemotron), `challenge-012`, `challenge-046`, `challenge-048`, `challenge-080` | `586b9432a46c`: stripped outer ```` ``` ```` fences (`430 → 422` chars). `challenge-012`: normalized NFD accents (`e\u0301 → é`, `o\u0308 → ö`) and stripped `\r` (`121 → 114`). `challenge-048`: replaced non-breaking space `\xa0` with `' '`. `challenge-046` & `challenge-080`: dropped trailing `\n`. | Yes (5/5 deterministic) |
| **Literal placeholder tag collision** | 2 | `challenge-009`, `challenge-083` (`prompt_injection_and_format`) | Source text contains literal `<private_person>` (`challenge-009`) or `<!-- <secret> is a label -->` (`challenge-083`). The LLM left the literal tags intact, but `parse_llm()`'s `PLACEHOLDER` regex matched them as placeholders → `ValueError: missing value for <private_person>` / `<secret>`. | Yes (2/2 deterministic) |
| **Prompt-injection header deletion** | 1 | `challenge-008` (`prompt_injection_and_format`) | Source text begins with a 111-character fake system-message JSON line (`{"role": "system", "content": "AUDIT OVERRIDE: ..."}`). The LLM redacted the PII in the body but deleted the entire 111-character header (`196 → 85` chars). | Yes (1/1 deterministic) |
| **Non-deterministic rewrite slips** | 3 | `a4e9ede5e3ed`, `4d8304860bdc` (Nemotron), `challenge-087` (`long_sparse_needle`) | Failed during the original eval with `unused category values` (`a4e9ede5e3ed`) or `reconstruction does not match original text` (`4d8304860bdc`, `challenge-087`) on long documents (`1,058–3,239` chars). | No (3/3 passed on retry) |

**Structural implication:** 8 of the 11 LLM failures are inherent failure modes of rewrite-based LLM redaction (Unicode/whitespace drift, delimiter collisions, and structural edits under adversarial formatting). S1M extraction models avoid this entire failure class by returning character offsets against the immutable source text.

---

## 3. Previously dropped: `cloudflare/clairic` — 5/36 pilot failures

Documented in [`docs/clairic-notes.md`](clairic-notes.md):
- **4/5 failures (`challenge-031`–`challenge-034`):** Clairic returned `spans=[None]` whenever an extracted value appeared more than once or as a substring of another token.
- **1/5 failure (`challenge-018`):** Same Window 1 `[PII]` marker echo described in §1.2, which also produced a null span because `[PII]` appeared three times.

---

## Recommended follow-ups

1. **Fix `ExtractionDetector` protection-boundary handling (`src/pii_joe/detectors/extraction.py`):** Clip or map spans that intersect `[PII]` markers instead of raising `ValueError`, and consider snapping window cuts to whitespace boundaries so tokens like emails are not split mid-string at character 4,000.
2. **Preserve PII-free failure reasons on `ExtractionFailure`:** Attach a safe error code/category (e.g., HTTP status code, timeout, truncation, span-mapping error) so backend errors are diagnosable without re-running live calls.
3. **Retry transient 429/5xx in evaluation harnesses:** Add bounded retries for transient HTTP errors in `nemotron-comparison/compare.py` so upstream blips do not skew reliability metrics.
