#!/usr/bin/env python3
"""Explain missed gold characters using saved Jev request traces. No model calls."""

import argparse
import json
from collections import Counter
from pathlib import Path

from pii_joe.evaluation import load_synthetic

ROOT = Path(__file__).resolve().parents[1]


def explain(document, row, threshold=0.5, prune=0.05):
    """Partition missed characters; retain the terminal request as evidence."""
    covered = set()
    for span in row["spans"]:
        if span["probability"] >= threshold:
            covered.update(range(span["start"], span["end"]))
    gold = {i for span in document.gold_spans for i in range(span.start, span.end)}
    misses = []
    for position in sorted(gold - covered):
        candidates = []
        for request in row["requests"]:
            start, end = request["region"]
            if request["status"] != "success" or not start <= position < end:
                continue
            cause = None
            if request["question"] == "category":
                if request["choice"] == "none":
                    cause = "chose_none"
                elif dict(request["probabilities"])[request["choice"]] < threshold:
                    cause = "below_redaction_cutoff"
                else:
                    cause = "trimmed_boundary"
            elif request["p_yes"] is not None and request["p_yes"] < prune:
                cause = "stopped_searching"
            if cause:
                candidates.append((end - start, request["ordinal"], cause, request))
        if not candidates:
            raise ValueError(f"Unexplained miss: {document.id}:{position}")
        _, _, cause, request = min(candidates)
        if cause == "trimmed_boundary" and not document.text[position].isspace():
            raise ValueError("Non-whitespace miss attributed to trimming")
        evidence = {
            key: request[key]
            for key in ("ordinal", "region", "question", "p_yes", "choice", "probabilities")
        }
        if misses and misses[-1]["end"] == position and misses[-1]["evidence"] == evidence:
            misses[-1]["end"] += 1
        else:
            misses.append(
                {"start": position, "end": position + 1, "cause": cause, "evidence": evidence}
            )
    counts = Counter()
    for miss in misses:
        counts[miss["cause"]] += miss["end"] - miss["start"]
    return {
        "document_id": document.id,
        "gold_characters": len(gold),
        "missed_characters": len(gold - covered),
        "causes": dict(counts),
        "misses": misses,
    }


def analyze(directory):
    documents, _ = load_synthetic(
        ROOT / "tests/fixtures/synthetic-probes.jsonl", ROOT / "configs/synthetic-mapping.json"
    )
    rows = []
    for doc in documents:
        row = json.loads((directory / "cells" / f"{doc.id}-decision.json").read_text())
        if row["status"] != "success":
            raise ValueError("Analysis requires successful cells")
        rows.append(explain(doc, row))
    counts = Counter()
    for row in rows:
        counts.update(row["causes"])
    return {
        "source": str(directory),
        "threshold": 0.5,
        "prune_threshold": 0.05,
        "gold_characters": sum(row["gold_characters"] for row in rows),
        "missed_characters": sum(row["missed_characters"] for row in rows),
        "causes": dict(counts),
        "documents": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = analyze(args.directory)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({key: value for key, value in result.items() if key != "documents"}))
