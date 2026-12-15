# Appendix: AI Provenance

> **Purpose & Scope**
> For transparency, this appendix documents how we used AI coding assistants via T3 Code during the development of `pii-joe` (Oct 20 – Dec 2, 2026), what pre-existing design specifications guided the initial build, and where we directed architecture, evaluation, and design choices.
>
> **Note on quotes:** The blockquotes below are **snippets** of our verbatim prompts and responses from T3 Code threads, excerpted for readability due to the length of the full transcripts.

---

## 1. Summary of AI Assistance & In-Repo Markers

Across the `47` commits on `main` (`41` by Arnald Paguio—`38` direct commits and `3` PR merges—and `6` by Julian Blackthorn covering dataset conversion, the Presidio/LLM evaluator notebook, and initial Clef integration), we used AI models to assist with implementation, refactoring, debugging, test authoring, documentation drafting, and synthetic challenge set fixture generation. We directed all architectural choices, experimental hypotheses, budget and safety constraints, pull request merges, and final verification against live API probes and test suites.

| Dates | Workstream | Models Used (T3 Code) | Explicit Evidence |
| :--- | :--- | :--- | :--- |
| Oct 20–22 | Core library bootstrap, Jev/Clairic adapters, bisection, bounded harness, batching/chunk/policy studies, TLS hardening | GPT-6.1 Sol (`codex`) | Commit `c31f0b4`–Commit `1e1a571` (`21` local checkpoint refs in `refs/t3/checkpoints/`) |
| Oct 23 | Interactive HTML code guide (`docs/PII-Joe Code Guide.html`) | Claude Opus 5.5 | `Co-Authored-By:` trailer on Commit `7fce29a`, HTML meta tag (`7` checkpoint refs) |
| Oct 31 | Decision model lineup ADR & plain-English `README.md` rewrite | Claude Opus 5.5 (+ Haiku 5.5 subagent) | `Co-Authored-By:` trailer on Commit `2be7803` |
| Nov 13 | Decision fan-out probe & adoption (`PR #1`), Nemotron-PII comparison script | Claude Opus 5.5 (+ Haiku 5.5 subagent) | `Co-Authored-By:` trailers on Commit `e115c83`, Commit `92400f3`, Commit `07d1687` |
| Nov 19 | OpenRouter Extractions migration (`PR #2`), per-item confidence (ADR 0006), `JulianBranch` budget/failure isolation & no-PII eval (`PR #3`) | Claude Opus 5.5 (+ Haiku 5.5 subagents) | `Co-Authored-By:` trailers on Commit `9aa0628`–Commit `9d5a8e2` (8 commits) |
| Nov 25 | 108-doc multi-model synthetic challenge set, extraction fixes, unified 308-doc evaluation packet | Gemini 4 Neon (orchestration & 36 docs), Claude Sonnet 5.5 (36 docs), GPT-6.1 Terra (36 docs) | Commit `7730ea2`, Commit `3b246f7`; `docs/evaluation-plan.md` and per-doc `author_model` fields in `metrics.json` |
| Dec 2 | Paper drafting assistance & terminology review | Gemini 4 Neon | T3 Code thread (*Research on PII Redaction and System One Models*; no code commits) |

