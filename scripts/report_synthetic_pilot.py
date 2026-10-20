#!/usr/bin/env python3
"""Publish text-free authored pilot summary/manifest and a Markdown comparison."""

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def fmt(value, kind="number"):
    if value is None:
        return "N/A"
    if kind == "percent":
        return f"{value * 100:.2f}%"
    return f"{value:.3f}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="results/synthetic-pilot-v2")
    parser.add_argument("--name", default="synthetic-pilot-v2")
    parser.add_argument("--prior-run")
    parser.add_argument("--diagnostic")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9-]+", args.name):
        parser.error("Report name must use lowercase letters, numbers and hyphens")
    source = Path(args.input)
    summary = json.loads((source / "summary.json").read_text())
    manifest = json.loads((source / "manifest.json").read_text())
    if summary["fingerprint"] != manifest["fingerprint"]:
        raise SystemExit("Summary/manifest fingerprints disagree")
    reports = ROOT / "docs/reports"
    reports.mkdir(exist_ok=True)
    configs = ROOT / "configs/runs"
    configs.mkdir(exist_ok=True)
    prior = diagnostic = None
    if args.prior_run:
        prior_path = Path(args.prior_run)
        prior = json.loads((prior_path / "summary.json").read_text())
        prior_manifest = json.loads((prior_path / "manifest.json").read_text())
        (reports / "synthetic-pilot-initial-incomplete.json").write_text(
            json.dumps(prior, indent=2) + "\n"
        )
        (configs / "synthetic-pilot-initial-incomplete.json").write_text(
            json.dumps(prior_manifest, indent=2) + "\n"
        )
    if args.diagnostic:
        diagnostic = json.loads(Path(args.diagnostic).read_text())
        tokens = diagnostic["response"]["result"]["usage"]["input_tokens"]
        diagnostic = {"attempts": 1, "estimated_usd": tokens * 0.10 / 1_000_000}
    if prior is not None:
        summary["prior_execution_accounting"] = {
            "prior_fingerprint": prior["fingerprint"],
            "prior_attempts": prior["budget"]["attempts"],
            "prior_known_usd": prior["budget"]["observed_usd"],
            "prior_unknown_cost_attempts": sum(
                method["unknown_cost_attempts"] for method in prior["methods"].values()
            ),
            "diagnostic": diagnostic,
            "combined_attempts": prior["budget"]["attempts"]
            + summary["budget"]["attempts"]
            + (diagnostic["attempts"] if diagnostic else 0),
            "combined_known_usd": prior["budget"]["observed_usd"]
            + summary["budget"]["observed_usd"]
            + (diagnostic["estimated_usd"] if diagnostic else 0),
        }
    (reports / f"{args.name}.json").write_text(json.dumps(summary, indent=2) + "\n")
    (configs / f"{args.name}.json").write_text(json.dumps(manifest, indent=2) + "\n")
    lines = [
        "# Authored synthetic paired pilot",
        "",
        f"Run created: {manifest['created_at']}. Code: `{manifest['identity']['git_revision']}`.",
        "",
        f"{summary['paired_successful_documents']} paired successful documents out of "
        f"{summary['requested_documents']} requested; "
        f"{summary['completed_cells']} completed cells. "
        "Six default Categories were evaluated. Annotated IP address positions are unscorable. "
        "The five reserved hard cases were excluded.",
        "",
        "## Fixed threshold 0.5",
        "",
        "| Method | Character recall | Over-redaction | p50 / p95 seconds | Requests |",
        "| --- | --- | --- | --- | --- |",
    ]
    for method, data in summary["methods"].items():
        point = data["paired_curve"].get("0.50", {})
        lines.append(
            f"| {method} | {fmt(point.get('character_recall'), 'percent')} | "
            f"{fmt(point.get('over_redaction'), 'percent')} | "
            f"{fmt(data['paired_latency_p50_seconds'])} / "
            f"{fmt(data['paired_latency_p95_seconds'])} | "
            f"{data['attempted_requests']} |"
        )
    lines += [
        "",
        "Micro character counts use the common successful document intersection; "
        "failures and missing cells are listed below, not scored as clean negatives. "
        "Latency is one original uncached end-to-end observation per cell, including client "
        "setup/network; this pilot does not isolate cold/warm inference or establish a "
        "general latency benchmark.",
        "",
        "## Cost, exposure and failures",
        "",
        "| Method | Cost groups (USD) | Gold PII transmissions / equivalents | "
        "Original characters transmitted | Failures / missing |",
        "| --- | --- | --- | --- | --- |",
    ]
    for method, data in summary["methods"].items():
        costs = (
            ", ".join(
                f"{key}: {amount:.8f}" for key, amount in data["cost_groups_all_attempts"].items()
            )
            or "unknown"
        )
        lines.append(
            f"| {method} | {costs} | {data['paired_gold_pii_characters_transmitted']} / "
            f"{fmt(data['paired_gold_pii_equivalents'])} | "
            f"{data['paired_original_characters_transmitted']} | "
            f"{data['failures']} / {data['missing']} |"
        )
    lines += [
        "",
        f"Scorable gold: {summary['scorable_gold_characters']} characters; "
        f"excluded annotated positions: {summary['excluded_characters']} characters. "
        "Transmission counts include repeated visible source in context/windows and exclude "
        "synthetic markers. They do not multiply client exposure by provider-internal passes.",
        "",
        "Cost groups preserve OpenRouter's reported USD versus Clairic's dated "
        "$0.10/M input-token estimate. Free allowances/invoices are not reconciled. "
        "Any unknown-cost attempts are explicit in the JSON summary. "
        f"Observed budget proxy: USD {summary['budget']['observed_usd']:.8f}; "
        f"actual attempted requests: {summary['budget']['attempts']}. "
        f"Stop reason: {summary['stopped_reason'] or 'none'}.",
        "",
        "## Threshold curve",
        "",
        "| Threshold | Decision recall / over-redaction | Extraction recall / over-redaction |",
        "| --- | --- | --- |",
    ]
    for threshold in manifest["identity"]["thresholds"]:
        values = []
        for method in ("decision", "extraction"):
            point = summary["methods"][method]["paired_curve"].get(f"{threshold:.2f}", {})
            values.append(
                f"{fmt(point.get('character_recall'), 'percent')} / "
                f"{fmt(point.get('over_redaction'), 'percent')}"
            )
        lines.append(f"| {threshold:.1f} | {' | '.join(values)} |")
    lines += [
        "",
        "The threshold grid was fixed before execution; no calibration or threshold "
        "tuning was fitted here. Decision scores are winning Category probabilities on "
        "Enclosing regions; extraction scores are shared field confidence on Exact items. "
        "Their numeric thresholds are not equivalent calibrated correctness events.",
        "",
        "This is a small authored development pilot, not a held-out accuracy estimate. "
        "It excludes unsupported Categories and cannot establish generalization, fairness, "
        "adversarial robustness, or sparse-case scaling. Gold labels are never sent to the "
        "models. Both methods use the same text, six-Category Policy, propagation setting, "
        "and shared redaction rules. Missing/unsupported annotations are not silently scored "
        "as non-PII. No confidence intervals or model-ranking significance claims are made.",
        "",
        "## Reproduction",
        "",
        "See [evaluation instructions](../evaluation.md). The "
        f"[manifest](../../configs/runs/{args.name}.json) pins code, fixtures, mapping, "
        "Policy, prompt sources, lockfile and settings. The "
        f"[JSON summary]({args.name}.json) retains full micro counts and exposure. "
        "Per-document text-free span/request ledgers remain in ignored local results. "
        "Re-running live calls incurs new costs and may produce different outputs because "
        "hosted deployments are mutable. Resume/replay uses stored accuracy and original "
        "latency records, not fresh latency measurements.",
        "",
    ]
    if prior is not None:
        accounting = summary["prior_execution_accounting"]
        lines += [
            "## Prior stopped run and diagnostic",
            "",
            "The first run stopped on the older parser's repeated-value contract rejection. "
            "Its [summary](synthetic-pilot-initial-incomplete.json) and "
            "[manifest](../../configs/runs/synthetic-pilot-initial-incomplete.json) "
            "remain separate. "
            "The diagnostic is preserved as a synthetic regression fixture and was not substituted "
            "into the failed evaluation cell.",
            "",
            f"Across prior run, diagnostic and corrected run: **{accounting['combined_attempts']} "
            f"attempts**, **USD {accounting['combined_known_usd']:.9f} in known reported/estimated "
            f"usage**, plus {accounting['prior_unknown_cost_attempts']} "
            "earlier unknown-cost attempt. "
            "Results above use only the corrected run. Cached replay added no calls.",
            "",
        ]
    (reports / f"{args.name}.md").write_text("\n".join(lines))
    print(
        "Published summary, manifest and Markdown report; no original text or credentials exported"
    )


if __name__ == "__main__":
    main()
