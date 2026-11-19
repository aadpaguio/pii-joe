"""Small PII comparison: decision models, extraction models, Presidio and a prompted LLM.

All tools are scored by pii_joe.evaluation.metrics.character_counts on the same
Documents, the same Nemotron->Category mapping, and the same custom policy.
Usage: python nemotron-comparison/compare.py data/nemotron_test_400.parquet [limit=3]
       python nemotron-comparison/compare.py data/lexsi_no_pii_400.parquet [limit=3]
See nemotron-comparison/README.md.
"""

#Test
import traceback

import ast
import asyncio
import json
import os
import re
import sys
import time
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
from pii_joe.evaluation.metrics import character_counts, intersection_size
from pii_joe.evaluation.run import Budget, BudgetedDecision, BudgetedExtraction
from pii_joe.offsets import union_intervals
from pii_joe.types import Detection, ScoreProvenance, Span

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
POLICY = Policy(
    tuple(
        URL_CATEGORY if c.name == "private_url" else c
        for c in Policy.default(version="v1").categories
    )
)
CATEGORIES = [c.name for c in POLICY.categories]
THRESHOLD = 0.5
THRESHOLDS: dict[str, float] = {}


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

#---------------- Clef --------------------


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
SYSTEM_PROMPT = f"""
You are a PII detection and redaction system.
Identify personally identifiable information in the input document.
Return ONLY a valid JSON object with this structure:
{{"text": "My name is <private_person>.", "category": {{"private_person": ["John Bob"]}}}}
Allowed categories:
{chr(10).join("- " + c for c in CATEGORIES)}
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
PLACEHOLDER = re.compile(r"<(" + "|".join(CATEGORIES) + r")>")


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
    spans = [span(a, b, c, 1.0, "llm") for a, b, c in parse_llm(content, doc.text)]
    return Detection(doc.text, tuple(spans), time.perf_counter() - tick, backend=LLM_MODEL)


# ---------------- scoring ----------------
def load_rows(path, limit):
    if str(path).endswith(".parquet"):
        import pandas as pd

        return pd.read_parquet(path).head(limit).to_dict("records")
    return json.loads(Path(path).read_text())[:limit]


async def main(sample_path, limit):
    docs = [to_document(r) for r in load_rows(sample_path, limit)]
    budgets = {"pii-joe": budget, "clairic": clairic_budget, "clef": clef_budget, **extra_budgets}
    for b in budgets.values():
        b.max_calls, b.stop_after_usd = PER_DOC_CALLS * len(docs), PER_DOC_USD * len(docs)
    print(f"Budget per tool: {PER_DOC_CALLS * len(docs)} requests, ${PER_DOC_USD * len(docs):.2f}")
    methods = {
        "pii-joe": run_piijoe,
        "clairic": run_clairic,
        "clef": run_clef,
        **{name: make_extractor(name, model) for name, model in EXTRA_EXTRACTORS.items()},
        "presidio": run_presidio,
        "llm": run_llm,
    }
    results = {m: {} for m in methods}
    for doc in docs:
        for name, fn in methods.items():
            tick = time.perf_counter()
            tool_budget = budgets.get(name)
            if tool_budget:
                # A failure stops a tool for its document only; reserve() still enforces caps.
                tool_budget.stopped = None
            try:
                det = await fn(doc) if asyncio.iscoroutinefunction(fn) else fn(doc)
                c = character_counts(doc, det, THRESHOLDS.get(name, THRESHOLD))
                results[name][doc.id] = c
                recall = c.metrics()["character_recall"]
                recall = "n/a" if recall is None else f"{recall:.2f}"  # no gold PII
                print(
                    f"{doc.id[:8]} {name:12s} recall={recall} "
                    f"over={c.metrics()['over_redaction']:.3f} spans={len(det.spans)} "
                    f"calls={det.calls} {det.latency_seconds:.1f}s",
                    flush=True,
                )
            except Exception as e:
                results[name][doc.id] = None
                print(
                    f"{doc.id[:8]} {name:12s} FAILED after "
                    f"{time.perf_counter() - tick:.1f}s: {type(e).__name__}: {str(e)[:150]}"
                    + (f" [budget: {tool_budget.stopped}]" if tool_budget and tool_budget.stopped
                       else ""),
                    flush=True,
                )
                traceback.print_exc()
    paired = [d.id for d in docs if all(results[m][d.id] for m in methods)]
    print()
    for name, b in budgets.items():
        print(f"{name} spend: ${b.observed_usd:.5f} over {b.attempts} requests; stopped={b.stopped}")
    print(
        f"Paired documents (every tool succeeded): {len(paired)}/{len(docs)}; threshold {THRESHOLD}"
    )
    for title, ids in (("paired documents", paired), ("documents each tool finished", None)):
        print(f"Over the {title}:")
        for name in methods:
            chosen = ids if ids is not None else results[name]
            report(name, [results[name][i] for i in chosen if results[name][i]], results)


def report(name, counts, results):
    gold = sum(c.gold for c in counts)
    tp = sum(c.true_redacted for c in counts)
    non = sum(c.non_pii for c in counts)
    fp = sum(c.excess_redacted for c in counts)
    flagged = sum(c.excess_redacted > 0 for c in counts)
    fails = sum(v is None for v in results[name].values())
    print(
        f"  {name:12s} docs={len(counts)} char recall={tp / gold if gold else float('nan'):.3f} "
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


if __name__ == "__main__":
    _self_check()
    asyncio.run(main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 3))
