"""Small PII comparison: decision models, extraction models, Presidio and a prompted LLM.

All tools are scored by pii_joe.evaluation.metrics.character_counts on the same
Documents, the same Category mapping, and the same policy.
Usage: python nemotron-comparison/compare.py data/nemotron_test_400.parquet [limit=3]
       python nemotron-comparison/compare.py data/lexsi_no_pii_400.parquet [limit=3]
       python nemotron-comparison/compare.py tests/fixtures/challenge-set.jsonl [limit=36]
           [--policy v1|v2|nemotron] [--slice <name>]
See nemotron-comparison/README.md.
"""

import argparse
import ast
import asyncio
import json
import os
import re
import time
import traceback
from pathlib import Path

import httpx
from dotenv import load_dotenv

from pii_joe import (
    Category,
    DecisionConfig,
    DecisionDetector,
    ExtractionConfig,
    ExtractionDetector,
    Policy,
)
from pii_joe.backends import ClairicBackend, OpenRouterDecisionBackend
from pii_joe.evaluation.datasets import Document, GoldSpan
from pii_joe.evaluation.metrics import character_counts, exposure, intersection_size, size
from pii_joe.evaluation.run import Budget, BudgetedDecision, BudgetedExtraction
from pii_joe.offsets import union_intervals
from pii_joe.types import Cost, Detection, RequestRecord, ScoreProvenance, Span

# Backends read OPENROUTER_API_KEY / CLOUDFLARE_* when constructed below.
load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)

# Shared mapping: Nemotron label -> v1 Category. Unlisted labels are excluded from scoring
# (neither PII nor non-PII), as docs/evaluation.md does for IP addresses.
MAPPING = {
    "first_name": "private_person",
    "last_name": "private_person",
    "email": "private_email",
    "phone_number": "private_phone",
    "fax_number": "private_phone",
    "street_address": "private_address",
    "postcode": "private_address",
    "date_of_birth": "private_date",
    "url": "url",
    "account_number": "account_number",
    "credit_debit_card": "account_number",
    "bank_routing_number": "account_number",
    "customer_id": "account_number",
    "password": "secret",
    "api_key": "secret",
    "pin": "secret",
    "cvv": "secret",
}
# Follow Nemotron's labeling: any URL is PII. Custom policy = v1 with private_url -> url.
URL_CATEGORY = Category(
    "url", "Any URL or web address, including company, public, and internal links."
)


def build_policy(mode: str = "nemotron") -> Policy:
    if mode == "nemotron":
        return Policy(
            tuple(
                URL_CATEGORY if c.name == "private_url" else c
                for c in Policy.default(version="v1").categories
            )
        )
    if mode in ("v1", "v2"):
        return Policy.default(version=mode)
    raise ValueError(f"Unknown policy mode: {mode!r} (expected 'nemotron', 'v1', or 'v2')")


POLICY = build_policy("nemotron")
CATEGORIES = [c.name for c in POLICY.categories]
THRESHOLD = 0.5
THRESHOLDS: dict[str, float] = {}


def set_policy(mode: str) -> Policy:
    global POLICY, CATEGORIES, SYSTEM_PROMPT, PLACEHOLDER
    POLICY = build_policy(mode)
    CATEGORIES = [c.name for c in POLICY.categories]
    PRESIDIO_MAP["URL"] = "private_url" if "private_url" in CATEGORIES else "url"
    SYSTEM_PROMPT, PLACEHOLDER = build_llm_prompt(POLICY)
    return POLICY


def subtract(intervals, cut):
    """Remove `cut` from `intervals` so exclusions never overlap gold."""
    out = []
    for a, b in union_intervals(intervals):
        for c, d in union_intervals(cut):
            if d <= a or c >= b:
                continue
            if c > a:
                out.append((a, c))
            a = max(a, d)
            if a >= b:
                break
        if a < b:
            out.append((a, b))
    return out


