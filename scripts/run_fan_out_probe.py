#!/usr/bin/env python3
"""Pre-registered fan-out probe (docs/fan-out-protocol.md): A, A' separate vs B fan_out."""

import argparse
import asyncio
import json
import random
import subprocess
from pathlib import Path

from dotenv import load_dotenv

from pii_joe import DecisionConfig, DecisionDetector, DecisionFailure
from pii_joe.backends import OpenRouterDecisionBackend
from pii_joe.evaluation import load_synthetic
from pii_joe.evaluation.metrics import character_counts, intersection_size, size
from pii_joe.evaluation.run import Budget, BudgetedDecision
from pii_joe.offsets import union_intervals

ROOT = Path(__file__).resolve().parents[1]
CONDITIONS = {"A": False, "A_prime": False, "B": True}
THRESHOLD = 0.5


def disagreement(left, right):
    return size(left) + size(right) - 2 * intersection_size(left, right)


async def run(args):
    load_dotenv(ROOT / ".env", override=False)
    if subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT).decode().strip():
        raise SystemExit("Commit the protocol and code before live execution")
    output = Path(args.output)
    if output.exists():
        raise SystemExit("Choose a fresh output directory")
    output.mkdir(parents=True)
    documents, policy = load_synthetic(
        ROOT / "tests/fixtures/synthetic-probes.jsonl", ROOT / "configs/synthetic-mapping.json"
    )
    budget = Budget(900, 0.03)
    rng = random.Random(593)
    cells = []
    for document in documents:
        order = list(CONDITIONS)
        rng.shuffle(order)
        for condition in order:
            detector = DecisionDetector(
                BudgetedDecision(OpenRouterDecisionBackend(allow_offsite=True), budget),
                allow_offsite=True,
                config=DecisionConfig(concurrency=2, max_calls=64, fan_out=CONDITIONS[condition]),
            )
            cell = {"document_id": document.id, "condition": condition}
            try:
                detection = await detector.adetect(document.text, policy, propagate=True)
            except DecisionFailure as error:
                cell.update(status="failed", error=str(error), calls=len(error.requests))
            else:
                counts = character_counts(document, detection, THRESHOLD)
                cell.update(
                    status="success",
                    calls=detection.calls,
                    usd=detection.cost.amount,
                    latency_seconds=detection.latency_seconds,
                    models=sorted({r.model for r in detection.requests if r.model}),
                    questions=[r.question for r in detection.requests],
                    redacted=union_intervals(
                        [(s.start, s.end) for s in detection.spans if s.probability >= THRESHOLD]
                    ),
                    counts=counts.metrics(),
                )
            cells.append(cell)
            with open(output / "cells.jsonl", "a") as f:
                f.write(json.dumps(cell) + "\n")
            print(f"{document.id} {condition}: {cell['status']} calls={cell['calls']}", flush=True)
            if cell["status"] != "success" or budget.stopped:
                raise SystemExit(f"Probe incomplete: {cell.get('error') or budget.stopped}")
    summary = analyze(documents, cells)
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


def analyze(documents, cells):
    by = {(c["document_id"], c["condition"]): c for c in cells}
    ids = [d.id for d in documents]
    totals = {}
    for condition in CONDITIONS:
        rows = [by[i, condition] for i in ids]
        c = {k: sum(r["counts"][k] for r in rows) for k in ("gold", "non_pii", "true_redacted")}
        c["excess_redacted"] = sum(r["counts"]["excess_redacted"] for r in rows)
        totals[condition] = {
            "requests": sum(r["calls"] for r in rows),
            "usd": sum(r["usd"] for r in rows),
            "wall_seconds": sum(r["latency_seconds"] for r in rows),
            "recall": c["true_redacted"] / c["gold"],
            "over_redaction": c["excess_redacted"] / c["non_pii"],
            "gold": c["gold"],
        }

    def dis(x, y):
        return sum(disagreement(by[i, x]["redacted"], by[i, y]["redacted"]) for i in ids)

    a, ap, b = totals["A"], totals["A_prime"], totals["B"]
    noise = dis("A", "A_prime")
    b_dis = (dis("B", "A") + dis("B", "A_prime")) / 2
    models = {m for c in cells for m in c["models"]}
    gates = {
        "1_all_cells_one_model": len(cells) == 3 * len(ids) and len(models) == 1,
        "2_accuracy": b["recall"] >= min(a["recall"], ap["recall"]) - 0.01
        and b["over_redaction"] <= max(a["over_redaction"], ap["over_redaction"]) + 0.01,
        "3_disagreement": b_dis <= max(1.5 * noise, 0.01 * a["gold"]),
        "4_requests": b["requests"] <= 0.85 * (a["requests"] + ap["requests"]) / 2,
        "5_cost": b["usd"] <= 1.05 * (a["usd"] + ap["usd"]) / 2,
    }
    return {
        "totals": totals,
        "noise_disagreement_A_vs_A_prime": noise,
        "mean_disagreement_B": b_dis,
        "models": sorted(models),
        "gates": gates,
        "adopt": all(gates.values()),
    }


def _self_check():
    assert disagreement([(0, 4)], [(2, 6)]) == 4
    assert disagreement([], [(0, 3)]) == 3


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-offsite", action="store_true", required=True)
    parser.add_argument("--output", default="results/fan-out-probe-v1")
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    _self_check()
    main()
