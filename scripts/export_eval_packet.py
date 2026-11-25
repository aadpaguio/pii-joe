#!/usr/bin/env python3
"""Export a text-free teammate analysis packet from a compare.py JSON output.

Writes five files into the target directory:
  - summary.md           Navigation guide and readable Markdown tables
  - summary.csv          Aggregated metrics (overall, per-slice, per-category, per-author)
  - raw_per_doc.csv      One row per (tool, document)
  - threshold_curve.csv  Micro-aggregated recall and over-redaction across 0.0..1.0
  - metrics.json         Full text-free JSON payload
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any


def _ratio(num: int | float, den: int | float) -> float | None:
    return num / den if den else None


def _fmt_pct(val: float | None, digits: int = 3) -> str:
    return "n/a" if val is None else f"{val:.{digits}f}"


def _fmt_usd(val: float | None) -> str:
    return "n/a" if val is None else f"${val:.5f}"


def _aggregate_docs(
    tool: str,
    recs: list[dict[str, Any]],
    budget_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ok = [r for r in recs if r.get("ok")]
    fails = len(recs) - len(ok)
    gold = sum(int(r["counts"]["gold"]) for r in ok)
    tp = sum(int(r["counts"]["true_redacted"]) for r in ok)
    non = sum(int(r["counts"]["non_pii"]) for r in ok)
    fp = sum(int(r["counts"]["excess_redacted"]) for r in ok)
    lat = sum(float(r["latency_seconds"]) for r in ok) / len(ok) if ok else None

    per_doc_costs = [float(r["cost_usd"]) for r in ok if isinstance(r.get("cost_usd"), int | float)]
    if per_doc_costs:
        total_cost: float | None = sum(per_doc_costs)
    elif budget_info is not None and isinstance(budget_info.get("observed_usd"), int | float):
        total_cost = float(budget_info["observed_usd"])
    else:
        total_cost = 0.0 if tool == "presidio" else None

    doc_eqs = [
        float(r["exposure"]["document_equivalents"])
        for r in ok
        if r.get("exposure") and r["exposure"].get("document_equivalents") is not None
    ]
    mean_exp = sum(doc_eqs) / len(doc_eqs) if doc_eqs else 0.0
    total_calls = sum(int(r.get("calls", 0)) for r in ok)

    return {
        "tool": tool,
        "docs_ok": len(ok),
        "docs_failed": fails,
        "gold_chars": gold,
        "true_redacted": tp,
        "non_pii_chars": non,
        "excess_redacted": fp,
        "char_recall": _ratio(tp, gold),
        "over_redaction": _ratio(fp, non),
        "avg_latency_s": lat,
        "total_calls": total_calls,
        "total_cost_usd": total_cost,
        "mean_exposure_doc_eq": mean_exp,
    }


def export_packet(payload: dict[str, Any], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    records: dict[str, dict[str, dict[str, Any]]] = payload["records"]
    budgets: dict[str, dict[str, Any]] = payload.get("budgets", {})
    tools = list(records.keys())
    slices = [s for s in payload.get("slices", []) if s]

    # Collect unique author models and categories across all records.
    authors: list[str] = []
    categories: set[str] = set()
    for tool_recs in records.values():
        for rec in tool_recs.values():
            author = rec.get("author_model")
            if author and author not in authors:
                authors.append(author)
            for cat in rec.get("by_category", {}):
                categories.add(cat)
    sorted_cats = sorted(categories)

    # 1. metrics.json
    (out_dir / "metrics.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    # 2. raw_per_doc.csv
    raw_fields = [
        "doc_id",
        "slice",
        "author_model",
        "tool",
        "ok",
        "text_length",
        "gold_chars",
        "true_redacted",
        "non_pii_chars",
        "excess_redacted",
        "char_recall",
        "over_redaction",
        "spans",
        "calls",
        "latency_s",
        "cost_usd",
        "exposure_doc_eq",
        "error_type",
        "error",
    ]
    with (out_dir / "raw_per_doc.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=raw_fields)
        writer.writeheader()
        for tool in tools:
            for doc_id, rec in records[tool].items():
                counts = rec.get("counts") or {}
                exp = rec.get("exposure") or {}
                writer.writerow(
                    {
                        "doc_id": doc_id,
                        "slice": rec.get("slice") or "",
                        "author_model": rec.get("author_model") or "",
                        "tool": tool,
                        "ok": rec.get("ok", False),
                        "text_length": rec.get("text_length", ""),
                        "gold_chars": counts.get("gold", ""),
                        "true_redacted": counts.get("true_redacted", ""),
                        "non_pii_chars": counts.get("non_pii", ""),
                        "excess_redacted": counts.get("excess_redacted", ""),
                        "char_recall": counts.get("character_recall", ""),
                        "over_redaction": counts.get("over_redaction", ""),
                        "spans": rec.get("spans", ""),
                        "calls": rec.get("calls", ""),
                        "latency_s": rec.get("latency_seconds", ""),
                        "cost_usd": rec.get("cost_usd", ""),
                        "exposure_doc_eq": exp.get("document_equivalents", ""),
                        "error_type": rec.get("error_type", ""),
                        "error": rec.get("error", ""),
                    }
                )

    # 3. summary.csv (overall, slice, category, author_model)
    summary_rows: list[dict[str, Any]] = []
    overall_by_tool: dict[str, dict[str, Any]] = {}
    for tool in tools:
        agg = _aggregate_docs(tool, list(records[tool].values()), budgets.get(tool))
        overall_by_tool[tool] = agg
        summary_rows.append({"group_type": "overall", "group_value": "all", **agg})

    for sl in slices:
        for tool in tools:
            sl_recs = [r for r in records[tool].values() if r.get("slice") == sl]
            agg = _aggregate_docs(tool, sl_recs)
            summary_rows.append({"group_type": "slice", "group_value": sl, **agg})

    for author in authors:
        for tool in tools:
            au_recs = [r for r in records[tool].values() if r.get("author_model") == author]
            agg = _aggregate_docs(tool, au_recs)
            summary_rows.append({"group_type": "author_model", "group_value": author, **agg})

    for cat in sorted_cats:
        for tool in tools:
            ok = [r for r in records[tool].values() if r.get("ok")]
            gold = sum(int(r.get("by_category", {}).get(cat, {}).get("gold", 0)) for r in ok)
            tp = sum(int(r.get("by_category", {}).get(cat, {}).get("true_redacted", 0)) for r in ok)
            summary_rows.append(
                {
                    "group_type": "category",
                    "group_value": cat,
                    "tool": tool,
                    "docs_ok": len(ok),
                    "docs_failed": len(records[tool]) - len(ok),
                    "gold_chars": gold,
                    "true_redacted": tp,
                    "non_pii_chars": "",
                    "excess_redacted": "",
                    "char_recall": _ratio(tp, gold),
                    "over_redaction": "",
                    "avg_latency_s": "",
                    "total_calls": "",
                    "total_cost_usd": "",
                    "mean_exposure_doc_eq": "",
                }
            )

    summary_fields = [
        "group_type",
        "group_value",
        "tool",
        "docs_ok",
        "docs_failed",
        "gold_chars",
        "true_redacted",
        "non_pii_chars",
        "excess_redacted",
        "char_recall",
        "over_redaction",
        "avg_latency_s",
        "total_calls",
        "total_cost_usd",
        "mean_exposure_doc_eq",
    ]
    with (out_dir / "summary.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=summary_fields)
        writer.writeheader()
        for row in summary_rows:
            writer.writerow(row)

    # 4. threshold_curve.csv
    grid = [f"{float(t):.1f}" for t in payload.get("threshold_grid", [])]
    with (out_dir / "threshold_curve.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "tool",
                "threshold",
                "docs_ok",
                "gold_chars",
                "true_redacted",
                "non_pii_chars",
                "excess_redacted",
                "char_recall",
                "over_redaction",
            ],
        )
        writer.writeheader()
        for tool in tools:
            ok = [r for r in records[tool].values() if r.get("ok") and r.get("threshold_counts")]
            for thr in grid:
                gold = sum(int(r["threshold_counts"][thr]["gold"]) for r in ok)
                tp = sum(int(r["threshold_counts"][thr]["true_redacted"]) for r in ok)
                non = sum(int(r["threshold_counts"][thr]["non_pii"]) for r in ok)
                fp = sum(int(r["threshold_counts"][thr]["excess_redacted"]) for r in ok)
                writer.writerow(
                    {
                        "tool": tool,
                        "threshold": thr,
                        "docs_ok": len(ok),
                        "gold_chars": gold,
                        "true_redacted": tp,
                        "non_pii_chars": non,
                        "excess_redacted": fp,
                        "char_recall": _ratio(tp, gold),
                        "over_redaction": _ratio(fp, non),
                    }
                )

    # 5. summary.md
    slice_notes = {
        "public_vs_private": (
            "Mixes public entities (company HQ, public figures, public URLs) "
            "with private customer PII, plus pure-public negatives."
        ),
        "prompt_injection_and_format": (
            "Prompt injections, literal placeholder tags, JSON/YAML/code blocks, "
            "HTML, Markdown tables, and accented Unicode."
        ),
        "long_sparse_needle": (
            "Long documents (1.8k to 5k+ chars) with zero to two small PII items, "
            "including docs crossing the 4,000-char window limit."
        ),
        "fragmented_and_multiline": (
            "Multi-part addresses, newline-separated forms, and labels split "
            "across separate lines or sentences."
        ),
        "dense_multicategory": (
            "Several PII types packed tightly together in short lines, CSV rows, "
            "and compact records."
        ),
        "boundaries_and_repetition": (
            "Trailing punctuation, repeated values, near-duplicate words "
            "(like Ann vs. Annual), and common-word names (May, Rose)."
        ),
    }

    lines: list[str] = [
        "# Evaluation results packet",
        "",
        "This folder has everything needed to inspect and plot our PII detection comparison. "
        "None of the files contain raw PII text.",
        "",
        "## Quick overview",
        "",
        f"- **Dataset:** `{payload.get('sample_path')}` ({payload.get('doc_count')} documents)",
        f"- **Policy:** `{payload.get('policy_mode')}` (plain-language rules for 8 PII categories)",
        f"- **Cutoff:** `{payload.get('threshold')}` "
        "(spans scored 0.5 or higher are redacted; see `threshold_curve.csv` for other cutoffs)",
        f"- **Documents where every tool succeeded:** "
        f"{len(payload.get('paired_ids', []))}/{payload.get('doc_count')}",
        "",
        "## How to read the numbers",
        "",
        "- **Char recall** (higher is better): share of true PII characters that were hidden.",
        "- **Over-redaction** (lower is better): share of safe, non-PII characters hidden by "
        "mistake.",
        "- **Failures** (lower is better): documents where the tool crashed or returned invalid "
        "output.",
        "- **Exposure** (lower is better): how many times the document's text was sent to an "
        "external server (`0.00x` means local only, `1.00x` means sent once, `4.00x` means "
        "multiple pieces were sent during bisection).",
        "",
        "## What each tool is",
        "",
        "- `choice:jev` and `choice:clef`: S1M decision models running bisection in `pii-joe` "
        "(narrowing sentences down to 3-word chunks).",
        "- `extract:liquid`, `extract:liquid-ultra`, `extract:pplx`, `extract:pplx-flash`: "
        "S1M extraction models that find exact PII positions in a single pass.",
        "- `llm`: `meta/muse-ember`, a prompted general-purpose LLM asked to rewrite the "
        "document with placeholders.",
        "- `presidio`: Microsoft Presidio (spaCy `en_core_web_lg`), running locally on this "
        "machine for free.",
        "",
        "## Files in this folder",
        "",
        "| File | Use it for |",
        "| --- | --- |",
        "| `summary.md` | Start here. Plain-English guide and headline tables. |",
        "| `summary.csv` | Making bar charts or tables by overall, slice, category, or author. |",
        "| `raw_per_doc.csv` | Digging into individual documents (one row per tool and doc). |",
        "| `threshold_curve.csv` | Plotting Recall vs. Over-redaction across cutoffs 0.0 to 1.0. |",
        "| `metrics.json` | Full structured data if you want to script your own analysis. |",
        "",
        "## Overall results (finished documents)",
        "",
        (
            "| Tool | Finished | Failures | Char recall | Over-redaction | "
            "Avg latency | Total cost | Exposure |"
        ),
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for tool in tools:
        a = overall_by_tool[tool]
        lat_s = "n/a" if a["avg_latency_s"] is None else f"{a['avg_latency_s']:.2f}s"
        lines.append(
            f"| `{tool}` | {a['docs_ok']}/{a['docs_ok'] + a['docs_failed']} | {a['docs_failed']} | "
            f"{_fmt_pct(a['char_recall'])} | {_fmt_pct(a['over_redaction'], 4)} | "
            f"{lat_s} | {_fmt_usd(a['total_cost_usd'])} | {a['mean_exposure_doc_eq']:.2f}x |"
        )

    if slices:
        lines.extend(
            [
                "",
                "## Results by test slice (recall / over-redaction)",
                "",
                "Each slice tests a different strength or weakness:",
                "",
            ]
        )
        for sl in slices:
            if sl in slice_notes:
                lines.append(f"- `{sl}`: {slice_notes[sl]}")
        lines.append("")
        header = "| Slice | " + " | ".join(f"`{t}`" for t in tools) + " |"
        sep = "| --- | " + " | ".join("---:" for _ in tools) + " |"
        lines.extend([header, sep])
        for sl in slices:
            cells = []
            for tool in tools:
                sl_recs = [r for r in records[tool].values() if r.get("slice") == sl]
                a = _aggregate_docs(tool, sl_recs)
                fail_note = f" ({a['docs_failed']} fail)" if a["docs_failed"] else ""
                cells.append(
                    f"{_fmt_pct(a['char_recall'])} / {_fmt_pct(a['over_redaction'], 3)}{fail_note}"
                )
            lines.append(f"| `{sl}` | " + " | ".join(cells) + " |")

    if sorted_cats:
        lines.extend(
            [
                "",
                "## Recall by PII category",
                "",
                "Shows which kinds of PII each tool catches or misses.",
                "",
            ]
        )
        header = "| Category | " + " | ".join(f"`{t}`" for t in tools) + " |"
        sep = "| --- | " + " | ".join("---:" for _ in tools) + " |"
        lines.extend([header, sep])
        for cat in sorted_cats:
            cells = []
            for tool in tools:
                ok = [r for r in records[tool].values() if r.get("ok")]
                gold = sum(int(r.get("by_category", {}).get(cat, {}).get("gold", 0)) for r in ok)
                tp = sum(
                    int(r.get("by_category", {}).get(cat, {}).get("true_redacted", 0)) for r in ok
                )
                cells.append(_fmt_pct(_ratio(tp, gold)))
            lines.append(f"| `{cat}` | " + " | ".join(cells) + " |")

    if authors:
        lines.extend(
            [
                "",
                "## Bias check by author model (recall / over-redaction)",
                "",
                "Three different models wrote 36 examples each so the test set is not tilted "
                "toward one writing style.",
                "",
            ]
        )
        header = "| Written by | " + " | ".join(f"`{t}`" for t in tools) + " |"
        sep = "| --- | " + " | ".join("---:" for _ in tools) + " |"
        lines.extend([header, sep])
        for author in authors:
            cells = []
            for tool in tools:
                au_recs = [r for r in records[tool].values() if r.get("author_model") == author]
                a = _aggregate_docs(tool, au_recs)
                cells.append(f"{_fmt_pct(a['char_recall'])} / {_fmt_pct(a['over_redaction'], 3)}")
            lines.append(f"| `{author}` | " + " | ".join(cells) + " |")

    failures = [
        (tool, doc_id, rec.get("slice") or "", rec.get("error_type", ""), rec.get("error", ""))
        for tool in tools
        for doc_id, rec in records[tool].items()
        if not rec.get("ok")
    ]
    lines.extend(["", "## Failures", ""])
    if not failures:
        lines.append("Zero failures across all tools and documents.")
    else:
        lines.append(
            "Documents where a tool crashed or returned output our strict checker rejected:"
        )
        lines.append("")
        lines.extend(["| Tool | Document | Slice | Error |", "| --- | --- | --- | --- |"])
        for tool, doc_id, sl, etype, emsg in failures:
            safe_msg = emsg.replace("|", "\\|").replace("\n", " ")[:120]
            lines.append(f"| `{tool}` | `{doc_id}` | `{sl}` | `{etype}`: {safe_msg} |")

    (out_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_json", help="Path to compare.py --out JSON file")
    parser.add_argument("packet_dir", help="Output directory for the teammate analysis packet")
    args = parser.parse_args()
    payload = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
    export_packet(payload, Path(args.packet_dir))
    print(f"Exported analysis packet to {args.packet_dir}")


if __name__ == "__main__":
    main()