def to_document(row):
    text = row["text"]
    uid = row.get("uid", row.get("id"))
    if "gold_spans" in row:
        allowed = {c.name for c in POLICY.categories}
        gold = []
        for s in row["gold_spans"]:
            a, b = int(s["start"]), int(s["end"])
            if not (0 <= a < b <= len(text)) or text[a:b] != str(s["value"]):
                raise ValueError(f"bad gold span in {uid}")
            category = s["category"]
            if category == "private_url" and "private_url" not in allowed and "url" in allowed:
                category = "url"
            if category not in allowed:
                raise ValueError(f"category {category!r} in {uid} is not in active policy")
            gold.append((a, b, category))
        return Document(
            str(uid),
            text,
            tuple(GoldSpan(a, b, c) for a, b, c in gold),
            (),
            source=str(row.get("source", "authored-challenge-v1")),
            split=str(row.get("split", "challenge")),
        )
    raw = ast.literal_eval(row["spans"]) if isinstance(row["spans"], str) else row["spans"]
    gold, excluded = [], []
    for s in raw:
        a, b = int(s["start"]), int(s["end"])
        if not (0 <= a < b <= len(text)) or text[a:b].lower() != str(s["text"]).lower():
            raise ValueError(f"bad gold span in {uid}")
        category = MAPPING.get(s["label"])
        (gold if category else excluded).append((a, b, category))
    gold_iv = [(a, b) for a, b, _ in gold]
    excl = subtract([(a, b) for a, b, _ in excluded], gold_iv)
    return Document(
        str(uid),
        text,
        tuple(GoldSpan(a, b, c) for a, b, c in gold),
        tuple(excl),
        source="nvidia-nemotron-pii",
        split="test",
    )


def span(a, b, category, p, source):
    return Span(a, b, category, p, "exact", ScoreProvenance(source, "baseline", p))


# ---------------- pii-joe decision ----------------
# One budget per tool, so one tool's failure cannot stop the others. main() sizes the caps.
# A 3-document run used ~90 Jev calls and ~57 Clef calls (~$0.007) per document.
PER_DOC_CALLS, PER_DOC_USD = 400, 0.05
budget = Budget(max_calls=800, stop_after_usd=0.10)
clairic_budget = Budget(max_calls=800, stop_after_usd=0.10)
decision = DecisionDetector(
    BudgetedDecision(OpenRouterDecisionBackend(allow_offsite=True), budget),
    allow_offsite=True,
    config=DecisionConfig(concurrency=4, max_calls=400),
)


async def run_piijoe(doc):
    return await decision.adetect(doc.text, POLICY, propagate=True)


extraction = ExtractionDetector(
    BudgetedExtraction(ClairicBackend(allow_offsite=True), clairic_budget),
    allow_offsite=True,
    config=ExtractionConfig(max_calls=16),
)


async def run_clairic(doc):
    return await extraction.adetect(doc.text, POLICY, propagate=True)


# ---------------- Clef --------------------


clef_budget = Budget(max_calls=800, stop_after_usd=0.10)
clef = DecisionDetector(
    BudgetedDecision(
        OpenRouterDecisionBackend(model="cloudflare/clef", allow_offsite=True), clef_budget
    ),
    allow_offsite=True,
    config=DecisionConfig(concurrency=4, max_calls=400),
)


async def run_clef(doc):
    return await clef.adetect(doc.text, POLICY, propagate=True)


# Other OpenRouter extraction models, through the same backend as Clairic.
EXTRA_EXTRACTORS = {
    "liquid": "liquid/d1.2",
    "liquid-ultra": "liquid/d1.2-ultra",
    "pplx": "perplexity/pplx-decider-v1.3:free",
    "pplx-flash": "perplexity/pplx-decider-flash-v1.3:free",
}
extra_budgets = {name: Budget(max_calls=800, stop_after_usd=0.10) for name in EXTRA_EXTRACTORS}


def make_extractor(name, model):
    detector = ExtractionDetector(
        BudgetedExtraction(ClairicBackend(model=model, allow_offsite=True), extra_budgets[name]),
        allow_offsite=True,
        config=ExtractionConfig(max_calls=16),
    )

    async def run(doc):
        return await detector.adetect(doc.text, POLICY, propagate=True)

    return run


