#!/usr/bin/env python3
"""Pre-registered Jev batching probe on real v2 splits from authored development data."""

import argparse
import asyncio
import hashlib
import json
import math
import os
import random
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv

from pii_joe.backends.jev import ENDPOINT, build_request
from pii_joe.detectors.decision import _split, sentence_intervals
from pii_joe.evaluation import load_synthetic
from pii_joe.offsets import protect_context

ROOT = Path(__file__).resolve().parents[1]
MODEL = "typesafe/jev-1.13"
RULE = {
    "version": "jev-batching-v1",
    "seed": 593,
    "pair_target": 40,
    "combined_leaf_target": 6,
    "question_counts": [1, 2, 4, 8, 16, 32],
    "limit_repetitions": 2,
    "batching_adoption": {
        "prune_flips_B_vs_A_no_more_than_A_repeat_vs_A": True,
        "order_flips_at_all_three_thresholds_no_more_than_noise": True,
        "order_mean_and_max_absolute_delta_no_more_than_noise": True,
        "minimum_cost_per_question_reduction": 0.30,
        "all_40_pairs_complete_and_same_returned_model": True,
    },
    "combined_leaf": "Descriptive only: compare six preselected leaf regions with separate "
    "presence/category versus both; no combined-leaf adoption from sibling evidence.",
    "selection": "First choose one observed split per sentence context, then deeper splits, "
    "in fixed corpus/region order; first 40 events, without consulting model scores/gold.",
    "order": "Seeded block counterbalancing [A,A_repeat] and [B,B_swap]; keep order within blocks.",
    "limits": "One longer state formed from first 32 development sentence roots, held fixed for "
    "all question counts; each count repeated twice. This is a composed development input.",
    "context": "Reconstruct v2 sibling context from visible original intervals; use identical "
    "protected source text in all conditions, serialized as JSON text as in current adapter.",
}


