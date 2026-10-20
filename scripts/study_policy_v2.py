#!/usr/bin/env python3
"""Bounded wording comparison and fresh paired validation. No retries."""

import argparse
import asyncio
import json
import random
import subprocess
from dataclasses import asdict
from pathlib import Path

from dotenv import load_dotenv
from probe_jev_batching import submitted_case
from run_synthetic_pilot import digest, file_hash, write_json

from pii_joe import (
    Cost,
    DecisionConfig,
    DecisionDetector,
    ExtractionConfig,
    ExtractionDetector,
    Policy,
)
from pii_joe.backends import ClairicBackend, OpenRouterDecisionBackend
from pii_joe.backends.jev import build_request, normalize_response
from pii_joe.evaluation import load_synthetic
from pii_joe.evaluation.run import Budget, BudgetedDecision, BudgetedExtraction, evaluate_document

ROOT = Path(__file__).resolve().parents[1]


def policies():
    names = set(
        json.loads((ROOT / "configs/synthetic-mapping.json").read_text())["mapping"].values()
    )
    return {
        version: Policy(
            tuple(c for c in Policy.default(version=version).categories if c.name in names)
        )
        for version in ("v1", "v2")
    }


def category_cases(documents):
    cases = []
    for doc in documents:
        row = json.loads(
            (ROOT / "results/synthetic-pilot-v3/cells" / f"{doc.id}-decision.json").read_text()
        )
        if row["status"] != "success":
            raise ValueError("Incomplete source pilot")
        for request in row["requests"]:
            if request["question"] != "category" or request["status"] != "success":
                continue
            region = request["region"]
            gold_categories = sorted(
                {
                    g.category
                    for g in doc.gold_spans
                    if max(g.start, region[0]) < min(g.end, region[1])
                }
            )
            cases.append(
                {
                    "id": f"{doc.id}-{request['ordinal']:03d}",
                    "document_id": doc.id,
                    "region": region,
                    "context": request["context"],
                    "visible_intervals": request["visible_intervals"],
                    "gold_categories": gold_categories,
                }
            )
    return cases


def category_row(result, case):
    # DecisionResult freezes probabilities with MappingProxyType; asdict cannot copy it.
    return {
        "status": "success",
        "gold_categories": case["gold_categories"],
        "result": {
            "model": result.model,
            "choice": result.choice,
            "probabilities": dict(result.probabilities),
            "request_id": result.request_id,
            "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens,
            "cost": asdict(result.cost),
            "latency_seconds": result.latency_seconds,
        },
        "requests": [{"status": "success", "cost": asdict(result.cost)}],
    }


def recording_transport(directory, unit):
    import httpx

    class Recording(httpx.AsyncBaseTransport):
        counter = 0

        async def handle_async_request(self, request):
            index = self.counter
            self.counter += 1
            path = directory / f"{unit}-{index:03d}.json"
            record = {"request": json.loads(request.content), "status": "started"}
            write_json(path, record)
            inner = httpx.AsyncHTTPTransport(retries=0)
            try:
                response = await inner.handle_async_request(request)
                await response.aread()
                record.update(
                    status="response", http_status=response.status_code, response=response.json()
                )
                write_json(path, record)
                return response
            finally:
                await inner.aclose()

    return Recording()