# ---------------- Presidio ----------------
PRESIDIO_MAP = {
    "PERSON": "private_person",
    "EMAIL_ADDRESS": "private_email",
    "PHONE_NUMBER": "private_phone",
    "LOCATION": "private_address",
    "DATE_TIME": "private_date",
    "URL": "url",
    "CREDIT_CARD": "account_number",
    "US_BANK_NUMBER": "account_number",
    "IBAN_CODE": "account_number",
}
_analyzer = None


def run_presidio(doc):
    global _analyzer
    if _analyzer is None:
        from presidio_analyzer import AnalyzerEngine

        _analyzer = AnalyzerEngine()
    tick = time.perf_counter()
    results = _analyzer.analyze(text=doc.text, language="en")
    spans = [
        span(r.start, r.end, PRESIDIO_MAP[r.entity_type], float(r.score), "presidio")
        for r in results
        if r.entity_type in PRESIDIO_MAP and r.start < r.end
    ]
    return Detection(doc.text, tuple(spans), time.perf_counter() - tick, backend="presidio")


# ---------------- prompted LLM (Julian's prompt/parser, all 8 policy categories) ----------
LLM_MODEL = "meta/muse-ember"


def build_llm_prompt(policy):
    categories = [c.name for c in policy.categories]
    descriptions = "\n".join(f"- {c.name}: {c.description}" for c in policy.categories)
    prompt = f"""
You are a PII detection and redaction system.
Identify personally identifiable information in the input document according to the policy below.
Return ONLY a valid JSON object with this structure:
{{"text": "My name is <private_person>.", "category": {{"private_person": ["John Bob"]}}}}
Allowed categories and definitions:
{descriptions}
Rules:
1. Replace every detected PII occurrence with its category placeholder.
2. Use the format <category_name>.
3. Preserve all non-PII text exactly as written.
4. Do not modify punctuation, whitespace, capitalization, or wording.
5. Do not convert URLs into Markdown links.
6. Do not summarize or rewrite the document.
7. For each placeholder, include its original PII value in the corresponding category list.
8. Values must appear in the same order as their placeholders appear in the redacted text.
9. Include every occurrence, even if the same PII value appears multiple times.
10. If no PII is found, return the original text unchanged and an empty category object.
11. Return valid JSON only.
"""
    placeholder = re.compile(r"<(" + "|".join(categories) + r")>")
    return prompt, placeholder


SYSTEM_PROMPT, PLACEHOLDER = build_llm_prompt(POLICY)


def parse_llm(response_text, original):
    data = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", response_text.strip()))
    redacted, values = data["text"], data["category"]
    if not isinstance(redacted, str) or not isinstance(values, dict):
        raise ValueError("bad JSON shape")
    used = dict.fromkeys(values, 0)
    out, rebuilt, last = [], "", 0
    for m in PLACEHOLDER.finditer(redacted):
        cat = m.group(1)
        rebuilt += redacted[last : m.start()]
        vals = values.get(cat, [])
        i = used.get(cat, 0)
        if i >= len(vals) or not isinstance(vals[i], str) or not vals[i]:
            raise ValueError(f"missing value for <{cat}>")
        out.append((len(rebuilt), len(rebuilt) + len(vals[i]), cat))
        rebuilt += vals[i]
        used[cat] = i + 1
        last = m.end()
    rebuilt += redacted[last:]
    if any(used.get(c, 0) != len(v) for c, v in values.items()):
        raise ValueError("unused category values")
    if rebuilt != original:
        raise ValueError("reconstruction does not match original text")
    return out


