#!/usr/bin/env python3
"""Publish pre-registered batching results and a small authored response fixture."""

import hashlib
import json
from pathlib import Path

from probe_jev_batching import RULE, analyze, compare

ROOT = Path(__file__).resolve().parents[1]


def main():
    source = ROOT / "results/jev-batching-probe.json"
    artifact = json.loads(source.read_text())
    if artifact["spec"]["rule"] != RULE:
        raise SystemExit("Probe rule changed; do not silently reinterpret the experiment")
    summary = analyze(artifact)
    if summary != artifact["summary"]:
        raise SystemExit("Stored and recomputed analysis disagree")
    reports = ROOT / "docs/reports"
    (reports / "jev-batching-v1.json").write_text(json.dumps(summary, indent=2) + "\n")
    manifest = {
        key: artifact[key]
        for key in (
            "created_at",
            "git_revision",
            "spec_sha256",
            "retries",
            "max_requests",
            "stop_after_usd",
        )
    }
    manifest.update(
        endpoint=artifact["endpoint"],
        raw_artifact_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        returned_models=sorted(
            {record["response"]["model"] for record in artifact["records"] if record["valid"]}
        ),
    )
    (ROOT / "configs/runs/jev-batching-v1.json").write_text(json.dumps(manifest, indent=2) + "\n")
    examples = [
        record
        for record in artifact["records"]
        if record["case"] in ("pair-00", "leaf-0", "limit-1-0", "limit-32-0")
    ]
    fixture = ROOT / "tests/fixtures/openrouter/jev-batching-examples.json"
    fixture.write_text(
        json.dumps({**manifest, "records": examples}, indent=2, ensure_ascii=False) + "\n"
    )
    noise = summary["comparisons"]["noise"]
    lines = [
        "## Jev batching probe — pre-registered development experiment",
        "",
        f"Checked {artifact['created_at']} at code `{artifact['git_revision']}`. "
        "The [protocol](jev-batching-protocol.md) and selected regions were committed before "
        "any probe calls. Forty real v2 split events came from 24 distinct sentence contexts "
        "within the 30 development documents; reserved hard cases were excluded. "
        "Repeated contexts mean the 80 region observations are not independent documents.",
        "",
        f"Primary complete cases: **{summary['complete_pairs']}/40**. "
        f"Actual requests: **{summary['attempts']}**, zero retries. "
        f"Provider-reported USD: **{summary['reported_usd']:.8f}**; "
        f"unknown-cost attempts: {summary['unknown_cost_attempts']}. "
        "The observed-cost stop was USD 0.02.",
        "",
        "### Probability changes",
        "",
        "| Comparison | Regions | Mean absolute ΔP | Largest ΔP | Flips @0.05 | "
        "Flips @0.5 | Flips >0.9 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    names = {
        "noise": "A′ vs A: repeated-request noise",
        "batching": "B vs A: batching",
        "order": "B′ vs B: swapped question order",
    }
    for key, values in summary["comparisons"].items():
        lines.append(
            f"| {names[key]} | {values['n']} | {values['mean_absolute_delta']:.6f} | "
            f"{values['max_absolute_delta']:.6f} | {values['flips']['0.05']} | "
            f"{values['flips']['0.5']} | {values['flips']['0.9']} |"
        )
    lines += [
        "",
        "Equality survives pruning at 0.05 and thresholding at 0.5; dense stopping "
        "requires strictly above 0.9. These are observed flips, not a statistical "
        "equivalence or calibration guarantee.",
        "",
        "### Cost per answered question",
        "",
        "| Condition | Valid requests | Questions | Input tokens / question | USD / question |",
        "| --- | --- | --- | --- | --- |",
    ]
    for condition in ("A", "A_repeat", "B", "B_swap", "C_category", "C_both"):
        values = summary["conditions"].get(condition)
        if values and values["questions"]:
            lines.append(
                f"| {condition} | {values['valid_requests']} | {values['questions']} | "
                f"{values['input_tokens_per_question']:.2f} | "
                f"{values['usd_per_question']:.8f} |"
            )
    lines += [
        "",
        f"B vs A observed cost-per-question reduction: **{summary['cost_reduction']:.2%}**. "
        "The 30% gate was set before execution; fixed overhead was measured rather than assumed.",
        "",
        "### Decision",
        "",
        "| Pre-registered gate | Passed |",
        "| --- | --- |",
    ]
    for gate, passed in summary["gates"].items():
        lines.append(f"| {gate} | {'yes' if passed else 'no'} |")
    adopted = summary["adopt_sibling_batching"]
    lines += [
        "",
        "**Sibling batching passed the pre-registered gates.** Record ADR 0005 and "
        "implement the explicit backend/ledger change before a new evaluation uses it."
        if adopted
        else "**Do not adopt sibling batching.** Keep production requests separate. "
        "The pre-registered rule was not relaxed after seeing the results.",
        "",
    ]
    leaves = summary["combined_leaves"]
    if leaves:
        c_noise = compare(
            [leaf["presence_separate"] for leaf in leaves],
            [leaf["presence_repeat"] for leaf in leaves],
        )
        c_delta = compare(
            [leaf["presence_separate"] for leaf in leaves],
            [leaf["presence_both"] for leaf in leaves],
        )
        separate_cost = sum(leaf["separate_cost"] for leaf in leaves) / (2 * len(leaves))
        both_cost = sum(leaf["both_cost"] for leaf in leaves) / (2 * len(leaves))
        lines += [
            "### Combined-leaf exploratory condition C",
            "",
            f"{len(leaves)} preselected leaf regions: Category choice agreed in "
            f"**{sum(leaf['category_agrees'] for leaf in leaves)}/{len(leaves)}**. "
            f"Presence mean/max ΔP were {c_delta['mean_absolute_delta']:.6f}/"
            f"{c_delta['max_absolute_delta']:.6f}; prune flips were "
            f"{c_delta['flips']['0.05']} versus {c_noise['flips']['0.05']} repeat-noise flips. "
            f"Cost per question was USD {separate_cost:.8f} separate versus "
            f"{both_cost:.8f} combined (reduction {1 - both_cost / separate_cost:.2%}). "
            "A's existing presence request was reused for the separate baseline; C added "
            "one Category and one both request per leaf. This six-region condition is "
            "descriptive, not an independent adoption test; production leaf scoring is unchanged.",
            "",
        ]
    lines += [
        "### Question-count limits",
        "",
        "One fixed longer input was composed from the first 32 development sentence roots. "
        "Every count used that same full state and asked about its first N fields, twice. "
        "Complete requested answers determine validity; absent `truncated` metadata is "
        "reported as unreported, not a measured false flag.",
        "",
        "| Questions | Repeat | HTTP | Complete | Truncation flag | Input tokens | Seconds | USD |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    repeats = {}
    for limit in summary["limits"]:
        count = limit["questions"]
        repeats[count] = repeats.get(count, 0) + 1
        usage = limit["usage"] or {}
        lines.append(
            f"| {count} | {repeats[count]} | {limit['http_status']} | "
            f"{'yes' if limit['valid'] else 'no'} | "
            f"{limit['truncated'] if limit['truncated'] is not None else 'unreported'} | "
            f"{usage.get('input_tokens', 'unknown')} | {limit['latency_seconds']:.3f} | "
            f"{usage.get('cost', 'unknown')} |"
        )
    lines += [
        "",
        "API capacity on this one composed input does not establish answer equivalence "
        "or justify one-request-per-document scheduling. The primary sibling/noise gates "
        "still govern adoption. Limits and score behavior may change with provider/model versions.",
        "",
        "[Summary](reports/jev-batching-v1.json), "
        "[manifest](../configs/runs/jev-batching-v1.json), "
        "[authored fixtures](../tests/fixtures/openrouter/jev-batching-examples.json). "
        "Raw request/response bodies remain in ignored `results/jev-batching-probe.json`; "
        "authorization headers and credentials were not saved.",
        "",
    ]
    destination = ROOT / "docs/backend-probes.md"
    heading = "## Jev batching probe — pre-registered development experiment"
    existing = destination.read_text().split(heading)[0].rstrip()
    destination.write_text(existing + "\n\n" + "\n".join(lines))
    print(
        "Published batching evidence; adoption:",
        adopted,
        "noise prune flips:",
        noise["flips"]["0.05"],
    )


if __name__ == "__main__":
    main()
