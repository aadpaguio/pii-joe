#!/usr/bin/env python3
"""Summarize the fixed policy experiment using saved results only."""

import json
from pathlib import Path

from run_synthetic_pilot import write_json

ROOT = Path(__file__).resolve().parents[1]


def compare_categories(pairs):
    summary = {
        "pii_chunks": 0,
        "pii_free_chunks": 0,
        "pii_none_to_category": 0,
        "pii_none_to_correct_category": 0,
        "pii_category_to_none": 0,
        "new_false_positives": 0,
        "removed_false_positives": 0,
        "versions": {
            v: {
                "pii_none": 0,
                "pii_wrong_category": 0,
                "pii_correct_category": 0,
                "pii_free_category": 0,
                "requests": 0,
                "input_tokens": 0,
                "cost_usd": 0.0,
            }
            for v in ("v1", "v2")
        },
    }
    for old, new in pairs:
        gold = old["gold_categories"]
        if gold != new["gold_categories"]:
            raise ValueError("Paired labels disagree")
        a, b = old["result"]["choice"], new["result"]["choice"]
        summary["pii_chunks" if gold else "pii_free_chunks"] += 1
        if gold:
            summary["pii_none_to_category"] += a == "none" and b != "none"
            summary["pii_none_to_correct_category"] += a == "none" and b in gold
            summary["pii_category_to_none"] += a != "none" and b == "none"
        else:
            summary["new_false_positives"] += a == "none" and b != "none"
            summary["removed_false_positives"] += a != "none" and b == "none"
        for version, row in (("v1", old), ("v2", new)):
            result = row["result"]
            counts = summary["versions"][version]
            counts["requests"] += 1
            counts["input_tokens"] += result["input_tokens"] or 0
            counts["cost_usd"] += result["cost"]["amount"]
            if gold:
                counts["pii_none"] += result["choice"] == "none"
                counts["pii_wrong_category"] += result["choice"] not in ["none", *gold]
                counts["pii_correct_category"] += result["choice"] in gold
            else:
                counts["pii_free_category"] += result["choice"] != "none"
    return summary


def summarize_fresh(rows, document_ids):
    common = [
        identifier
        for identifier in document_ids
        if all(
            any(
                r["identifier"] == identifier
                and r["version"] == version
                and r["method"] == method
                and r["status"] == "success"
                for r in rows
            )
            for version in ("v1", "v2")
            for method in ("decision", "extraction")
        )
    ]
    result = {
        "requested_documents": len(document_ids),
        "paired_documents": len(common),
        "missing_or_failed_documents": sorted(set(document_ids) - set(common)),
        "conditions": {},
    }
    for method in ("decision", "extraction"):
        for version in ("v1", "v2"):
            selected = [
                r
                for r in rows
                if r["identifier"] in common and r["method"] == method and r["version"] == version
            ]
            counts = {
                k: sum(r["curves"]["0.50"][k] for r in selected)
                for k in ("gold", "non_pii", "true_redacted", "excess_redacted")
            }
            requests = [q for r in selected for q in r["requests"] if q["status"] != "not_sent"]
            result["conditions"][f"{method}-{version}"] = {
                **counts,
                "recall": counts["true_redacted"] / counts["gold"] if counts["gold"] else None,
                "over_redaction": counts["excess_redacted"] / counts["non_pii"]
                if counts["non_pii"]
                else None,
                "all_returned_pii": sum(r["curves"]["0.00"]["true_redacted"] for r in selected),
                "all_returned_non_pii": sum(
                    r["curves"]["0.00"]["excess_redacted"] for r in selected
                ),
                "requests": len(requests),
                "input_tokens": sum(q["input_tokens"] or 0 for q in requests),
                "cost_usd": sum(q["cost"]["amount"] or 0 for q in requests),
                "cost_statuses": sorted({q["cost"]["status"] for q in requests}),
                "returned_models": sorted({q["model"] for q in requests}),
                "gold_characters_transmitted": sum(
                    r["exposure"]["gold_pii_characters_transmitted"] for r in selected
                ),
            }
    return result