async def run_llm(doc):
    tick = time.perf_counter()
    async with httpx.AsyncClient(timeout=300) as client:
        r = await client.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}"},
            json={
                "model": LLM_MODEL,
                "temperature": 0,
                "max_tokens": 16000,
                "seed": 0,
                "reasoning": {"effort": "low"},
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": doc.text},
                ],
            },
        )
    r.raise_for_status()
    body = r.json()
    choice = body["choices"][0]
    usage = body.get("usage") or {}
    print(
        f"    llm usage: in={usage.get('prompt_tokens')} out={usage.get('completion_tokens')} "
        f"reasoning={(usage.get('completion_tokens_details') or {}).get('reasoning_tokens')} "
        f"cost=${usage.get('cost')}",
        flush=True,
    )
    if choice.get("finish_reason") != "stop":
        raise ValueError(f"LLM stopped early: finish_reason={choice.get('finish_reason')}")
    content = choice["message"]["content"] or ""
    elapsed = time.perf_counter() - tick
    raw_cost = usage.get("cost")
    cost = Cost(float(raw_cost), "USD", "measured") if isinstance(raw_cost, int | float) else Cost()
    req = RequestRecord(
        ordinal=0,
        question="extraction",
        region=(0, len(doc.text)),
        context=(0, len(doc.text)),
        visible_intervals=((0, len(doc.text)),) if doc.text else (),
        submitted_characters=len(doc.text),
        offsite=True,
        status="success",
        model=LLM_MODEL,
        input_tokens=usage.get("prompt_tokens"),
        output_tokens=usage.get("completion_tokens"),
        cost=cost,
        latency_seconds=elapsed,
    )
    spans = [span(a, b, c, 1.0, "llm") for a, b, c in parse_llm(content, doc.text)]
    return Detection(
        doc.text,
        tuple(spans),
        elapsed,
        cost=cost,
        calls=1,
        offsite=True,
        backend=LLM_MODEL,
        requests=(req,),
    )


