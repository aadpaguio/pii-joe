# PII-Joe implementation plan

Status: started, October 20, 2026. The first shared-core milestone is implemented and checked offline; live contracts and both concrete Detectors remain pending. This plan follows the [glossary](../GLOSSARY.md), [ADR 0001](adr/0001-library-not-service.md), [ADR 0002](adr/0002-detect-by-model-type-shared-redaction.md), and [ADR 0003](adr/0003-bisection-and-single-pass-are-separate-contributions.md). Proposed implementation details below do not silently amend those decisions.

## Outcome and scope

Deliver an installable, async-first Python library with two independently evaluated contributions:

1. Decision-model PII location by bisection, returning Enclosing spans.
2. Extraction-model PII location in one request per input window, returning Exact spans.

Both paths use the same Policy, Detection, redaction, propagation, evaluation, and demo. Baselines implement the same Detector interface. The final comparison covers character recall, over-redaction, latency, cost, model calls, calibration, and offsite exposure. Report single-request extraction separately from long-document windowing and provider-internal inference passes.

The required integration is one `PIIGuard` around one framework's LLM call. A service, additional framework integrations, custom-policy experiments, adversarial evaluation, and a bisection/Clairic hybrid are outside the core schedule. Custom Categories remain supported by the data model.

## Work order and calendar

The four implementation weeks run October 20–November 16. The remaining time before December 11 is for repeat runs, analysis, writing, and presentation preparation. The November 6 report needs preliminary evidence from **both** contributions before full runs finish.

| Stage | Dates | Deliverables | Exit condition |
| --- | --- | --- | --- |
| 0. Probe and freeze contracts | Oct 20–22 | Synthetic labeled probe set; one decision-model probe; Clairic probe; response fixtures; access and license register | Probability and offset behavior recorded, or a concrete blocker and fallback recorded; no guessed API schemas |
| 1. First working library | Oct 20–26 | Package; shared types; redaction/restore; backend protocols; one decision adapter; Clairic adapter; normalized data loader | Public API works with deterministic fake backends and accessible live backends; synthetic probes run end to end |
| 2. Bisection and demo | Oct 27–Nov 2 | Full stopping/pruning rules; exposure accounting; extraction windows; heat map; small paired evaluation | Same documents produce comparable metrics for both contributions; slider causes zero model calls |
| 3. Comparisons and integration | Nov 3–9 | Baseline adapters; selected additional decision models; `PIIGuard`; report; full-run launch | Nov 6 report submitted; model matrix frozen; runs resumable and reproducible |
| 4. Calibration and analysis | Nov 10–16 | Validation-fitted calibration; threshold/pruning reruns; plots; paired comparisons | Held-out results and limitations documented; both contributions analyzed separately |
| Finalization | Nov 17–Dec 7 | Resolve failed runs; write-up; runnable examples; slides; reproducibility instructions | Clean-environment reproduction and demo rehearsal complete |
| Submission | Dec 8–11 | Group presentation Dec 8–10, slot TBD; code and final write-up Dec 11 | Artifacts match final run manifests and claims |

Suggested two-person split, to confirm at kickoff: Arnald owns shared library/redaction and decision bisection; groupmate owns extraction and data/evaluation. Each reviews the other's offset handling and probability interpretation. Joint ownership: access decisions, baseline selection, report, and final analysis. These are workstreams, not prerequisites for starting shared infrastructure.

## Stage 0: answer the questions that can invalidate the harness

