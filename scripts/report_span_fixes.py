#!/usr/bin/env python3
"""Publish v3 and a zero-call, same-output v2 rescore isolating the span fixes."""

import hashlib
import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

from pii_joe import Detection, ScoreProvenance, Span, propagate
from pii_joe.detectors.decision import _trim
from pii_joe.evaluation import character_counts, load_synthetic
from pii_joe.evaluation.metrics import ratio

ROOT = Path(__file__).resolve().parents[1]


def spans_from(rows):
    return tuple(
        Span(**{**row, "provenance": ScoreProvenance(**row["provenance"])}) for row in rows
    )


def main():
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/report_synthetic_pilot.py"),
            "--input",
            str(ROOT / "results/synthetic-pilot-v3"),
            "--name",
            "synthetic-pilot-v3",
        ],
        check=True,
    )
    documents, _ = load_synthetic(
        ROOT / "tests/fixtures/synthetic-probes.jsonl", ROOT / "configs/synthetic-mapping.json"
    )
    baseline = json.loads((ROOT / "docs/reports/synthetic-pilot-v2.json").read_text())
    live = json.loads((ROOT / "docs/reports/synthetic-pilot-v3.json").read_text())
    replay = {
        "source_v2_fingerprint": baseline["fingerprint"],
        "live_v3_fingerprint": live["fingerprint"],
        "new_model_calls": 0,
        "methods": {},
    }
    for method in ("decision", "extraction"):
        original, corrected = {}, {}
        ledger_hash = hashlib.sha256()
        for document in documents:
            path = ROOT / "results/synthetic-pilot-v2/cells" / f"{document.id}-{method}.json"
            raw = path.read_bytes()
            ledger_hash.update(raw)
            row = json.loads(raw)
            before = Detection(document.text, spans_from(row["spans"]))
            if method == "decision":
                trimmed = []
                for span in before.spans:
                    region = _trim(document.text, (span.start, span.end))
                    if region:
                        trimmed.append(replace(span, start=region[0], end=region[1]))
                after = Detection(document.text, tuple(trimmed))
            else:
                direct = [
                    span for request in row["requests"] for span in request["extracted_spans"]
                ]
                after = propagate(Detection(document.text, spans_from(direct)))
            for index in range(11):
                key, threshold = f"{index / 10:.2f}", index / 10
                for target, detection in ((original, before), (corrected, after)):
                    counts = character_counts(document, detection, threshold)
                    if key not in target:
                        target[key] = {
                            field: 0
                            for field in ("gold", "non_pii", "true_redacted", "excess_redacted")
                        }
                    for field in target[key]:
                        target[key][field] += getattr(counts, field)
        for target in (original, corrected):
            for counts in target.values():
                counts["character_recall"] = ratio(counts["true_redacted"], counts["gold"])
                counts["over_redaction"] = ratio(counts["excess_redacted"], counts["non_pii"])
        assert original == baseline["methods"][method]["paired_curve"]
        replay["methods"][method] = {
            "original": original,
            "fixed_output_replay": corrected,
            "source_cell_sha256": ledger_hash.hexdigest(),
        }
    (ROOT / "docs/reports/synthetic-pilot-v3-v2-replay.json").write_text(
        json.dumps(replay, indent=2) + "\n"
    )
    lines = [
        "",
        "## Span corrections versus model changes",
        "",
        "V3 applies two implementation fixes: trim whitespace only from emitted Enclosing "
        "spans, and propagate Exact values only at word boundaries. The over-redaction "
        "improvement reflects these corrections, not an intentionally upgraded model. "
        "The returned Jev snapshot remains `typesafe/jev-1.13-20260917`; Clairic remains "
        "the mutable `clairic` identity.",
        "",
        "To isolate the deterministic output effect, rescore the **same stored v2 outputs** "
        "with the fixes, making zero model calls. This does not replay later request-context "
        "or scheduling changes, so differences between that counterfactual and live v3 may "
        "also reflect model noise and changed protection context.",
        "",
        "| Method | V2 recall / over-redaction | V2 outputs + fixes | Live V3 |",
        "| --- | --- | --- | --- |",
    ]
    for method in ("decision", "extraction"):
        points = [
            replay["methods"][method]["original"]["0.50"],
            replay["methods"][method]["fixed_output_replay"]["0.50"],
            live["methods"][method]["paired_curve"]["0.50"],
        ]
        formatted = [
            f"{point['character_recall']:.2%} / {point['over_redaction']:.2%}" for point in points
        ]
        lines.append(f"| {method} | {' | '.join(formatted)} |")
    lines += [
        "",
        "The v2 report and manifest are unchanged. "
        "[Same-output rescore counts](synthetic-pilot-v3-v2-replay.json) retain every threshold. "
        "Regenerate with `uv run --all-extras python scripts/report_span_fixes.py` "
        "when the ignored v2/v3 cell caches are available.",
        "",
    ]
    report = ROOT / "docs/reports/synthetic-pilot-v3.md"
    report.write_text(report.read_text() + "\n".join(lines))
    print("Published v3 with same-output correction analysis; v2 untouched")


if __name__ == "__main__":
    main()