- **Git commit trailers:** `13` of `47` commits on `main` carry `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Earlier Codex commits and Nov 25 Gemini commits did not emit `Co-Authored-By` trailers and are documented above via T3 Code thread records and local checkpoint refs.
- **Synthetic dataset provenance:** All `108` authored challenge set documents explicitly record `author_model` (`gemini-4-neon`, `claude-sonnet-5-5`, `gpt-6.1-terra`) in `docs/reports/evaluation-packet/challenge-set-108/metrics.json` and `docs/evaluation-plan.md`.

---

## 2. Project Genesis & How the Initial Build Started

The bulk of the initial codebase (**21 commits**, from Commit `c31f0b4` on Oct 20 through Commit `1e1a571` on Oct 22) was built inside a single OpenAI Codex (`gpt-6.1-sol`) thread (*Create GitHub Repository*, 21 local checkpoint turns).

Importantly, the model did **not** invent our system architecture from scratch. Before the Git repository or any Python code existed, we had already written and documented the design in the workspace:

- **`project_proposal_submission.pdf`** (Oct 16) — our course project proposal establishing the problem, dual-paradigm S1M approach, and evaluation goals.
- **`docs/implementation-plan.md`** (256 lines) — our stage-by-stage engineering specification, package layout (`src/pii_joe/`), offline-first testing rules, and live contract-probing gates ("no guessed API schemas").
- **`GLOSSARY.md`** — our shared terminology (`Enclosing` vs. `Exact` spans, `Policy`, `Detection`, `Detector`, etc.).
- **Initial Architecture Decision Records:**
  - `docs/adr/0001-library-not-service.md` — build an installable async-first Python library, not a web service.
  - `docs/adr/0002-detect-by-model-type-shared-redaction.md` — separate detector implementations by model type, sharing one `Policy`, `Detection`, redaction, restoration, and propagation layer.
  - `docs/adr/0003-bisection-and-single-pass-are-separate-contributions.md` — treat decision-model bisection (`Enclosing` spans) and single-pass extraction (`Exact` spans) as two independently evaluated contributions.

We kicked off the repository and implementation against that plan in the opening prompt:

- **Oct 20 — Bootstrapping the repo from our pre-written design** *(Thread: Create GitHub Repository)*
  > "create a new github repo. lets start the [implementation-plan.md](docs/implementation-plan.md) u can spin up small subagents. be mindful of usage."

**Initial milestone progression in that thread (Oct 20–22):**
- **Commit `c31f0b4`** — Bootstrapped the private GitHub repo (`aadpaguio/pii-joe`), core library types/redaction/propagation, CI, and 30+5 synthetic probe fixtures (31 files, 1,613 insertions) directly following `docs/implementation-plan.md`.
- **Commit `19fb8b8`, Commit `592c067`, Commit `405bb4b`** — Live-probed OpenRouter (Jev) and Cloudflare (Clairic) API contracts before implementing adapters, recording field-confidence provenance.
- **Commit `93aa173`, Commit `fe26682`, Commit `aca046e`, Commit `aad799f`, Commit `e57f4f5`** — Implemented `DecisionDetector` (bisection), `ExtractionDetector` (Clairic + protected windows), the bounded resumable evaluation harness, and the first paired pilot + Jupyter demo.
- **Commit `bc6c2b6` through Commit `1e1a571`** — Our direct steering and course corrections on notebook/API clarity, span-trimming & propagation bug fixes, the Jev batching probe, the Jev miss-taxonomy & chunk-size study, the Policy `v1` vs. `v2` wording study, and the emSign TLS security remediation.

---

## 3. Deliberate Architecture & Design Choices (Verbatim Snippets)

### A. Decision-Model Architecture (Jev, Clef, Chunking, Fan-Out, & Model Lineup)

- **Oct 20 — Diagnosing Jev's 11% misses & measuring the chunk-size tradeoff** *(Thread: Create GitHub Repository)*
  > "Find out why Jev misses that 11%.
  >
  > Categorize them. For example, use the saved results to sort each miss into “gave up too early” or “said yes, then said none.”
  >
  > Test Jev’s chunk size. Try stopping at 1 or 2 words instead of 3. Smaller chunks should black out less innocent text but take more requests. That trade-off is worth showing in the paper."
  - *Outcome:* Confirmed misses came from `none` classifications (43 chars) and below-threshold scores (8 chars) rather than premature pruning, and published the 1/2/3-word tradeoff study (Commit `bfdfac3`, Commit `1af6d6f`, `docs/jev-chunk-study.md`).

- **Oct 31 — Expanding our decision-model lineup on OpenRouter** *(Thread: Find Jev Alternatives on OpenRouter)*
  > "i want you to scope out good Jev style alternatives available via openrouter. ... give me three more i could try. i like liquid."
  >
  > "how is drex nace-ai/drex-v2.0"
  >
  > "microsoft/microsoft-decision-1 — try the one above, then decide. i just want a bit of variety. i think jev + 4 is the play"
  >
  > "okay theres a jev 1.14, and a perplexity/pplx-decider-flash-v1.2 maybe thats the play"
  >
  > "document this as our model choices"
  - *Outcome:* Recorded `docs/adr/0005-decision-model-lineup.md` and updated `configs/models.yaml` (Commit `2be7803`).

- **Nov 13 — Adopting parallel decision fan-out via a pre-registered probe** *(Thread: Review Julian's Branch Progress)*
  > "read the jev typesafe patterns page: https://docs.typesafe.ai/patterns — we might be missing some best practices with jev/decision models"
  >
  > "cuz i think fan out might be helpful reducing the number of requests"
  >
  > "do the probe, if it checks out push merge pull"
  - *Outcome:* Pre-registered the fan-out probe (Commit `e115c83`), passed all 5 gates, and adopted fan-out as the default via `PR #1` (Commit `92400f3`, Commit `43c956b`, `docs/fan-out-protocol.md`).