- [x] Create 30 hand-written synthetic documents with gold character spans: clean negatives, isolated PII, dense PII, repeated values, ambiguous Categories, sentence-boundary cases, Unicode/emoji/combining marks, and values at window edges. Reserve a separate hard-case set for final reporting.
- [x] Run combined yes/no and Category-choice questions on one accessible decision model. Capture the exact model identifier, endpoint, SDK version, response envelope, probability vectors, latency, usage, and failure modes. This first probe can ask about gold chunks; it need not wait for bisection.
- [x] Send all Categories as Clairic list-of-text fields in one request. Inspect empty, singleton, and multi-item lists; per-item versus field metadata; truncation; and offset/value agreement. Use synthetic content for shareable fixtures.
- [ ] Check live access to Clairic, Jev/OpenRouter, and d1; separately check BU SCC GPU availability. Missing access must not hold up model-independent work. Record credentials as available/missing without storing their values.
- [ ] Freeze the eight default Categories and descriptions from the authoritative Privacy Filter model material; check the exact mapping for each dataset and baseline. Do not guess names from memory.
- [ ] Record terms for every dataset/model, including permission to send dataset text to hosted inference. Begin hosted experiments with authored synthetic text while this is unresolved.
- [ ] Produce `docs/backend-probes.md`, `configs/models.yaml`, and `docs/data-and-model-access.md` during implementation. Each entry records verified facts, unknowns, sources, and check date.

### Verified research and contract gates

Research below was checked October 20 using small research agents and primary sources. Documentation is evidence for the plan; no credentials or live inference were exercised.