def main():
    source = ROOT / "results/policy-v2-study"
    manifest = json.loads((source / "manifest.json").read_text())
    cells = {p.stem: json.loads(p.read_text()) for p in (source / "cells").glob("*.json")}
    if len(cells) != len(manifest["identity"]["order"]):
        raise SystemExit("Study incomplete; do not publish a complete comparison")
    pairs = [
        (cells[f"category-{case['id']}-v1-decision"], cells[f"category-{case['id']}-v2-decision"])
        for case in manifest["identity"]["cases"]
    ]
    category = compare_categories(pairs)
    ids = sorted(
        {
            identifier
            for phase, identifier, _, _ in manifest["identity"]["order"]
            if phase == "fresh"
        }
    )
    fresh = summarize_fresh([r for r in cells.values() if r["phase"] == "fresh"], ids)
    usage = json.loads((source / "usage.json").read_text())
    result = {"category_comparison": category, "fresh_validation": fresh, "usage": usage}
    result["category_answers"] = [
        {
            "case_id": case["id"],
            "gold_categories": old["gold_categories"],
            "v1": old["result"],
            "v2": new["result"],
        }
        for case, (old, new) in zip(manifest["identity"]["cases"], pairs, strict=True)
    ]
    target = ROOT / "docs/reports"
    write_json(target / "policy-v2.json", result)
    write_json(ROOT / "configs/runs/policy-v2.json", manifest)
    lines = [
        "# Default policy v2: measured results",
        "",
        "V2 explains which fragments count as PII and gives invented examples. "
        "The wording was committed before the 20 new validation documents were authored. "
        "It was not changed after seeing model answers. "
        "The five reserved hard cases were not used.",
        "",
        "## Same saved chunks, different descriptions",
        "",
        f"We asked the category question on all {len(pairs)} saved v3 chunks, with the exact "
        "same protected context and region. Each chunk was asked once with each policy. "
        f"Gold labels identify {category['pii_chunks']} chunks containing PII and "
        f"{category['pii_free_chunks']} without PII. A chunk may contain several categories; "
        "a category answer is counted as correct if it matches any gold category in that chunk.",
        "",
        "| Category answer | V1 | V2 |",
        "|---|---:|---:|",
    ]
    for label, key in (
        ("PII chunks answered `none`", "pii_none"),
        ("PII chunks given a matching category", "pii_correct_category"),
        ("PII chunks given a wrong category", "pii_wrong_category"),
        ("PII-free chunks given a category", "pii_free_category"),
    ):
        lines.append(
            f"| {label} | {category['versions']['v1'][key]} | {category['versions']['v2'][key]} |"
        )
    lines += [
        "",
        f"On PII chunks, {category['pii_none_to_category']} changed from `none` to a category; "
        f"{category['pii_none_to_correct_category']} of those changed to a matching category. "
        f"{category['pii_category_to_none']} changed in the other direction, to `none`.",
        "",
        f"On PII-free chunks, v2 added {category['new_false_positives']} unwanted answer(s) "
        f"and removed {category['removed_false_positives']} old category answers.",
        "",
        "These are answers on chunks reached by the old search, not full detector recall. "
        "One answer per policy cannot separate wording effects from all model variation.",
        "",
        "## Both methods on new documents",
        "",
        f"All {fresh['paired_documents']} documents finished under both methods and both policies. "
        "The four conditions ran in shuffled order within each document, using seed 593. "
        "The redaction cutoff stayed at 0.5, Jev leaves at three words, and all other detector "
        "settings stayed fixed. This part includes changes to discovery and protected context.",
        "",
        "| Method | Policy | PII hidden | Innocent text hidden | Requests | Input tokens | Cost |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for key, row in fresh["conditions"].items():
        method, version = key.split("-")
        label = "Jev" if method == "decision" else "Clairic"
        lines.append(
            f"| {label} | {version} | {row['recall']:.1%} "
            f"({row['true_redacted']}/{row['gold']}) | {row['over_redaction']:.1%} "
            f"({row['excess_redacted']}/{row['non_pii']}) | {row['requests']} | "
            f"{row['input_tokens']:,} | ${row['cost_usd']:.6f} |"
        )
    old = fresh["conditions"]["extraction-v1"]
    new = fresh["conditions"]["extraction-v2"]
    lines += [
        "",
        "### Why Clairic hid less PII",
        "",
        f"Before applying any score cutoff, Clairic returned spans covering "
        f"{old['all_returned_pii']}/{old['gold']} PII characters under v1 and "
        f"{new['all_returned_pii']}/{new['gold']} under v2. "
        "The drop at 0.5 therefore does not mean it extracted much less PII. "
        "More of the returned PII had field scores below 0.5.",
        "",
        f"The cutoff left {old['all_returned_pii'] - old['true_redacted']} returned PII "
        f"characters visible under v1, versus "
        f"{new['all_returned_pii'] - new['true_redacted']} under v2. "
        f"Keeping every returned span would also hide "
        f"{old['all_returned_non_pii']} innocent characters under v1 and "
        f"{new['all_returned_non_pii']} under v2. "
        "This is a saved-result diagnostic, not a recommendation to lower the cutoff.",
        "",
        "Policy wording changes the meaning of a field answer and its score. "
        "The shared 0.5 cutoff was fixed for this experiment; the scores are not calibrated "
        "across methods or policy versions. Any new cutoff needs separate calibration data.",
        "",
        'V2 remains available through `Policy.default(version="v2")`. '
        "V1 remains the shared default because v2 did not improve both methods "
        "at the existing cutoff.",
    ]
    lines += [
        "",
        "Clairic cost is an estimate from input tokens; Jev cost is provider-reported. "
        "Longer instructions increase tokens per request. Policy wording is not a free change.",
        "",
        "| Method / policy | PII characters sent, counting repeats |",
        "|---|---:|",
    ]
    for key, row in fresh["conditions"].items():
        lines.append(f"| {key} | {row['gold_characters_transmitted']} |")
    lines += [
        "",
        "## Limits and reproducibility",
        "",
        "These are small authored sets, not external benchmarks. The new set was authored "
        "after the policy, but by the same project and with the same labeling rules. "
        "Each condition ran once. Do not use these results to tune v2 again or claim "
        "generalization to TAB or PII-Masking-300k. Their annotation rules still need review.",
        "",
        f"Total usage across both parts: {usage['attempts']} requests, "
        f"${usage['observed_usd']:.6f} reported/estimated cost. Limits were 1,200 requests "
        "and $0.04, checked after responses. No retries were made.",
        "",
        "The first response was saved before a local serialization error. It was recovered "
        "from that saved response without another model call. Its client latency is unknown. "
        "The manifest records the original run revision and the save-fix revision; policies, "
        "data, detector code, and backend code did not change during the run.",
        "",
        "[Study plan](../policy-v2-study.md) · [Policy scope](../default-policy.md) · "
        "[Summary data](policy-v2.json) · [Manifest](../../configs/runs/policy-v2.json)",
        "",
        "Raw requests and responses remain in ignored `results/policy-v2-study/raw/`.",
        "",
    ]
    (target / "policy-v2.md").write_text("\n".join(lines))


if __name__ == "__main__":
    main()