# ---------------- scoring ----------------
def load_rows(path, limit=None, slice_filter=None):
    path_str = str(path)
    if path_str.endswith(".parquet"):
        import pandas as pd

        df = pd.read_parquet(path)
        rows = df.to_dict("records")
    elif path_str.endswith(".jsonl"):
        rows = [
            json.loads(line)
            for line in Path(path).read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    else:
        rows = json.loads(Path(path).read_text(encoding="utf-8"))
    if slice_filter:
        rows = [r for r in rows if r.get("slice") == slice_filter]
    if limit is not None:
        rows = rows[:limit]
    return rows


THRESHOLD_GRID = tuple(round(i / 10, 1) for i in range(11))


def category_recall_counts(
    doc: Document, det: Detection, threshold: float
) -> dict[str, dict[str, int]]:
    redacted = union_intervals([(s.start, s.end) for s in det.spans if s.probability >= threshold])
    by_cat: dict[str, list[tuple[int, int]]] = {}
    for g in doc.gold_spans:
        by_cat.setdefault(g.category, []).append((g.start, g.end))
    out: dict[str, dict[str, int]] = {}
    for cat, ivs in sorted(by_cat.items()):
        gold_iv = union_intervals(ivs)
        out[cat] = {
            "gold": size(gold_iv),
            "true_redacted": intersection_size(redacted, gold_iv),
        }
    return out


async def main(
    sample_path,
    limit=3,
    policy_mode=None,
    slice_filter=None,
    out_path=None,
    skip_tools=(),
    packet_dir=None,
):
    rows = load_rows(sample_path, limit=limit, slice_filter=slice_filter)
    if not rows:
        raise ValueError(f"No rows loaded from {sample_path} (slice={slice_filter!r})")
    if policy_mode is None:
        policy_mode = "v1" if "gold_spans" in rows[0] else "nemotron"
    set_policy(policy_mode)
    docs = [to_document(r) for r in rows]
    doc_slices = {str(r.get("uid", r.get("id"))): r.get("slice") for r in rows}
    doc_authors = {str(r.get("uid", r.get("id"))): r.get("author_model") for r in rows}
    skip = {s.strip() for s in skip_tools if s.strip()}
    all_budgets = {
        "choice:jev": budget,
        "choice:clef": clef_budget,
        **{f"extract:{name}": extra_budgets[name] for name in EXTRA_EXTRACTORS},
    }
    all_methods = {
        "choice:jev": run_piijoe,
        "choice:clef": run_clef,
        **{
            f"extract:{name}": make_extractor(name, model)
            for name, model in EXTRA_EXTRACTORS.items()
        },
        "presidio": run_presidio,
        "llm": run_llm,
    }
    methods = {k: v for k, v in all_methods.items() if k not in skip}
    budgets = {k: v for k, v in all_budgets.items() if k in methods}
    for b in budgets.values():
        b.max_calls, b.stop_after_usd = PER_DOC_CALLS * len(docs), PER_DOC_USD * len(docs)
    print(
        f"Loaded {len(docs)} docs from {sample_path} (policy={policy_mode}, "
        f"slice={slice_filter or 'all'}, skipped={sorted(skip) or 'none'})"
    )
    print(f"Budget per tool: {PER_DOC_CALLS * len(docs)} requests, ${PER_DOC_USD * len(docs):.2f}")
    results = {m: {} for m in methods}
    records = {m: {} for m in methods}
    for doc in docs:
        for name, fn in methods.items():
            tick = time.perf_counter()
            tool_budget = budgets.get(name)
            if tool_budget:
                # A failure stops a tool for its document only; reserve() still enforces caps.
                tool_budget.stopped = None
            try:
                det = await fn(doc) if asyncio.iscoroutinefunction(fn) else fn(doc)
                thr = THRESHOLDS.get(name, THRESHOLD)
                c = character_counts(doc, det, thr)
                exp = exposure(doc, det.requests)
                thr_counts = {
                    f"{t:.1f}": character_counts(doc, det, t).metrics() for t in THRESHOLD_GRID
                }
                results[name][doc.id] = c
                records[name][doc.id] = {
                    "ok": True,
                    "slice": doc_slices.get(doc.id),
                    "author_model": doc_authors.get(doc.id),
                    "counts": c.metrics(),
                    "threshold_counts": thr_counts,
                    "by_category": category_recall_counts(doc, det, thr),
                    "exposure": exp,
                    "cost_usd": det.cost.amount,
                    "spans": len(det.spans),
                    "calls": det.calls,
                    "latency_seconds": det.latency_seconds,
                    "text_length": len(doc.text),
                }
                recall = c.metrics()["character_recall"]
                recall = "n/a" if recall is None else f"{recall:.2f}"  # no gold PII
                print(
                    f"{doc.id[:12]} {name:20s} recall={recall} "
                    f"over={c.metrics()['over_redaction']:.3f} spans={len(det.spans)} "
                    f"calls={det.calls} {det.latency_seconds:.1f}s",
                    flush=True,
                )
            except Exception as e:
                results[name][doc.id] = None
                records[name][doc.id] = {
                    "ok": False,
                    "slice": doc_slices.get(doc.id),
                    "author_model": doc_authors.get(doc.id),
                    "error_type": type(e).__name__,
                    "error": str(e)[:200],
                    "latency_seconds": time.perf_counter() - tick,
                    "text_length": len(doc.text),
                }
                print(
                    f"{doc.id[:12]} {name:20s} FAILED after "
                    f"{time.perf_counter() - tick:.1f}s: {type(e).__name__}: {str(e)[:150]}"
                    + (
                        f" [budget: {tool_budget.stopped}]"
                        if tool_budget and tool_budget.stopped
                        else ""
                    ),
                    flush=True,
                )
                traceback.print_exc()
    paired = [d.id for d in docs if all(results[m][d.id] for m in methods)]
    print()
    for name, b in budgets.items():
        print(
            f"{name} spend: ${b.observed_usd:.5f} over {b.attempts} requests; stopped={b.stopped}"
        )
    print(
        f"Paired documents (every tool succeeded): {len(paired)}/{len(docs)}; threshold {THRESHOLD}"
    )
    for title, ids in (("paired documents", paired), ("documents each tool finished", None)):
        print(f"Over the {title}:")
        for name in methods:
            chosen = ids if ids is not None else results[name]
            report(name, [results[name][i] for i in chosen if results[name][i]], results)
    slices_present = list(dict.fromkeys(s for s in doc_slices.values() if s))
    if slices_present:
        print("\nPer-slice breakdown (documents each tool finished):")
        for sl in slices_present:
            sl_ids = [d.id for d in docs if doc_slices.get(d.id) == sl]
            print(f"Slice: {sl} ({len(sl_ids)} docs)")
            for name in methods:
                report(
                    name,
                    [results[name][i] for i in sl_ids if results[name].get(i)],
                    {name: {i: results[name].get(i) for i in sl_ids}},
                )
    payload = {
        "sample_path": str(sample_path),
        "policy_mode": policy_mode,
        "threshold": THRESHOLD,
        "thresholds": THRESHOLDS,
        "threshold_grid": list(THRESHOLD_GRID),
        "doc_count": len(docs),
        "paired_ids": paired,
        "slices": slices_present,
        "budgets": {
            name: {
                "observed_usd": b.observed_usd,
                "attempts": b.attempts,
                "stopped": b.stopped,
            }
            for name, b in budgets.items()
        },
        "records": records,
    }
    if out_path:
        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"\nSaved text-free results to {out}")
    if packet_dir:
        import sys as _sys

        scripts_dir = str(Path(__file__).resolve().parents[1] / "scripts")
        if scripts_dir not in _sys.path:
            _sys.path.insert(0, scripts_dir)
        from export_eval_packet import export_packet

        export_packet(payload, Path(packet_dir))
        print(f"Exported teammate packet to {packet_dir}")