- **Nov 19 & Nov 25 — Routing Clef through OpenRouter instead of a custom backend** *(Threads: Julian's Global Budget Test Errors; Explore S1MS Evaluation Ablations)*
  > "clef is also available via openrouter, we don't need the clef backend at least for the test"
  >
  > "why is clef distinguished from pii-joe?"
  >
  > "okay. s1m choice s1m extraction llm and presidio. that's it. clef doesn't need the clef backend its available on openrouter."
  - *Outcome:* Unified Clef under `OpenRouterDecisionBackend(model="cloudflare/clef")` (Commit `1d2f2a0`) and organized our evaluation comparisons cleanly into four families: S1M choice, S1M extraction, LLM, and Presidio.

---

### B. Extraction-Model Architecture (OpenRouter Migration, Per-Item Confidence, Windowing, & Clairic Sunset)

- **Nov 19 — Investigating Clairic's repeated-value bug & pivoting to OpenRouter Extractions** *(Thread: Julian's Global Budget Test Errors)*
  > "try another probe, not related to PII"
  >
  > "clairic is available in openrouter now cloudflare/clairic try it that way maybe"
  >
  > "try a different model through openrouter. LiquidAI: d1.2 can also do extraction a think, do a quick probe. liquid/d1.2"
  >
  > "since clairic is now on openrouter anyway, time to rewrite the backend for openrouter use?"
  - *Outcome:* Proved Clairic's `null` span on repeated values was a general model bug (not PII-specific), migrated extraction to OpenRouter's `/api/alpha/extractions` (Commit `3312b6a`), and enabled Liquid `d1.2` / `d1.2-ultra` and Perplexity decider models on the same backend (`PR #2`, Commit `56fa44b`).