def hash_json(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
    temporary.replace(path)


def _documents():
    return load_synthetic(
        ROOT / "tests/fixtures/synthetic-probes.jsonl", ROOT / "configs/synthetic-mapping.json"
    )


def prepare(path):
    documents, _ = _documents()
    candidates = []
    for document in documents:
        row = json.loads(
            (ROOT / "results/synthetic-pilot-v2/cells" / f"{document.id}-decision.json").read_text()
        )
        presence = {
            tuple(record["region"]): record
            for record in row["requests"]
            if record["question"] == "presence" and record["status"] == "success"
        }
        for region, parent in sorted(presence.items()):
            halves = _split(document.text, region)
            if halves is None or not all(half in presence for half in halves):
                continue
            left, right = (presence[half] for half in halves)
            if (
                left["context"] != right["context"]
                or left["visible_intervals"] != right["visible_intervals"]
            ):
                raise ValueError("Siblings did not share the same submitted context")
            candidates.append(
                {
                    "document_id": document.id,
                    "context": parent["context"],
                    "parent": list(region),
                    "regions": [list(half) for half in halves],
                    "visible_intervals": left["visible_intervals"],
                }
            )
    first, later, seen = [], [], set()
    for candidate in candidates:
        key = (candidate["document_id"], tuple(candidate["context"]))
        (later if key in seen else first).append(candidate)
        seen.add(key)
    selected = (first + later)[: RULE["pair_target"]]
    if len(selected) != RULE["pair_target"]:
        raise ValueError("Insufficient observed v2 split events")
    documents_by_id = {document.id: document for document in documents}
    leaves = []
    for index, case in enumerate(selected):
        for side, (a, b) in enumerate(case["regions"]):
            if len(documents_by_id[case["document_id"]].text[a:b].split()) <= 3:
                leaves.append({"pair": index, "side": side})
    sentences = []
    for document in documents:
        sentences.extend(
            {"document_id": document.id, "interval": list(interval)}
            for interval in sentence_intervals(document.text)
        )
    if len(sentences) < 32:
        raise ValueError("Need 32 development sentence roots for limit input")
    spec = {
        "rule": RULE,
        "candidates": len(candidates),
        "distinct_contexts": len(seen),
        "pairs": selected,
        "leaves": leaves[: RULE["combined_leaf_target"]],
        "limit_sentences": sentences[:32],
        "baseline_manifest_sha256": hashlib.sha256(
            (ROOT / "configs/runs/synthetic-pilot-v2.json").read_bytes()
        ).hexdigest(),
        "dataset_sha256": hashlib.sha256(
            (ROOT / "tests/fixtures/synthetic-probes.jsonl").read_bytes()
        ).hexdigest(),
    }
    atomic_json(path, spec)
    return spec


def submitted_case(case, document):
    start, end = case["context"]
    cursor, protected = start, []
    for a, b in case["visible_intervals"]:
        if cursor < a:
            protected.append((cursor, a))
        cursor = b
    if cursor < end:
        protected.append((cursor, end))
    mapped = protect_context(document.text, (start, end), tuple(protected))
    regions = [mapped.submitted_interval(*region) for region in case["regions"]]
    return mapped.text, regions


def batch_payload(context, regions, policy, swapped=False):
    (a, b), (c, d) = regions
    if b != c:
        raise ValueError("Batching probe requires adjacent sibling regions")
    separate = build_request(MODEL, context, a, b, policy, "presence")
    original = separate["questions"]["contains_pii"]["instructions"]
    questions = {
        "r1": {
            "type": "noul",
            "instructions": original.replace("the region field", "the r1 field"),
        },
        "r2": {
            "type": "noul",
            "instructions": original.replace("the region field", "the r2 field"),
        },
    }
    # Explicitly identify both region fields as context for each other as well.
    for question in questions.values():
        question["instructions"] = question["instructions"].replace(
            "before and after provide context.", "all other fields provide context."
        )
    if swapped:
        questions = dict(reversed(list(questions.items())))
    state = json.dumps(
        {"before": context[:a], "r1": context[a:b], "r2": context[c:d], "after": context[d:]},
        ensure_ascii=False,
    )
    return {"model": MODEL, "state": state, "questions": questions}


def validate_response(body, payload):
    try:
        if not isinstance(body, dict) or body.get("error") or body.get("truncated", False):
            raise ValueError
        if not isinstance(body["model"], str) or not body["model"]:
            raise ValueError
        answers = body["answers"]
        if set(answers) != set(payload["questions"]):
            raise ValueError
        for key, question in payload["questions"].items():
            answer = answers[key]
            if answer["type"] != question["type"]:
                raise ValueError
            if question["type"] == "noul":
                p = answer["noul"]
                if (
                    isinstance(p, bool)
                    or not isinstance(p, int | float)
                    or not math.isfinite(p)
                    or not 0 <= p <= 1
                ):
                    raise ValueError
            else:
                scores = answer["probabilities"]
                if set(scores) != set(question["criteria"]) or answer["choice"] not in scores:
                    raise ValueError
                if any(
                    isinstance(p, bool)
                    or not isinstance(p, int | float)
                    or not math.isfinite(p)
                    or not 0 <= p <= 1
                    for p in scores.values()
                ):
                    raise ValueError
                if not math.isclose(sum(scores.values()), 1, abs_tol=0.01):
                    raise ValueError
                if scores[answer["choice"]] != max(scores.values()):
                    raise ValueError
        return True
    except (TypeError, KeyError, ValueError, AttributeError):
        return False


def compare(left, right):
    deltas = [abs(a - b) for a, b in zip(left, right, strict=True)]
    flips = {}
    for threshold in (0.05, 0.5, 0.9):
        keep = (
            (lambda p, t=threshold: p > t) if threshold == 0.9 else (lambda p, t=threshold: p >= t)
        )
        flips[str(threshold)] = sum(keep(a) != keep(b) for a, b in zip(left, right, strict=True))
    return {
        "n": len(deltas),
        "mean_absolute_delta": sum(deltas) / len(deltas) if deltas else None,
        "max_absolute_delta": max(deltas) if deltas else None,
        "flips": flips,
    }


def analyze(artifact):
    records = artifact["records"]
    complete_pairs, vectors = [], {key: [] for key in ("A", "A_repeat", "B", "B_swap")}
    for index in range(len(artifact["spec"]["pairs"])):
        group = [r for r in records if r["case"] == f"pair-{index:02d}"]
        if len(group) != 6 or not all(r["valid"] for r in group):
            continue
        complete_pairs.append(index)
        for condition in vectors:
            chosen = [r for r in group if r["condition"] == condition]
            if condition.startswith("A"):
                chosen.sort(key=lambda r: r["side"])
                vectors[condition].extend(
                    r["response"]["answers"]["contains_pii"]["noul"] for r in chosen
                )
            else:
                vectors[condition].extend(
                    chosen[0]["response"]["answers"][key]["noul"] for key in ("r1", "r2")
                )
    comparisons = {
        "noise": compare(vectors["A"], vectors["A_repeat"]),
        "batching": compare(vectors["A"], vectors["B"]),
        "order": compare(vectors["B"], vectors["B_swap"]),
    }
    conditions = {}
    for condition in sorted({r["condition"] for r in records}):
        chosen = [r for r in records if r["condition"] == condition and r["valid"]]
        questions = sum(len(r["request"]["questions"]) for r in chosen)
        conditions[condition] = {
            "valid_requests": len(chosen),
            "questions": questions,
            "input_tokens_per_question": sum(r["response"]["usage"]["input_tokens"] for r in chosen)
            / questions
            if questions
            else None,
            "usd_per_question": sum(r["response"]["usage"]["cost"] for r in chosen) / questions
            if questions
            else None,
        }
    savings = None
    if complete_pairs and conditions.get("A", {}).get("usd_per_question"):
        savings = 1 - conditions["B"]["usd_per_question"] / conditions["A"]["usd_per_question"]
    same_model = (
        len({r["response"]["model"] for r in records if r["valid"] and r["condition"] in vectors})
        == 1
    )
    noise, order = comparisons["noise"], comparisons["order"]
    gates = {
        "all_40_pairs_complete_same_model": len(complete_pairs) == 40 and same_model,
        "prune_flips_no_more_than_noise": comparisons["batching"]["flips"]["0.05"]
        <= noise["flips"]["0.05"],
        "order_flips_no_more_than_noise": all(
            order["flips"][key] <= noise["flips"][key] for key in noise["flips"]
        ),
        "order_mean_max_no_more_than_noise": bool(complete_pairs)
        and order["mean_absolute_delta"] <= noise["mean_absolute_delta"]
        and order["max_absolute_delta"] <= noise["max_absolute_delta"],
        "cost_reduction_at_least_30_percent": savings is not None and savings >= 0.30,
    }
    combined = []
    for leaf_index, leaf in enumerate(artifact["spec"]["leaves"]):
        a = next(
            (
                r
                for r in records
                if r["case"] == f"pair-{leaf['pair']:02d}"
                and r["condition"] == "A"
                and r["side"] == leaf["side"]
                and r["valid"]
            ),
            None,
        )
        ar = next(
            (
                r
                for r in records
                if r["case"] == f"pair-{leaf['pair']:02d}"
                and r["condition"] == "A_repeat"
                and r["side"] == leaf["side"]
                and r["valid"]
            ),
            None,
        )
        cat = next(
            (
                r
                for r in records
                if r["case"] == f"leaf-{leaf_index}"
                and r["condition"] == "C_category"
                and r["valid"]
            ),
            None,
        )
        both = next(
            (
                r
                for r in records
                if r["case"] == f"leaf-{leaf_index}" and r["condition"] == "C_both" and r["valid"]
            ),
            None,
        )
        if all(record is not None for record in (a, ar, cat, both)):
            combined.append(
                {
                    "leaf": leaf_index,
                    "presence_separate": a["response"]["answers"]["contains_pii"]["noul"],
                    "presence_repeat": ar["response"]["answers"]["contains_pii"]["noul"],
                    "presence_both": both["response"]["answers"]["contains_pii"]["noul"],
                    "category_agrees": cat["response"]["answers"]["category"]["choice"]
                    == both["response"]["answers"]["category"]["choice"],
                    "separate_cost": a["response"]["usage"]["cost"]
                    + cat["response"]["usage"]["cost"],
                    "both_cost": both["response"]["usage"]["cost"],
                }
            )
    return {
        "complete_pairs": len(complete_pairs),
        "comparisons": comparisons,
        "conditions": conditions,
        "cost_reduction": savings,
        "gates": gates,
        "adopt_sibling_batching": all(gates.values()),
        "combined_leaves": combined,
        "attempts": len(records),
        "reported_usd": artifact["reported_usd"],
        "unknown_cost_attempts": sum(r.get("known_cost") is None for r in records),
        "limits": [
            {
                "condition": r["condition"],
                "questions": len(r["request"]["questions"]),
                "http_status": r.get("http_status"),
                "valid": r["valid"],
                "truncated": r.get("response", {}).get("truncated"),
                "usage": r.get("response", {}).get("usage"),
                "latency_seconds": r["latency_seconds"],
            }
            for r in records
            if r["condition"].startswith("limit-")
        ],
    }


async def run(args):
    import httpx

    if not args.allow_offsite:
        raise SystemExit("Use --allow-offsite to run hosted synthetic probes")
    if subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT).strip():
        raise SystemExit("Commit the pre-registered rule and probe before live execution")
    spec = json.loads(Path(args.spec).read_text())
    if spec["rule"] != RULE:
        raise SystemExit("Pre-registered rule disagrees with probe source")
    documents, policy = _documents()
    if (
        spec["dataset_sha256"]
        != hashlib.sha256((ROOT / "tests/fixtures/synthetic-probes.jsonl").read_bytes()).hexdigest()
    ):
        raise SystemExit("Development fixture changed")
    by_id = {document.id: document for document in documents}
    load_dotenv(ROOT / ".env", override=False)
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise SystemExit("OPENROUTER_API_KEY missing")
    output = Path(args.output)
    if output.exists():
        raise SystemExit("Output exists; do not silently repeat or overwrite a live probe")
    artifact = {
        "created_at": datetime.now(UTC).isoformat(),
        "endpoint": ENDPOINT,
        "git_revision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT)
        .decode()
        .strip(),
        "spec": spec,
        "spec_sha256": hash_json(spec),
        "records": [],
        "reported_usd": 0.0,
        "retries": 0,
        "max_requests": 264,
        "stop_after_usd": args.stop_after_usd,
    }

    async def send(client, payload, condition, case, side=None):
        if len(artifact["records"]) >= 264 or artifact["reported_usd"] >= args.stop_after_usd:
            raise RuntimeError("Request or observed cost stop reached")
        encoded = json.dumps(
            payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode()
        record = {
            "condition": condition,
            "case": case,
            "side": side,
            "request": payload,
            "request_sha256": hashlib.sha256(encoded).hexdigest(),
            "question_order": list(payload["questions"]),
            "valid": False,
            "known_cost": None,
        }
        artifact["records"].append(record)
        tick = time.perf_counter()
        try:
            response = await client.post(
                ENDPOINT,
                content=encoded,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            )
            record["http_status"] = response.status_code
            body = response.json()
            record["response"] = body
            record["valid"] = response.status_code == 200 and validate_response(body, payload)
            usage = body.get("usage", {})
            cost = usage.get("cost")
            if (
                isinstance(cost, bool)
                or not isinstance(cost, int | float)
                or not math.isfinite(cost)
                or cost < 0
            ):
                raise RuntimeError("Missing/invalid reported cost; stop before further requests")
            record["known_cost"] = cost
            artifact["reported_usd"] += cost
            if record["valid"] and (
                type(usage.get("input_tokens")) is not int or usage["input_tokens"] < 0
            ):
                record["valid"] = False
            return record
        finally:
            record["latency_seconds"] = time.perf_counter() - tick
            atomic_json(output, artifact)

    rng = random.Random(RULE["seed"])
    contexts = []
    try:
        async with httpx.AsyncClient(
            timeout=30, follow_redirects=False, transport=httpx.AsyncHTTPTransport(retries=0)
        ) as client:
            for index, case in enumerate(spec["pairs"]):
                context, regions = submitted_case(case, by_id[case["document_id"]])
                contexts.append((context, regions))
                conditions = ["A", "A_repeat", "B", "B_swap"]
                if rng.randrange(2):
                    conditions = ["B", "B_swap", "A", "A_repeat"]
                for condition in conditions:
                    if condition.startswith("A"):
                        for side, (a, b) in enumerate(regions):
                            await send(
                                client,
                                build_request(MODEL, context, a, b, policy, "presence"),
                                condition,
                                f"pair-{index:02d}",
                                side,
                            )
                    else:
                        await send(
                            client,
                            batch_payload(context, regions, policy, condition == "B_swap"),
                            condition,
                            f"pair-{index:02d}",
                        )
                print(
                    f"pair {index + 1}/40; requests={len(artifact['records'])}; "
                    f"USD={artifact['reported_usd']:.6f}",
                    flush=True,
                )
            for index, leaf in enumerate(spec["leaves"]):
                context, regions = contexts[leaf["pair"]]
                a, b = regions[leaf["side"]]
                for question in ("category", "both"):
                    await send(
                        client,
                        build_request(MODEL, context, a, b, policy, question),
                        "C_" + question,
                        f"leaf-{index}",
                    )
            state = {
                f"s{index + 1}": by_id[item["document_id"]].text[slice(*item["interval"])]
                for index, item in enumerate(spec["limit_sentences"])
            }
            for count in RULE["question_counts"]:
                for repetition in range(2):
                    questions = {}
                    for index in range(count):
                        original = build_request(MODEL, "x", 0, 1, policy, "presence")["questions"][
                            "contains_pii"
                        ]
                        questions[f"s{index + 1}"] = {
                            "type": "noul",
                            "instructions": original["instructions"]
                            .replace("the region field", f"the s{index + 1} field")
                            .replace(
                                "before and after provide context.",
                                "all other fields provide context.",
                            ),
                        }
                    await send(
                        client,
                        {
                            "model": MODEL,
                            "state": json.dumps(state, ensure_ascii=False),
                            "questions": questions,
                        },
                        f"limit-{count}",
                        f"limit-{count}-{repetition}",
                    )
    except (httpx.RequestError, ValueError, RuntimeError) as error:
        artifact["stopped_reason"] = type(error).__name__
        print("Probe stopped; retained all attempts, no automatic retries")
    artifact["summary"] = analyze(artifact)
    atomic_json(output, artifact)
    print(json.dumps(artifact["summary"], indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-offsite", action="store_true")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--spec", default="configs/jev-batching-probe.json")
    parser.add_argument("--output", default="results/jev-batching-probe.json")
    parser.add_argument("--stop-after-usd", type=float, default=0.02)
    args = parser.parse_args()
    if not 0 < args.stop_after_usd <= 0.02:
        parser.error("Observed cost stop must be in (0, 0.02] USD")
    if args.prepare_only:
        spec = prepare(Path(args.spec))
        print(
            f"Prepared {len(spec['pairs'])} observed split events from "
            f"{spec['distinct_contexts']} contexts; raw candidate count {spec['candidates']}"
        )
    else:
        asyncio.run(run(args))


if __name__ == "__main__":
    main()