async def run(args):
    load_dotenv(ROOT / ".env")
    if subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT).strip():
        raise SystemExit("Commit study code and data before live calls")
    old_docs, old_policy = load_synthetic(
        ROOT / "tests/fixtures/synthetic-probes.jsonl", ROOT / "configs/synthetic-mapping.json"
    )
    fresh, _ = load_synthetic(
        ROOT / "tests/fixtures/policy-validation.jsonl", ROOT / "configs/synthetic-mapping.json"
    )
    policy = policies()
    recorded = json.loads((ROOT / "configs/runs/synthetic-pilot-v3.json").read_text())
    if [asdict(c) for c in old_policy.categories] != recorded["identity"]["policy"]:
        raise ValueError("Old policy does not match source pilot")
    cases = category_cases(old_docs)
    config_d = DecisionConfig(concurrency=2, max_calls=128)
    config_e = ExtractionConfig(max_calls=16)
    rng = random.Random(593)
    order = []
    for case in cases:
        versions = ["v1", "v2"]
        rng.shuffle(versions)
        order.extend(("category", case["id"], version, "decision") for version in versions)
    for doc in fresh:
        conditions = [
            (version, method) for version in policy for method in ("decision", "extraction")
        ]
        rng.shuffle(conditions)
        order.extend(("fresh", doc.id, version, method) for version, method in conditions)
    identity = {
        "revision": subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip(),
        "policy": {v: [asdict(c) for c in p.categories] for v, p in policy.items()},
        "policy_sha256": {v: digest([asdict(c) for c in p.categories]) for v, p in policy.items()},
        "files": {
            name: file_hash(ROOT / name)
            for name in (
                "tests/fixtures/synthetic-probes.jsonl",
                "tests/fixtures/policy-validation.jsonl",
                "configs/synthetic-mapping.json",
                "configs/runs/synthetic-pilot-v3.json",
                "uv.lock",
                "src/pii_joe/backends/jev.py",
                "src/pii_joe/backends/clairic.py",
            )
        },
        "cases": cases,
        "order": order,
        "seed": 593,
        "threshold": 0.5,
        "decision_config": asdict(config_d),
        "extraction_config": asdict(config_e),
        "models": {"decision": "typesafe/jev-1.13", "extraction": "@cf/cloudflare/clairic"},
        "max_calls": 1200,
        "stop_after_usd": 0.04,
        "retries": 0,
        "scope": "Frozen v3 category requests; 20 new authored documents; reserved cases excluded",
        "cost": "Jev reported USD; Clairic estimated USD; shared post-response stop",
    }
    out = Path(args.output)
    for folder in ("cells", "raw"):
        (out / folder).mkdir(parents=True, exist_ok=True)
    manifest = out / "manifest.json"
    audit = {}
    if manifest.exists():
        previous = json.loads(manifest.read_text())
        if digest(previous["identity"]) != digest(identity) and args.resume_save_fix:
            old_revision = previous["identity"]["revision"]
            changed = (
                subprocess.check_output(
                    ["git", "diff", "--name-only", old_revision, identity["revision"]]
                )
                .decode()
                .splitlines()
            )
            allowed = {"scripts/study_policy_v2.py", "tests/test_policy_study.py"}
            if not set(changed) <= allowed:
                raise SystemExit("Resume fix changed files beyond runner/tests")
            audit = {
                "save_fix_revision": identity["revision"],
                "reason": "Recover saved first response after mappingproxy serialization failure",
            }
            identity["revision"] = old_revision
        if digest(previous["identity"]) != digest(identity):
            raise SystemExit("Manifest changed; use a fresh output directory")
        audit = audit or previous.get("save_fix", {})
    fingerprint = digest(identity)
    write_json(manifest, {"identity": identity, "fingerprint": fingerprint, "save_fix": audit})
    if args.resume_save_fix:
        for phase, identifier, version, method in order:
            unit = f"{phase}-{identifier}-{version}-{method}"
            path = out / "cells" / f"{unit}.json"
            raw_path = out / "raw" / f"{unit}-000.json"
            if path.exists() or not raw_path.exists():
                continue
            if phase != "category":
                raise SystemExit("Only category responses can be recovered")
            case = next(c for c in cases if c["id"] == identifier)
            doc = next(d for d in old_docs if d.id == case["document_id"])
            context, regions = submitted_case({**case, "regions": [case["region"]]}, doc)
            raw = json.loads(raw_path.read_text())
            expected = build_request(
                "typesafe/jev-1.13", context, *regions[0], policy[version], "category"
            )
            if (
                raw["status"] != "response"
                or raw["http_status"] != 200
                or raw["request"] != expected
            ):
                raise SystemExit("Cannot safely recover raw response")
            result = normalize_response(raw["response"], policy[version], "category", 0.0)
            row = category_row(result, case)
            row["result"]["latency_seconds"] = None
            row.update(
                unit=unit,
                phase=phase,
                identifier=identifier,
                version=version,
                method=method,
                fingerprint=fingerprint,
                recovered_from_raw=True,
            )
            write_json(path, row)
    budget = Budget(1200, 0.04)
    existing = set()
    for phase, identifier, version, method in order:
        unit = f"{phase}-{identifier}-{version}-{method}"
        path = out / "cells" / f"{unit}.json"
        if path.exists():
            row = json.loads(path.read_text())
            if row["fingerprint"] != fingerprint or row["unit"] != unit:
                raise ValueError("Invalid cached cell")
            existing.add(unit)
            for request in row["requests"]:
                if request["status"] != "not_sent":
                    budget.attempts += 1
                    budget.observe(Cost(**request["cost"]))
            if row["status"] != "success":
                budget.stopped = "Cached failure; review before further calls"
    if len(list((out / "raw").glob("*.json"))) != budget.attempts:
        raise SystemExit("Unaccounted raw request: review usage before continuing")
    case_by_id = {case["id"]: case for case in cases}
    docs_by_id = {doc.id: doc for doc in (*old_docs, *fresh)}
    for phase, identifier, version, method in order:
        unit = f"{phase}-{identifier}-{version}-{method}"
        if unit in existing:
            continue
        if budget.stopped:
            break
        transport = recording_transport(out / "raw", unit)
        if method == "decision":
            backend = BudgetedDecision(
                OpenRouterDecisionBackend(allow_offsite=True, transport=transport), budget
            )
        else:
            backend = BudgetedExtraction(
                ClairicBackend(allow_offsite=True, transport=transport), budget
            )
        if phase == "category":
            case = case_by_id[identifier]
            context, regions = submitted_case(
                {**case, "regions": [case["region"]]}, docs_by_id[case["document_id"]]
            )
            result = await backend.decide(
                context, *regions[0], policy[version], question="category"
            )
            row = category_row(result, case)
        else:
            detector = (
                DecisionDetector(backend, allow_offsite=True, config=config_d)
                if method == "decision"
                else ExtractionDetector(backend, allow_offsite=True, config=config_e)
            )
            row = await evaluate_document(
                docs_by_id[identifier], detector, policy[version], [0, 0.5]
            )
        row.update(
            unit=unit,
            phase=phase,
            identifier=identifier,
            version=version,
            method=method,
            fingerprint=fingerprint,
        )
        write_json(out / "cells" / f"{unit}.json", row)
        print(
            f"{unit}: {row['status']}; {budget.attempts} requests; ${budget.observed_usd:.6f}",
            flush=True,
        )
        if row["status"] != "success":
            budget.stopped = "Failed cell; stop for review"
    write_json(out / "usage.json", asdict(budget))
    if len(list((out / "cells").glob("*.json"))) != len(order) or budget.stopped:
        raise SystemExit("Study incomplete; saved completed cells and raw requests")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-offsite", action="store_true", required=True)
    parser.add_argument("--output", default="results/policy-v2-study")
    parser.add_argument("--resume-save-fix", action="store_true")
    asyncio.run(run(parser.parse_args()))
