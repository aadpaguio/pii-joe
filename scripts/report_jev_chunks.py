#!/usr/bin/env python3
"""Write the chunk study table and paper figure from saved cells. No model calls."""

import json
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from analyze_jev_misses import explain
from run_synthetic_pilot import write_json

from pii_joe.evaluation import load_synthetic

ROOT = Path(__file__).resolve().parents[1]


def main():
    source = ROOT / "results/jev-chunks-v1"
    summary = json.loads((source / "summary.json").read_text())
    if summary["paired_documents"] != 30:
        raise SystemExit("Report requires all 30 paired documents")
    target = ROOT / "docs/reports"
    write_json(
        ROOT / "configs/runs/jev-chunks-v1.json", json.loads((source / "manifest.json").read_text())
    )
    docs, _ = load_synthetic(
        ROOT / "tests/fixtures/synthetic-probes.jsonl", ROOT / "configs/synthetic-mapping.json"
    )
    details = {}
    for n in ("1", "2", "3"):
        details[n] = [
            explain(doc, json.loads((source / "cells" / f"{doc.id}-{n}.json").read_text()))
            for doc in docs
        ]
    for n, rows in details.items():
        by_category = Counter()
        for doc, row in zip(docs, rows, strict=True):
            for miss in row["misses"]:
                for gold in doc.gold_spans:
                    by_category[gold.category] += max(
                        0, min(miss["end"], gold.end) - max(miss["start"], gold.start)
                    )
        summary["sizes"][n]["missed_by_category"] = dict(by_category)
    write_json(target / "jev-chunks-v1.json", summary)
    write_json(target / "jev-chunks-v1-misses.json", details)
    sizes = summary["sizes"]
    lines = [
        "# Jev chunk size: measured results",
        "",
        "All three settings finished on the same 30 authored development documents. "
        "The five reserved hard cases were not used. Each setting ran once per document.",
        "",
        "Recall is the share of annotated PII characters hidden. Innocent text hidden "
        "is the share of non-PII characters hidden. Both use a redaction cutoff of 0.5. "
        "The denominators are 446 PII characters and 1,015 non-PII characters.",
        "",
        "| Words | PII hidden | Innocent text hidden | Requests | Input tokens | Cost |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for n, row in sizes.items():
        lines.append(
            f"| {n} | {row['recall']:.1%} ({row['true_redacted']}/446) | "
            f"{row['over_redaction']:.1%} ({row['excess_redacted']}/1,015) | "
            f"{row['requests']} | {row['input_tokens']:,} | ${row['cost_usd']:.6f} |"
        )
    baseline = sizes["3"]
    for n in ("1", "2"):
        row = sizes[n]
        lines += [
            "",
            f"Compared with three words, the {n}-word setting changed PII hidden by "
            f"{100 * (row['recall'] - baseline['recall']):+.1f} percentage points and "
            f"innocent text hidden by "
            f"{100 * (row['over_redaction'] - baseline['over_redaction']):+.1f} points. "
            f"It used {row['requests'] / baseline['requests']:.2f} times as many requests.",
        ]
    lines += [
        "",
        "## Why PII remained visible",
        "",
        "Each missed PII character appears in one column below. Spaces inside an annotated "
        "name or address count as PII under the existing metric.",
        "",
        "| Words | Stopped searching | Chose `none` | Below 0.5 cutoff | Trimmed spaces |",
        "|---|---:|---:|---:|---:|",
    ]
    for n, row in sizes.items():
        c = row["miss_causes"]
        lines.append(
            f"| {n} | {c.get('stopped_searching', 0)} | {c.get('chose_none', 0)} | "
            f"{c.get('below_redaction_cutoff', 0)} | {c.get('trimmed_boundary', 0)} |"
        )
    lines += [
        "",
        "Most extra misses under smaller chunks came from the category answer "
        "choosing `none`, not from stopping the search early. For example, the one-word "
        "run rejected every part of the document 010 address: `42`, `Lantern`, `Lane,`, "
        "`Exampleton,`, `MA`, and `00000`.",
        "",
        "| Words | Name characters missed | Address | Account number | Email |",
        "|---|---:|---:|---:|---:|",
    ]
    for n, row in sizes.items():
        c = row["missed_by_category"]
        lines.append(
            f"| {n} | {c.get('private_person', 0)} | "
            f"{c.get('private_address', 0)} | {c.get('account_number', 0)} | "
            f"{c.get('private_email', 0)} |"
        )
    lines += ["", "No phone or date characters were missed under any setting."]
    lines += [
        "",
        "## Requests and repeated exposure",
        "",
        "The dense-stop rule stayed enabled for every setting. It can classify a parent "
        "of up to eight words when both children score above 0.9. A leaf setting is "
        "therefore not a strict maximum output length.",
        "",
        "| Words | Spans above setting | Largest span (words) | PII sent, counting repeats |",
        "|---|---:|---:|---:|",
    ]
    for n, row in sizes.items():
        lines.append(
            f"| {n} | {row['spans_above_leaf_words']}/{row['emitted_spans']} | "
            f"{row['max_emitted_words']} words | {row['gold_characters_transmitted']} characters "
            f"({row['gold_characters_transmitted'] / 446:.2f}× the PII corpus) |"
        )
    lines += [
        "",
        "## Scope",
        "",
        "Only the leaf-size setting changed. Settings ran in a shuffled order within "
        "each document, using seed 593. Requests stayed separate; batching was not enabled. "
        "The returned model was `typesafe/jev-1.13-20260917`. "
        "Earlier redactions affect the context sent in later requests, so this comparison "
        "includes those effects too.",
        "",
        "This small development study has one run per setting. Jev can change its answer "
        "to the same request, so differences include model variation. These are character "
        "metrics, not entity-level recall. The default remains three words.",
        "",
        f"Actual usage: {summary['budget']['attempts']} requests and "
        f"${summary['budget']['observed_usd']:.6f}. The limits were 1,200 requests and "
        "$0.03, checked after responses. There were no retries.",
        "",
        "[Fixed study settings](../jev-chunk-study.md) · "
        "[Summary data](jev-chunks-v1.json) · "
        "[Misses and request evidence](jev-chunks-v1-misses.json) · "
        "[Run manifest](../../configs/runs/jev-chunks-v1.json)",
        "",
        "![Measured chunk-size trade-off](jev-chunks-v1.png)",
        "",
    ]
    (target / "jev-chunks-v1.md").write_text("\n".join(lines))
    fig, axes = plt.subplots(1, 2, figsize=(8, 3.5), layout="constrained")
    for ax, metric, title in zip(
        axes,
        ("recall", "over_redaction"),
        ("PII characters hidden", "Innocent characters hidden"),
        strict=True,
    ):
        for n, row in sizes.items():
            ax.scatter(row["requests"], 100 * row[metric], s=60)
            ax.annotate(
                f"{n} word" + ("s" if n != "1" else ""),
                (row["requests"], 100 * row[metric]),
                xytext=(5, 7),
                textcoords="offset points",
                fontsize=9,
            )
        ax.set(xlabel="Requests for 30 documents", ylabel="Percent", title=title)
        ax.grid(alpha=0.25)
        ax.margins(x=0.3, y=0.35)
    fig.suptitle("Jev chunk-size study · one run per setting · cutoff 0.5", fontsize=11)
    fig.savefig(target / "jev-chunks-v1.png", dpi=200)
    fig.savefig(target / "jev-chunks-v1.svg")
    plt.close(fig)


if __name__ == "__main__":
    main()