- **Nov 19 — Switching from field-level to per-item confidence scoring** *(Thread: Julian's Global Budget Test Errors)*
  > "wait d1.2 has per answr confidences? that's so much better though"
  >
  > "if clairic supports per item confidence, we shift to that,."
  - *Outcome:* Shifted extraction scoring to per-item `confidences[i]` and superseded ADR 0004 with `docs/adr/0006-extraction-item-confidence.md` (Commit `eb6cbb5`).

- **Nov 25 — Questioning extraction windowing & documenting Clairic's limitations** *(Thread: Explore S1MS Evaluation Ablations)*
  > "can you explain why we do this 'Before sending the second piece, we hide any PII we already found in the overlap by replacing it with `[PII]`.'"
  >
  > "how are we splitting text? based on the model's documented context window?"
  >
  > "splitting by sentence for extraction models doesn't make sense..."
  >
  > "whats a sustainable direction for this for the api from a user perspective, how do we reconcile this."
  >
  > "clairic sucks, just note its failures, we can do with the other extraction models. make a clairic note in docs — and proceed with the others"
  - *Outcome:* Moved default window sizing onto `BackendCapabilities` (so callers don't get unnecessary 4,000-char splits), dropped `[PII]` echo spans inside protected segments, and documented Clairic's failures in `docs/clairic-notes.md` (Commit `7730ea2`).

---

### C. Policy Design & Evaluation Alignment

- **Nov 13 — Aligning policy categories to the dataset to demonstrate flexibility** *(Thread: Review Julian's Branch Progress)*
  > "why is pii-joe so low? probably a policy issue?"
  >
  > "wait so are some of the urls actual gold targets?"
  >
  > "in the nemotron dataset, is a url an actual category target?"
  >
  > "follow the dataset, add url in general as a category. we want to demonstrate pii-joe's flexibility"
  >
  > "the recall stats are for url? or broadly?"
  - *Outcome:* Confirmed URLs were 66% of gold characters in the Nemotron smoke sample; adding a general `url` category immediately brought `pii-joe` to 1.00 recall on the smoke docs and demonstrated runtime policy flexibility (`docs/nemotron-smoke-comparison.md`).

- **Nov 25 — Auditing policies & running on Policy v2** *(Thread: Explore S1MS Evaluation Ablations)*
  > "review the policies we're using, anyting we missed?"
  >
  > "run on v2, yes fix the llm. where is the v2 policy again?"

---

### D. Evaluation Design, Multi-Model Challenge Set, & Unified Evaluation Packet

- **Nov 13 — Keeping baselines separate from `pii-joe` core & choosing a working LLM baseline** *(Thread: Review Julian's Branch Progress)*
  > "presidio and LLM aren't necessarily supposed to be incorporated into pii-joe. it should however for evaluation purposes be runnable for a fair comparison with pii-joe"
  >
  > "run a really small sample, test a script testing one decision model from pii joe, presidio, and the LLM"
  >
  > "okay some failures with the llm diagnose why"
  >
  > "relax token limits a bit, choose a different model. i have tokens to spend in openroutert try meta/muse-ember its very cheap"
  >
  > "new folder, add a readme of our findings, especially regarding the LLM"
  >
  > "document our findings here in this thread in docs"
  - *Outcome:* Kept Presidio and prompted LLM strictly as evaluation baselines (`nemotron-comparison/`), diagnosed the free Nemotron LLM reasoning-token exhaustion bug, and documented our findings (Commit `07d1687`, `docs/nemotron-smoke-comparison.md`).

- **Nov 19 — Stress-testing on no-PII data & isolating per-tool budgets** *(Thread: Julian's Global Budget Test Errors)*
  > "check the latest on julian's branch, think when he ran his test, he got errors about a global budget"
  >
  > "we will be testing samples actually that don't contain PII"
  >
  > "expand the budgets, do 10 nemotron and 10 non pii. give me the results"
  - *Outcome:* Gave each comparison tool its own budget (Commit `821cab7`), isolated per-document failures so one flaky call didn't wipe out a tool's entire run (Commit `9d5a8e2`), and measured false-positive rates on Lexsi no-PII (Commit `1d2f2a0`, merged in `PR #3` Commit `37e2053`).

- **Nov 25 — Designing multi-model ablations & the unified 308-doc evaluation packet** *(Thread: Explore S1MS Evaluation Ablations)*
  > "want you to scope the latest of the repo, I want to explore potential ablations with the evaluation set. we currently just use nemotron pii set, and we want to determine potential examples that might trip up or reveal the advantages of the s1ms."
  >
  > "write a doc for evaluation. in plain english. and prepare for a single run. review the ablation sets, do you think we can expand the number of examples? ask different models to contribute to avoid biases towards a single model. prolly sonnet and terra. give me an estimated cost."
  >
  > "want to ensure the final output of the evaluation is clear, i want to hand a packet to my teammate so he can analyze the results easily, where we at"
  >
  > "yes want a clean summary md to navigate the packet, a summary csv, a raw csv (or wahtever format you choose)."
  >
  > "wait did this include the base evaluations? ... I want an entire packet containing everything, dont need to rerun ablations obviously. but we need to revise the packet name and summary.md etc"
  - *Outcome:* Created the 108-doc multi-model challenge set (`tests/fixtures/challenge-set.jsonl`, 36 docs each from Gemini 4 Neon, Claude Sonnet 5.5, and GPT-6.1 Terra; Commit `7730ea2`), `docs/evaluation-plan.md`, and the unified text-free 308-doc packet (`docs/reports/evaluation-packet/`, Commit `3b246f7`).

---

### E. Security Hygiene & Paper Framing

- **Oct 22 — Proactively auditing the emSign CA security incident** *(Thread: Create GitHub Repository)*
  > "https://discuss.python.org/t/information-for-python-users-regarding-emudhra-emsign-ca-certificate-security-incident/109576/6 — read this, assess what I need to do to protect this repo."
  >
  > "write a brief handoff md here in chat i can pass to new projects to check"
  - *Outcome:* Upgraded `uv` / `certifi` / Homebrew CA bundle and documented remediation in `docs/tls-security.md` (Commit `9aba07f`, Commit `1e1a571`).