**Clairic.** The [model reference](https://developers.cloudflare.com/workers-ai/models/clairic/) documents the REST route `POST https://api.cloudflare.com/client/v4/accounts/{ACCOUNT_ID}/ai/run/@cf/cloudflare/clairic`, Bearer authentication, and `model`, `state`, and `fields` inputs. List fields use `type: list` and `items: text`. Its list example has parallel `value`/`spans` arrays and one field `confidence`, without `p_null` or per-item probabilities. It lists a 65,536-token context window but also 8,192-token per-pass packing; responses include `truncated` and `usage.passes`. These limits need live probing, not a hard-coded maximum inferred from one number. The docs call offsets characters but do not settle Unicode units or end inclusivity.

The [extraction concepts](https://developers.cloudflare.com/workers-ai/concepts/extraction-models/) distinguish empty lists from scalar `null` results. Therefore, the handoff's fallback of `1 - p_null` cannot yet be assumed for list fields. **Gate before probability-bearing live extraction:** prefer verified per-item probabilities, then the agreed field `1 - p_null` when actually present. If only field `confidence` exists, record a short ADR clarification proposing its use with explicit `field_confidence` provenance and separate calibration. Do not fabricate `p_null`, silently assign 1.0, or launch comparable confidence curves before resolving this. Keep synthetic backend work moving meanwhile.

**Decision API.** The [official TypeSafe Python SDK](https://github.com/typesafe-ai/typesafe-sdk-python) is the starting reference, not a third-party compatibility spec. Pin the SDK/adapter and verify its actual response types for yes/no and choice questions. Treat direct TypeSafe and OpenRouter as separate transport configurations until their payloads and probabilities are confirmed equivalent. Do not assume Jev compatibility guarantees identical usage, errors, or deployment behavior across providers.

**Data.** The [PII-Masking-300k license](https://huggingface.co/datasets/ai4privacy/pii-masking-300k/blob/main/LICENSE.md) specifies academic/non-commercial use with acknowledgment and contains restrictions concerning redistribution, uploads, sharing, and derivatives. Record the applicable permission before hosted runs or publication of samples; do not interpret an available download as unrestricted redistribution. Other dataset and model licenses remain explicit checks.

## Repository and package structure

Use a `src` layout and keep heavy baseline/framework dependencies optional. Select and pin Python/dependency versions when bootstrapping; add formatting, type checks, and offline tests to CI. Do not require hosted credentials to import or test the core library.

```text
pyproject.toml
src/pii_joe/
  __init__.py              # supported public API only
  types.py                # Span, Detection, Redaction, metadata
  policy.py               # Category, Policy.default()
  redaction.py            # redact(), restore(), overlap handling
  propagation.py          # identical Exact-value occurrences
  offsets.py              # original/submitted text mappings
  detectors/
    base.py               # shared Detector contract and sync wrapper
    decision.py           # sentence roots and bisection scheduler
    extraction.py         # windows, span normalization, deduplication
  backends/
    base.py               # decision/extraction protocols and capabilities
    jev.py                # initial decision transport
    clairic.py            # initial extraction transport
  baselines/              # Presidio, Privacy Filter, Liquid, LLM adapters
  guard.py                # PIIGuard orchestration
eval/
  datasets/               # loaders and explicit Category mappings
  metrics.py
  calibration.py
  run.py                  # bounded, resumable execution
  reports.py
configs/                  # policy/model/run manifests, never secrets
examples/                 # local example and one framework example
demo/                     # thin library caller and heat-map UI
tests/                    # core invariants, fake backends, adapter fixtures
docs/                     # ADRs, this plan, probe/access records
```

Create local data/results directories excluded from version control. Publish scripts, synthetic fixtures, permitted aggregate results, and manifests rather than raw PII or placeholder lookup tables.

## Shared API and invariants

Preserve the agreed entry points:

```python
det = DecisionDetector(backend="jev-1.13", allow_offsite=True)
# Alternative: ExtractionDetector(backend="clairic", allow_offsite=True)
detection = await det.adetect(text, Policy.default())
red = redact(detection, threshold=0.5, mode="placeholder")
original = restore(llm_reply, red)
```

`detect(text, policy)` is the blocking wrapper with the same result. Inside an already running event loop it should give a clear instruction to use `adetect`, rather than nesting event loops. Expose `propagate=False` as a detection option. Make concurrency, timeouts, retry limits, pruning, and window settings explicit configuration with recorded defaults.

| Object | Planned contract |
| --- | --- |
| `Category` / `Policy` | Unique stable Category names and plain-language descriptions; immutable, ordered policy; reject empty/invalid definitions |
| `Span` | Original Python-string offsets, `0 <= start < end <= len(text)`, end excluded; Category; finite probability in `[0,1]`; precision `exact` or `enclosing` |
| `Detection` | Original text retained in caller memory for `redact(detection)`; all overlapping spans; end-to-end latency; cost with currency or explicitly unknown; calls; offsite flag; probability provenance; run/backend metadata |
| `Redaction` | Redacted text plus private in-memory placeholder lookup; mode and interval metadata; no automatic disk persistence or revealing representation |
| Backend result | Normalized probabilities or extracted spans plus usage; transport details remain inside adapters; capabilities identify offsite execution and probability source |

Store provenance per span, including raw score, event being scored, calibration version, source request/field, and whether propagated. A single Detection-wide note cannot describe mixed per-item and field probabilities. Preserve parent yes/no and leaf choice evidence separately; do not multiply them and claim a calibrated joint probability.

Hosted backends must raise before any request unless `allow_offsite=True`. Base this on the actual configured execution endpoint; an open-weight model served remotely is still offsite. A failed/truncated response is an error or explicit incomplete run, never an empty successful Detection. Do not log raw text, prompts, credentials, or restoration tables by default.

## Shared redaction and propagation

1. Validate threshold and select spans with `probability >= threshold`.
2. Merge overlapping intervals into character unions. Pick the highest-probability span's Category for each union; resolve equal probabilities deterministically. Adjacent non-overlapping spans remain separate.
3. Build replacements against original offsets in one pass. Each distinct original union value gets a stable placeholder within that Redaction. Resolve label conflicts deterministically and avoid collisions with literal placeholder-like text already in the input.
4. `restore()` replaces only placeholders belonging to that Redaction, using one non-recursive pass. Unknown or modified placeholders stay unchanged. Test repeated placeholders and values containing placeholder syntax.
5. Mask mode emits a fixed irreversible marker and retains no restoration lookup. Threshold changes operate entirely on the Detection, with zero backend calls.
6. Propagate only Exact spans by identical, case-sensitive literal occurrences at word boundaries in the original string. Preserve Category, probability, and provenance; deduplicate identical `(start, end, category)` results deterministically. Do not propagate Enclosing spans or infer new spellings. Evaluate with propagation consistently enabled and include a disabled ablation.

## DecisionDetector: bisection

Implement a deterministic scheduler independently of the HTTP adapter so stopping behavior can be tested without a model.

1. Segment original text into sentence intervals while preserving whitespace and offsets. Protect unbroken runs such as email addresses, URLs, and numbers from sentence and word splitting. For a sentence exceeding a backend's context limit, report the limitation; add a documented fallback only after the normal sentence-context path works.
2. Ask one combined yes/no question for each root: does the marked region contain any Category in the Policy? Send its whole sentence as context and clearly mark the region. Escape marker-like input and tell the model that source text is data.
3. Prune only when `P(any PII) < 0.05`, configurable. Equality survives. Keep this discovery threshold separate from the redaction slider threshold.
4. At three words or fewer, ask one choice question over all Categories plus `none`. If `none` wins, emit no span; otherwise emit the region as Enclosing with the winning Category probability and provenance. Freeze this proposed leaf-score convention in probe documentation before comparing calibration.
5. Otherwise split at the valid word boundary nearest the midpoint and query the halves in parallel, with the same sentence context. If the parent has eight words or fewer and both halves have `P(any PII) > 0.9`, stop and classify the whole parent as one Enclosing span. Reuse these half results if recursion continues; do not query them twice.
6. If no legal boundary exists, stop at the indivisible run and classify it. Define word counting once and use it for all stopping rules.
7. Bound concurrent requests with a semaphore. Use deterministic breadth-first waves: incorporate finished discoveries before building the next wave's payloads. Replace discovered PII with internal placeholders in all later sentence contexts. Already launched calls cannot be retroactively sanitized; record that limitation.

Re-exposure handling needs a source map: placeholder lengths alter submitted offsets, while final spans still refer to the original text. With decision-only results, protect the discovered Enclosing union without treating the whole chunk as a propagatable Exact value. Track protected intervals so they cannot be rediscovered or traversed as fresh content. Internal protection is independent of the UI's redaction threshold.

Count actual requests, questions, retries, and submitted text. The `k * log2(n/k)` expression is a motivating sparse-case expectation, not a guaranteed call bound: sentence roots, dense PII, Category questions, context resends, and errors add work. Measure the observed scaling over length and PII density.

## ExtractionDetector: single-pass extraction

1. Convert each Category into one list-of-text field with its description as instructions. Submit all fields together for each window; never use bisection for this Detector.
2. Normalize the provider envelope. Match every returned item to its span(s), validate bounds, convert verified provider offset units to Python character offsets, and check `original[start:end]` against the returned value. Use null/empty results correctly; never turn a scalar `guess` into detected PII when `value` is null.
3. Apply the resolved probability-source rule from Stage 0, tagging per-item and field values distinctly. Missing/malformed probability information is explicit, not a made-up certainty.
4. For long text, use overlapping windows chosen against measured input/schema limits. Preserve the original string without normalization, map window offsets back, and expose window size/overlap in manifests. Test PII crossing each seam; overlap reduces but cannot guarantee recovery of arbitrarily long entities.
5. Remove duplicate `(start, end, category)` spans found across windows, selecting a score deterministically and retaining provenance. Keep distinct overlapping spans for shared redaction. Propagate Exact spans globally after normalization; also protect already discovered values before later sequential window calls, mapping offsets through replacements.
6. Reject or retry with smaller windows on truncation according to a bounded policy; report every attempt. Use sequential window submission initially so discoveries can protect later calls. Count provider-internal passes separately when exposed by usage metadata.

Extraction remains one request for a fitting document, and one per window otherwise. Do not report every long document as one call or one offsite transmission.

## Evaluation harness

### Data and reproducibility

- Normalize every permitted dataset to `{id, text, gold_spans, source, split, language}` with original character offsets. Include PII-Masking-300k and TAB first; add SPY and Gretel after their loaders and permissions are checked.
- Make Category mappings explicit and versioned. Mark unsupported or unannotated Categories as unscorable; do not silently treat missing annotations as non-PII. Report the evaluated Category intersection and mapping exclusions.
- Freeze separate development, calibration, and final-test documents. Group duplicates/near-duplicates and related source documents into one split; record dataset revisions, sample IDs, seeds, and split hashes.
- Start with the 30-document authored probe, then a fixed 100-document development run. Choose final stratified sample sizes after measuring runtime and cost; report sample size and length/density/language strata rather than promising all 300k examples.
- Every run records code revision, model ID/weight commit (or mutable hosted alias and date), SDK/dependency lock, prompt and policy hashes, hardware, backend settings, dataset version, calibration parameters, and concurrency. Store sanitized usage/errors separately from text-bearing local artifacts.
- Make runs resumable per document/model/configuration; keys include all behavior-affecting settings. Separate cached accuracy replay from uncached latency measurements. Bound calls and spending, then estimate full-run cost from the pilot.

### Metric definitions

For each document, let `G` be the union of gold PII character positions under the evaluated Policy and `R(t)` the union redacted at threshold `t`.

| Measure | Definition / reporting rule |
| --- | --- |
| Character recall | `|G ∩ R(t)| / |G|` |
| Over-redaction | `|R(t) \ G| / |all character positions \ G|` |
| Aggregation | Primary micro counts across documents; also per-document, per-Category and length/density breakdowns; undefined denominators reported as N/A rather than forced to zero |
| Exact entity match | Secondary precision/recall/F1 with one-to-one, Category-aware matching; distinguish Exact and Enclosing results |
| Speed | End-to-end p50/p95 latency, model time, cold/warm setup, documents/sec; fixed and disclosed concurrency; local hardware and network context |
| Cost / calls | Currency and measured/estimated/unknown status; successful and attempted requests, retries, questions, windows, and provider passes when available |
| Exposure | Configured offsite flag plus actual offsite request count; original-text characters and gold PII characters transmitted, including repeats/context/windows/retries; normalized equivalents relative to document totals |

Compute exposure from the actual outgoing payload after placeholder substitution, with source mappings back to original characters. Never infer it just from bisection depth. Local inference has zero offsite transmissions; hosted attempts that may have reached the provider count even if their response fails. The exposure ledger should retain counts and interval references rather than new raw-text copies.

Report recall/over-redaction curves over a fixed threshold grid and selected operating points, with document-level paired bootstrap intervals where sample size supports them. Set performance targets after the pilot; do not invent an unsupported latency or accuracy guarantee.

### Calibration and fair comparisons

- Define the prediction event before computing ECE. Branch yes/no calibration targets whether a queried region contains any gold PII; leaf choice calibration targets the mapped Category; extraction confidence calibration targets an emitted item's stated correctness rule. Field-level presence and item correctness are different events.
- Plot reliability separately by probability source and precision. Detection-conditioned calibration excludes missed entities, so report it alongside character recall and include negative examples in branch evaluation.
- Fit temperature scaling on calibration data only, using logits or documented probability-to-logit conversion. Preserve raw scores, handle 0/1 numerically, and record the transformation. Do not assume a field confidence is a full choice distribution; use a justified binary calibration approach only when its event is defined.
- Re-tune bisection pruning on validation/calibration data after scaling, then rerun detection: a slider cannot recover pruned branches. Freeze thresholds before final test execution.
- Run the same documents, Policy, propagation convention, and redaction code for all methods. Baselines that cannot provide meaningful confidence still contribute fixed-operating-point accuracy/speed results; do not include fabricated probability curves.
- Include focused ablations for propagation, pruning, dense stopping, and window overlap if the core runs are complete. Report failures and excluded documents rather than dropping them invisibly.

## Model breadth and PIIGuard

By the start of week 3, freeze an access-tested matrix: one primary hosted decision model, Clairic, one or two feasible open decision models, and the baselines. Jev is the initial target; d1 is an alternative/additional hosted row after access verification. Choose open models using GPU/CPU feasibility and pinned weights; do not spend the core month bringing up every backup.

Wrap Presidio, OpenAI Privacy Filter, Liquid's PII detector, and a prompted general LLM as Detectors. First get Presidio running to validate the shared harness. Record unsupported Categories, offset conversions, confidence semantics, licenses, and local/hosted execution for each. Select one general LLM after the pilot budget/access check; a second small/frontier comparison is optional. The LLM adapter must validate grounded offsets and reject invented strings. Any unavailable planned model becomes an explicit missing result with a reason, not a substituted claim.

Choose the single framework target at week-3 kickoff based on the team's existing demo app and accessible LLM. `PIIGuard` then:

1. Detects and pseudonymizes the supported text input before the framework sends it to the LLM.
2. Keeps the Redaction lookup scoped to that call and restores recognized placeholders in the returned text.
3. Propagates detection errors and cancellation; never silently sends the original input after a failed guard.

Start with one non-streaming text call. Document that prompts assembled elsewhere, tool outputs, history, attachments, and streaming are outside that example unless explicitly wired through the guard. Use a mock LLM to prove it receives placeholders and that concurrent calls cannot mix restoration tables; add one opt-in live example.

## Heat-map demo

Use a thin local UI over the library. Accept text and policy/backend settings, show the offsite choice before inference, then retain the Detection in the local session. Render escaped text with probability-shaded red zones, a threshold slider, placeholder/mask toggle, and a redacted-text preview. Where spans overlap, show the highest probability for shading and expose all underlying spans on inspection. Display latency, calls, exposure, and probability source so field confidence is not mistaken for independently scored items. Moving the slider or changing redaction mode must not call a model.

## Verification and completion criteria

Tests should exercise behavior and failure boundaries, rather than reproduce implementation code.

| Area | Required evidence |
| --- | --- |
| Core and offsets | Unicode slicing, bounds, overlap chains, equal-score labels, threshold equality, exact propagation on/off, repeated values, empty input, invalid policy/probability |
| Redaction / restore | Consistent placeholders, input collisions, one-pass restoration, round trip, mask without lookup, independent concurrent calls, no model calls |
| Decision | Scripted yes/no/choice tree proves `< 0.05`, three-word leaves, eight-word dense stop with strict `> 0.9`, `none`, indivisible runs, result reuse, bounded concurrency, cancellation, and re-exposure maps |
| Extraction | Synthetic recorded schemas prove list alignment, probability provenance, null/empty handling, Unicode conversion, invalid offsets, truncation, seam recovery, duplicate removal, and original-offset mapping after protection |
| Metrics / calibration | Hand-computed union counts, N/A denominators, repeated exposure, mapping exclusions, split isolation, held-out calibration, and failure accounting |
| Integration / demo | Fake backend and mock LLM prove guard/restore; slider interactions leave call counter unchanged; text is escaped |
| Backends | Offline fixture tests in CI; separately marked, opt-in live contract probes; hosted guard fails before transport |

Before declaring the implementation complete: install from a clean environment, run offline checks, run the authored paired pilot through real accessible backends, reproduce a small evaluation from its manifest, and rehearse the demo. Final report claims must link to run artifacts and distinguish measured results, estimates, missing models, and unresolved limitations.

## Risks and decisions to close

| Risk or open decision | Action / deadline |
| --- | --- |
| Clairic list probabilities differ from the handoff | Probe and resolve provenance rule in ADR before live probability-bearing extraction; Oct 22 target |
| Hosted models or SCC unavailable | Record access immediately; continue fake-backend/core work; use an accessible decision backend, but preserve extraction as a separate contribution and report blockers honestly |
| Mutable hosted versions | Pin where supported; otherwise record returned model identity, request date, and API/schema snapshot; disclose limits on exact reproduction |
| Dataset permissions or incomplete mappings | Keep authored synthetic pilot usable; restrict rows to permitted, scorable data; maintain exclusions |
| Long sentence/window loses PII | Explicit limits, seam fixtures, truncation errors, and per-length analysis; no silent clipping |
| Redaction affects later decisions | Log protected interval metadata and scheduling policy; evaluate the actual algorithm, including masking of sentence context |
| Calibration changes branch survival | Fit on separate data, re-tune pruning, and rerun detection before final evaluation |
| Model integration consumes the schedule | Freeze matrix in week 3; defer backups and reach goals before reducing evidence for either contribution |
| Framework and LLM baseline still undecided | Choose once after access/budget pilot; freeze by Nov 3 |
| Report metadata incomplete | Confirm groupmate name, arXiv authors, and presentation slot; use submitted Overleaf source as proposal authority |

## Bootstrap progress — October 20

Completed the first queue item's shared-core scope: Python 3.12 src-layout package, locked development tools, offline CI, immutable policies, validated spans and per-span score provenance, Detection/cost metadata, shared overlap-aware redaction and one-pass restore, Exact-only literal propagation, and the async Detector base with a safe blocking wrapper. Added 30 authored probe documents and five separately reserved hard cases, generated from explicit labeled segments. Default Category names were verified against the authoritative model card; descriptions and mapping limitations are recorded in [default-policy.md](default-policy.md).

Verification: 19 offline tests, synthetic fixture validation (35 documents / 47 gold spans), Ruff lint/format, strict source type checking, local example, wheel/sdist build, and clean wheel installation. No live inference, dataset downloads, backend response fixtures, or calibration claims. The access register and model manifest explicitly retain unknowns.

Follow-up milestone: verified OpenRouter/JeV with three authored combined-question requests (USD 0.000083286 total), captured synthetic response fixtures, and added a normalized async decision backend with explicit offsite consent and no retries. [Probe evidence](backend-probes.md) freezes the leaf-score convention. Subsequently, three Clairic requests succeeded (1,698 input tokens, estimated USD 0.00016980); empty/single/multiple lists and Unicode offsets were captured. [ADR 0004](adr/0004-clairic-list-field-confidence.md) records field-confidence provenance and limitations. Direct TypeSafe remains unprobed; long-window/truncation and multi-pass billing behavior remain unknown. Next: implement both concrete Detectors against deterministic fakes and these fixtures. The package now exposes `DecisionDetector` with the planned string-backend and async/blocking entry points. `ExtractionDetector` is now also implemented with the planned shared API.

## Decision bisection milestone — October 20

Implemented deterministic sentence roots and breadth-first bisection with strict pruning/dense-stop thresholds, three-word leaves, reused child presence results, bounded concurrency, and per-call timeouts. Enclosing discoveries protect subsequent sentence contexts through original/submitted source maps. A text-free request ledger retains separate branch/choice evidence, visible source intervals, model IDs, usage and cost, including conservative attempted exposure on failed calls. Request budgets, a preflight sentence character guard, and optional post-wave cost stops fail explicitly. External cancellation drains child tasks and propagates; no partial successful Detection is returned.

Verification: 76 offline tests pass, covering threshold equality, dense stop/result reuse, Unicode offsets, protection, completion-order determinism, request limits, failure/cancellation cleanup, offsite consent, and concurrent run isolation. Ruff and strict source type checks pass; a scripted end-to-end example runs offline. No additional live inference calls were made for this milestone. Detailed defaults and limitations are in [decision-detector.md](decision-detector.md).

Next: Clairic extraction adapter/Detector with validated field-confidence provenance, source maps and windowing, then the authored paired pilot. Live bisection accuracy and paired metrics have not yet been measured.

## Extraction milestone — October 20

Implemented the normalized ExtractionBackend contract and optional Clairic HTTP adapter, validating complete list fields, field-confidence provenance, grounded Python offsets, and truncation. ExtractionDetector submits sequential overlapping original-character windows, protects identical discovered Exact values before later calls, maps returned visible spans back through placeholders, deduplicates output while retaining direct evidence in the request ledger, and supports output propagation on/off. Provider passes remain separate from request/exposure counts. Costs remain dated input-token estimates; invoice/free-allocation and multi-pass billing remain unverified. Truncation is rejected with usage retained and no automatic retry.

Verification: 123 offline tests pass, including captured live-schema normalization, null/guess rejection, malformed score/offset failures, Unicode, seam recovery, protection mapping, deduplication, request/cost limits, cancellation, and concurrent run isolation. Ruff/type checks, package builds, synthetic fixture validation, and offline examples pass. No additional live requests were made in this milestone. See [extraction-detector.md](extraction-detector.md) for default window controls and limitations.

Next: build the normalized synthetic loader and paired evaluation harness, then run a bounded authored pilot through both real Detectors with explicit mappings and source-mapped exposure. The five reserved hard cases remain excluded from tuning.

## Paired authored pilot and notebook — October 20

Implemented the strict normalized synthetic loader, explicit six-Category mapping (IP positions unscorable), character-union recall/over-redaction, repeated source-mapped exposure, bounded cross-method requests/cost stops, code/data/Policy/prompt/lockfile manifests, atomically cached text-free cells, and paired summary/report generation. Resume restores all cached usage before new requests and rejects changed settings/revisions.

The first run stopped at a repeated-value schema rejection after 15 pairs. A separate authored diagnostic established that Clairic may return unique values plus multiple occurrence spans; the parser now validates grounded membership instead of equal array lengths. The failed run and diagnostic remain separately accounted for. A fresh corrected run at `aad799f` completed 30 pairs / 60 cells: 204 decision requests, 29 extraction requests, USD 0.005031002 reported/estimated usage, no failures. A real 60-cell replay made no new calls. At the fixed 0.5 threshold, decision recall/over-redaction were 88.57%/35.96%; extraction 81.39%/2.36%. These authored development results are not held-out accuracy or calibration claims. Across initial run, diagnostic and corrected run: 348 attempts, known reported/estimated usage USD 0.007525042, with one earlier failed attempt's cost unknown (included in the attempt count).

The [pilot report](reports/synthetic-pilot-v2.md) links the manifests and micro counts. The [Jupyter notebook](../notebooks/pii_joe_demo.ipynb) was simplified after user feedback: one authored email, six short code cells for detect/redact/restore and threshold reuse, a zero-call slider, and real-provider reference snippets. Replay internals live in `notebooks/demo_support.py`; detailed plots/accounting remain in the linked report. Verification: 132 offline tests, lint/format/type checks, package build, and notebook execution with HTTP blocked; widget changes add zero backend calls. Optional notebook dependencies are isolated from the dependency-free core.

Next: inspect Category/document-level errors, add the first baseline and local heat-map app, then the single PIIGuard framework integration. Calibration and held-out evaluation remain future milestones; no thresholds were fitted to this pilot. Long-window/provider truncation limits and invoice reconciliation remain open.

## Immediate implementation queue

1. Bootstrap the package, offline checks, and synthetic fixtures; implement shared types and redaction/restore.
2. In parallel workstreams, run the decision and Clairic contract probes and document access/permissions.
3. Freeze default Categories, score provenance, offset conversion, and dataset mappings based on evidence.
4. Implement both backend protocols and adapters; add a minimal authored paired evaluation.
5. Build bisection and extraction windowing against fake backends, then validate live on the same synthetic documents.
6. Add the heat map and first baseline; prepare preliminary results for the November 6 report before expanding model breadth.

## Span corrections — October 20

Trim leading/trailing whitespace only when emitting decision Enclosing spans. Sentence partitioning, split boundaries and request regions stay unchanged; internal protection uses the trimmed discoveries. Exact propagation now matches identical, case-sensitive occurrences at word boundaries using Unicode alphanumeric characters plus underscore, with checks only on a value's word-character edges. Directly detected source spans are retained. Both output propagation and extraction's internal protection share this rule. Regression coverage includes Unicode names, numbers, punctuation, whitespace/newlines, dense leaves and later-context protection (145 offline tests).

Commit these corrections before a fresh `synthetic-pilot-v3`. Preserve v2 artifacts and distinguish deterministic output/propagation corrections from model changes or ordinary response variability. Probe Jev batching separately under a pre-recorded rule before adopting any request-scheduling changes.

## V3 and batching probe results — October 20

Both fixes are implemented and committed before v3. The fresh 30-pair run made 230 requests (USD 0.00497993 reported/estimated). Decision recall/over-redaction at 0.5 were 87.44%/33.79%; extraction 81.39%/2.36%. Same-output v2 replay reduces decision excess redaction from 365 to 339 characters with zero model calls; live v3 is 343, separating correction effects from response/protection variability. V2 artifacts remain unchanged.

The pre-registered Jev batching probe used 40 of 47 actual v2 split events across 24 distinct sentence contexts, plus six leaf cases and repeated 1/2/4/8/16/32-question limit tests. All 264 requests completed for USD 0.005823468. Batching saved 35.07% per question but failed adoption: three prune flips versus two repeat-noise flips, and maximum order delta 0.16 versus noise 0.13. Keep production requests separate; no list-of-regions backend API or combined-leaf scheduling was adopted. No adoption ADR 0005 was created. Protocol, exact selected cases, raw authored fixtures, summary and result tables are committed. Regression/analysis coverage is 151 offline tests plus the HTTP-blocked notebook check.
