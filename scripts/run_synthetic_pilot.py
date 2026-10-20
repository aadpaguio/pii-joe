#!/usr/bin/env python3
"""Opt-in resumable paired pilot: authored probe set only, no reserved hard cases."""

import argparse
import asyncio
import hashlib
import json
import platform
import subprocess
from dataclasses import asdict
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

from dotenv import load_dotenv

from pii_joe import Cost, DecisionConfig, DecisionDetector, ExtractionConfig, ExtractionDetector
from pii_joe.backends import ClairicBackend, OpenRouterDecisionBackend
from pii_joe.evaluation import load_synthetic
from pii_joe.evaluation.run import (
    Budget,
    BudgetedDecision,
    BudgetedExtraction,
    evaluate_document,
    summarize,
)

ROOT = Path(__file__).resolve().parents[1]


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
    temporary.replace(path)


async def run(args):
    load_dotenv(ROOT / ".env", override=False)
    dirty = subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT).decode().strip()
    if dirty:
        raise SystemExit(
            "Commit implementation changes before live execution for a reproducible revision"
        )
    data = ROOT / "tests/fixtures/synthetic-probes.jsonl"
    mapping = ROOT / "configs/synthetic-mapping.json"
    documents, policy = load_synthetic(data, mapping)
    documents = documents[: args.limit]
    decision_config = DecisionConfig(concurrency=2, max_calls=64)
    extraction_config = ExtractionConfig(max_calls=16)
    identity = {
        "schema_version": 1,
        "git_revision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT)
        .decode()
        .strip(),
        "dataset_sha256": file_hash(data),
        "mapping": json.loads(mapping.read_text()),
        "mapping_sha256": file_hash(mapping),
        "dependency_lock_sha256": file_hash(ROOT / "uv.lock"),
        "policy": [asdict(category) for category in policy.categories],
        "policy_sha256": digest([asdict(category) for category in policy.categories]),
        "decision_prompt_source_sha256": file_hash(ROOT / "src/pii_joe/backends/jev.py"),
        "extraction_prompt_source_sha256": file_hash(ROOT / "src/pii_joe/backends/clairic.py"),
        "decision_config": asdict(decision_config),
        "extraction_config": asdict(extraction_config),
        "decision_model": "typesafe/jev-1.13",
        "extraction_model": "@cf/cloudflare/clairic",
        "endpoints": {
            "decision": "https://openrouter.ai/api/alpha/decisions",
            "extraction": "https://api.cloudflare.com/client/v4/accounts/{ACCOUNT_ID}/ai/run/"
            "@cf/cloudflare/clairic",
        },
        "thresholds": [i / 10 for i in range(11)],
        "propagate": True,
        "document_ids": [document.id for document in documents],
        "max_requests": args.max_calls,
        "stop_after_usd": args.stop_after_usd,
        "python": platform.python_version(),
        "httpx": version("httpx"),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "run_order": "document order, decision then extraction; documents sequential",
        "seed": None,
        "retries": 0,
        "cost_semantics": "OpenRouter reported USD; Clairic estimated at 0.10 USD/M input tokens; "
        "combined observed-cost stop is not a provider-enforced cap",
        "latency_semantics": "original uncached end-to-end samples including client setup/network; "
        "resume replays stored accuracy without new latency measurements",
        "scope": (
            "authored development pilot; six-Category intersection; reserved hard cases excluded"
        ),
    }
    fingerprint = digest(identity)
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    cells = output / "cells"
    cells.mkdir(exist_ok=True)
    manifest_path = output / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text())
        if manifest["fingerprint"] != fingerprint:
            raise SystemExit("Run manifest differs; choose a fresh output directory")
    else:
        manifest = {
            "identity": identity,
            "fingerprint": fingerprint,
            "created_at": datetime.now(UTC).isoformat(),
        }
        write_json(manifest_path, manifest)
    budget = Budget(args.max_calls, args.stop_after_usd)
    detectors = {
        "decision": DecisionDetector(
            BudgetedDecision(OpenRouterDecisionBackend(allow_offsite=True), budget),
            allow_offsite=True,
            config=decision_config,
        ),
        "extraction": ExtractionDetector(
            BudgetedExtraction(ClairicBackend(allow_offsite=True), budget),
            allow_offsite=True,
            config=extraction_config,
        ),
    }
    rows = []
    cached = 0
    # Restore ALL existing usage before any new request, regardless of cell iteration order.
    for document in documents:
        for method in detectors:
            path = cells / f"{document.id}-{method}.json"
            if not path.exists():
                continue
            row = json.loads(path.read_text())
            if (
                row["fingerprint"] != fingerprint
                or row["document_id"] != document.id
                or row["method"] != method
                or row["text_sha256"] != digest(document.text)
            ):
                raise SystemExit("Invalid cached cell identity")
            rows.append(row)
            cached += 1
            for request in row["requests"]:
                if request["status"] != "not_sent":
                    budget.attempts += 1
                    budget.observe(Cost(**request["cost"]))
            if row["status"] != "success":
                budget.stopped = "cached failed cell; review failure before starting a fresh run"
    existing = {(row["document_id"], row["method"]) for row in rows}
    for document in documents:
        for method, detector in detectors.items():
            if (document.id, method) in existing:
                continue
            if budget.stopped:
                break
            row = await evaluate_document(document, detector, policy, identity["thresholds"])
            row.update(
                document_id=document.id,
                method=method,
                fingerprint=fingerprint,
                text_sha256=digest(document.text),
            )
            write_json(cells / f"{document.id}-{method}.json", row)
            rows.append(row)
            print(
                f"{document.id} {method}: {row['status']}; "
                f"total attempts={budget.attempts}, observed USD={budget.observed_usd:.6f}",
                flush=True,
            )
        if budget.stopped:
            break
    summary = summarize(documents, rows)
    summary.update(
        fingerprint=fingerprint,
        cached_cells=cached,
        stopped_reason=budget.stopped,
        budget=asdict(budget),
    )
    write_json(output / "summary.json", summary)
    print(json.dumps(summary, indent=2))
    if summary["paired_successful_documents"] != len(documents):
        raise SystemExit("Pilot incomplete; failures/missing cells retained explicitly")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-offsite", action="store_true", required=True)
    parser.add_argument("--output", default="results/synthetic-pilot-v2")
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--max-calls", type=int, default=400)
    parser.add_argument("--stop-after-usd", type=float, default=0.05)
    args = parser.parse_args()
    if not 1 <= args.limit <= 30 or not 1 <= args.max_calls <= 400:
        parser.error("Limit must be 1..30 and max-calls must be 1..400")
    if not 0 < args.stop_after_usd <= 0.05:
        parser.error("Observed cost stop must be in (0, 0.05] USD")
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