def report(name, counts, results):
    gold = sum(c.gold for c in counts)
    tp = sum(c.true_redacted for c in counts)
    non = sum(c.non_pii for c in counts)
    fp = sum(c.excess_redacted for c in counts)
    flagged = sum(c.excess_redacted > 0 for c in counts)
    fails = sum(v is None for v in results[name].values())
    print(
        f"  {name:20s} docs={len(counts)} char recall={tp / gold if gold else float('nan'):.3f} "
        f"over-redaction={fp / non if non else float('nan'):.4f} "
        f"docs with false positives={flagged} failures={fails}"
    )


def _self_check():
    assert subtract([(0, 10)], [(2, 4), (6, 8)]) == [(0, 2), (4, 6), (8, 10)]
    assert parse_llm(
        '{"text":"Hi <private_person>!","category":{"private_person":["Al"]}}', "Hi Al!"
    ) == [(3, 5, "private_person")]
    d = to_document(
        {
            "uid": "x",
            "text": "Al on 2023-01-01",
            "spans": [
                {"start": 0, "end": 2, "text": "Al", "label": "first_name"},
                {"start": 6, "end": 16, "text": "2023-01-01", "label": "date"},
            ],
        }
    )
    assert d.gold_spans == (GoldSpan(0, 2, "private_person"),) and d.excluded == ((6, 16),)
    assert intersection_size(d.excluded, [(0, 2)]) == 0
    a = to_document(
        {
            "id": "challenge-test",
            "text": "Visit https://id.example.test/u/al",
            "gold_spans": [
                {
                    "start": 6,
                    "end": 34,
                    "category": "private_url",
                    "value": "https://id.example.test/u/al",
                }
            ],
        }
    )
    assert a.gold_spans == (GoldSpan(6, 34, "url"),)


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Run PII-Joe and baselines on a dataset.")
    parser.add_argument("sample_path", help="Path to .parquet, .json, or .jsonl dataset")
    parser.add_argument(
        "limit",
        nargs="?",
        type=int,
        default=None,
        help="Max documents to run (default: 3 for Nemotron/JSON, all for .jsonl)",
    )
    parser.add_argument(
        "--policy",
        choices=("nemotron", "v1", "v2"),
        default=None,
        help="Policy mode (default: v1 for authored gold_spans, nemotron otherwise)",
    )
    parser.add_argument("--slice", dest="slice_filter", default=None, help="Filter by slice name")
    parser.add_argument("--out", dest="out_path", default=None, help="Save text-free JSON summary")
    parser.add_argument(
        "--packet-dir",
        dest="packet_dir",
        default=None,
        help=(
            "Export teammate packet "
            "(summary.md, summary.csv, raw_per_doc.csv, threshold_curve.csv)"
        ),
    )
    parser.add_argument(
        "--skip",
        default="",
        help="Comma-separated tool names to skip (for example, 'choice:clef')",
    )
    args = parser.parse_args(argv)
    if args.limit is None and not str(args.sample_path).endswith(".jsonl"):
        args.limit = 3
    return args


if __name__ == "__main__":
    _self_check()
    cli = _parse_args()
    skip_tools = [s.strip() for s in cli.skip.split(",") if s.strip()]
    asyncio.run(
        main(
            cli.sample_path,
            cli.limit,
            cli.policy,
            cli.slice_filter,
            cli.out_path,
            skip_tools,
            cli.packet_dir,
        )
    )
