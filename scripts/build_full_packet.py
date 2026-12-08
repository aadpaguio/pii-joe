#!/usr/bin/env python3
"""Bundle multiple compare.py JSON runs into one unified teammate evaluation packet."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

from export_eval_packet import _aggregate_docs, _fmt_pct, _fmt_usd, export_packet


def build_unified_packet(
    datasets: list[tuple[str, str, str, Path]],
    out_dir: Path,
) -> None:
    """Build a unified packet directory.

    ``datasets`` is a list of ``(slug, title, description, json_path)`` tuples.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    loaded: list[tuple[str, str, str, dict[str, Any]]] = []
    combined_rows: list[dict[str, Any]] = []
    summary_fields: list[str] = []

    for slug, title, desc, json_path in datasets:
        payload = json.loads(json_path.read_text(encoding="utf-8"))
        sub_dir = out_dir / slug
        export_packet(payload, sub_dir)
        loaded.append((slug, title, desc, payload))

        with (sub_dir / "summary.csv").open(newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            if not summary_fields and reader.fieldnames:
                summary_fields = ["dataset", *reader.fieldnames]
            for row in reader:
                combined_rows.append({"dataset": slug, **row})

    with (out_dir / "all_summary.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=summary_fields)
        writer.writeheader()
        for row in combined_rows:
            writer.writerow(row)

    total_docs = sum(int(p.get("doc_count", 0)) for _, _, _, p in loaded)
    lines: list[str] = [
        "# PII-Joe full evaluation packet",
        "",
        f"This packet contains all **{total_docs} evaluated documents** across our three "
        "evaluation datasets. None of the files contain raw PII text.",
        "",
        "## What is inside",
        "",
        "| Folder | Dataset | Docs | Policy | What it measures |",
        "| --- | --- | ---: | --- | --- |",
    ]
    for slug, title, desc, payload in loaded:
        lines.append(
            f"| [`{slug}/`]({slug}/summary.md) | {title} | {payload.get('doc_count')} | "
            f"`{payload.get('policy_mode')}` | {desc} |"
        )

    lines.extend(
        [
            "",
            "## Files at the top level",
            "",
            "| File | Use it for |",
            "| --- | --- |",
            "| `summary.md` | Start here. Plain-English guide and headline tables for all runs. |",
            "| `all_summary.csv` | One combined CSV across all datasets for quick charts. |",
            "| `<dataset>/summary.md` | Full breakdown (slices, categories, failures). |",
            "| `<dataset>/raw_per_doc.csv` | Every individual document row for debugging. |",
            "| `<dataset>/threshold_curve.csv` | Recall vs. over-redaction across 0.0 to 1.0. |",
            "",
            "## How to read the numbers",
            "",
            "- **Char recall** (higher is better): share of true PII characters that were hidden "
            "(`n/a` on pure no-PII datasets).",
            "- **Over-redaction** (lower is better): share of safe, non-PII characters hidden by "
            "mistake.",
            "- **Failures** (lower is better): documents where the tool crashed or returned "
            "invalid output.",
            "- **Exposure** (lower is better): how many times the document's text was sent to an "
            "external server (`0.00x` local only, `1.00x` sent once, `~4x` sent across bisection "
            "steps).",
            "",
            "## What each tool is",
            "",
            "- `choice:jev` and `choice:clef`: S1M decision models running bisection in `pii-joe` "
            "(narrowing sentences down to 3-word chunks).",
            "- `extract:liquid`, `extract:liquid-ultra`, `extract:pplx`, `extract:pplx-flash`: "
            "S1M extraction models that return exact PII positions in a single pass.",
            "- `llm`: `meta/muse-ember`, a prompted general-purpose LLM asked to rewrite the "
            "document with placeholders.",
            "- `presidio`: Microsoft Presidio (spaCy `en_core_web_lg`), running locally for free.",
            "",
            "Note: `cloudflare/clairic` was dropped from the main run after 5/36 failures on "
            "repeated values and higher cost. See [clairic-notes.md](../clairic-notes.md).",
        ]
    )

    for slug, title, desc, payload in loaded:
        records = payload["records"]
        budgets = payload.get("budgets", {})
        tools = list(records.keys())
        lines.extend(
            [
                "",
                (
                    f"## {title} ({payload.get('doc_count')} docs, "
                    f"policy `{payload.get('policy_mode')}`)"
                ),
                "",
                f"{desc} See [`{slug}/summary.md`]({slug}/summary.md) for full details.",
                "",
                (
                    "| Tool | Finished | Failures | Char recall | Over-redaction | "
                    "Avg latency | Total cost | Exposure |"
                ),
                "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for tool in tools:
            a = _aggregate_docs(tool, list(records[tool].values()), budgets.get(tool))
            lat_s = "n/a" if a["avg_latency_s"] is None else f"{a['avg_latency_s']:.2f}s"
            lines.append(
                f"| `{tool}` | {a['docs_ok']}/{a['docs_ok'] + a['docs_failed']} | "
                f"{a['docs_failed']} | {_fmt_pct(a['char_recall'])} | "
                f"{_fmt_pct(a['over_redaction'], 4)} | {lat_s} | "
                f"{_fmt_usd(a['total_cost_usd'])} | {a['mean_exposure_doc_eq']:.2f}x |"
            )

    (out_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nemotron", required=True, help="Path to Nemotron-PII JSON output")
    parser.add_argument("--lexsi", required=True, help="Path to Lexsi no-PII JSON output")
    parser.add_argument(
        "--challenge-set", required=True, help="Path to 108-doc challenge set JSON output"
    )
    parser.add_argument("--out-dir", required=True, help="Target unified packet directory")
    args = parser.parse_args()

    datasets = [
        (
            "nemotron",
            "Nemotron-PII (base benchmark)",
            "General recall and over-redaction across realistic multi-category PII documents.",
            Path(args.nemotron),
        ),
        (
            "lexsi-no-pii",
            "Lexsi no-PII (clean negatives)",
            "False-positive rate and over-redaction on documents with zero PII.",
            Path(args.lexsi),
        ),
        (
            "challenge-set-108",
            "Multi-model challenge set (6 slices)",
            "Targeted stress tests written by 3 models (Gemini, Sonnet, Terra) across 6 slices.",
            Path(args.challenge_set),
        ),
    ]
    build_unified_packet(datasets, Path(args.out_dir))
    print(f"Built unified evaluation packet in {args.out_dir}")


if __name__ == "__main__":
    main()
