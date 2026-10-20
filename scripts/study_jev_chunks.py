#!/usr/bin/env python3
"""Compare 1, 2 and 3-word Jev leaves on the development set only."""

import argparse
import asyncio
import json
import random
import subprocess
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from analyze_jev_misses import explain
from dotenv import load_dotenv
from run_synthetic_pilot import digest, file_hash, write_json

from pii_joe import Cost, DecisionConfig, DecisionDetector
from pii_joe.backends import OpenRouterDecisionBackend
from pii_joe.evaluation import load_synthetic
from pii_joe.evaluation.run import Budget, BudgetedDecision, evaluate_document

ROOT = Path(__file__).resolve().parents[1]


async def run(args):
    load_dotenv(ROOT / ".env")
    if subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT).strip():
        raise SystemExit("Commit changes before running the study")
    docs, policy = load_synthetic(
        ROOT / "tests/fixtures/synthetic-probes.jsonl", ROOT / "configs/synthetic-mapping.json"
    )
    configs = {
        str(n): DecisionConfig(leaf_words=n, concurrency=2, max_calls=128) for n in (1, 2, 3)
    }
    order = []
    rng = random.Random(593)
    for doc in docs:
        sizes = list(configs)
        rng.shuffle(sizes)
        order.extend((doc.id, n) for n in sizes)
    identity = {
        "revision": subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip(),
        "files": {
            name: file_hash(ROOT / name)
            for name in (
                "tests/fixtures/synthetic-probes.jsonl",
                "configs/synthetic-mapping.json",
                "uv.lock",
                "src/pii_joe/backends/jev.py",
            )
        },
        "configs": {n: asdict(c) for n, c in configs.items()},
        "policy": [asdict(c) for c in policy.categories],
        "order": order,
        "seed": 593,
        "threshold": 0.5,
        "model": "typesafe/jev-1.13",
        "max_calls": 1200,
        "stop_after_usd": 0.03,
        "retries": 0,
        "scope": "30 authored development documents; reserved hard cases excluded",
    }
    fingerprint = digest(identity)
    out = Path(args.output)
    (out / "cells").mkdir(parents=True, exist_ok=True)
    manifest = out / "manifest.json"
    if manifest.exists() and json.loads(manifest.read_text())["fingerprint"] != fingerprint:
        raise SystemExit("Manifest changed; use a fresh output directory")
    write_json(manifest, {"identity": identity, "fingerprint": fingerprint})
    budget = Budget(1200, 0.03)
    rows = {}
    for docid, n in order:
        path = out / "cells" / f"{docid}-{n}.json"
        if path.exists():
            row = json.loads(path.read_text())
            if (
                row["fingerprint"] != fingerprint
                or row["document_id"] != docid
                or row["leaf_words"] != int(n)
            ):
                raise ValueError("Invalid cached cell")
            rows[docid, n] = row
            for request in row["requests"]:
                if request["status"] != "not_sent":
                    budget.attempts += 1
                    budget.observe(Cost(**request["cost"]))
            if row["status"] != "success":
                budget.stopped = "Cached failure; review before another run"
    detectors = {
        n: DecisionDetector(
            BudgetedDecision(OpenRouterDecisionBackend(allow_offsite=True), budget),
            allow_offsite=True,
            config=c,
        )
        for n, c in configs.items()
    }
    by_id = {doc.id: doc for doc in docs}
    for docid, n in order:
        if (docid, n) in rows:
            continue
        if budget.stopped:
            break
        row = await evaluate_document(by_id[docid], detectors[n], policy, [0, 0.5])
        row.update(document_id=docid, leaf_words=int(n), fingerprint=fingerprint)
        write_json(out / "cells" / f"{docid}-{n}.json", row)
        rows[docid, n] = row
        print(
            f"{docid}, {n} words: {row['status']}; "
            f"{budget.attempts} requests; ${budget.observed_usd:.6f}",
            flush=True,
        )
    common = [
        doc
        for doc in docs
        if all((doc.id, n) in rows and rows[doc.id, n]["status"] == "success" for n in configs)
    ]
    summary = {"paired_documents": len(common), "budget": asdict(budget), "sizes": {}}
    for n in configs:
        selected = [rows[doc.id, n] for doc in common]
        counts = {
            key: sum(row["curves"]["0.50"][key] for row in selected)
            for key in ("gold", "non_pii", "true_redacted", "excess_redacted")
        }
        causes = Counter()
        for doc, row in zip(common, selected, strict=True):
            causes.update(explain(doc, row)["causes"])
        requests = [req for row in selected for req in row["requests"]]
        lengths = [
            len(doc.text[s["start"] : s["end"]].split())
            for doc, row in zip(common, selected, strict=True)
            for s in row["spans"]
        ]
        summary["sizes"][n] = {
            **counts,
            "recall": counts["true_redacted"] / counts["gold"] if common else None,
            "over_redaction": counts["excess_redacted"] / counts["non_pii"] if common else None,
            "requests": len(requests),
            "input_tokens": sum(r["input_tokens"] or 0 for r in requests),
            "cost_usd": sum(r["cost"]["amount"] or 0 for r in requests),
            "miss_causes": dict(causes),
            "emitted_spans": len(lengths),
            "spans_above_leaf_words": sum(length > int(n) for length in lengths),
            "max_emitted_words": max(lengths, default=0),
            "gold_characters_transmitted": sum(
                r["exposure"]["gold_pii_characters_transmitted"] for r in selected
            ),
            "returned_models": sorted({r["model"] for r in requests}),
        }
    write_json(out / "summary.json", summary)
    if len(common) != len(docs):
        raise SystemExit("Study incomplete; retained cells and usage")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-offsite", action="store_true", required=True)
    parser.add_argument("--output", default="results/jev-chunks-v1")
    asyncio.run(run(parser.parse_args()))
