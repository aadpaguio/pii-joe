#!/usr/bin/env python3
"""Validate fixture files without importing pii_joe or third-party packages."""

import json
from pathlib import Path

from generate_synthetic_probes import build

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
CATEGORIES = {
    "person_name",
    "email",
    "phone",
    "postal_address",
    "account_id",
    "date_of_birth",
    "ip_address",
}


def validate():
    seen = set()
    total_spans = 0
    for filename, expected, split, count in zip(
        ("synthetic-probes.jsonl", "synthetic-hard-cases.jsonl"),
        build(),
        ("probe", "reserved-hard"),
        (30, 5),
        strict=False,
    ):
        rows = [
            json.loads(line)
            for line in (FIXTURES / filename).read_text(encoding="utf-8").splitlines()
        ]
        if len(rows) != count or rows != expected:
            raise ValueError(f"{filename}: count or authored content differs; regenerate fixtures")
        for row in rows:
            identifier, text = row["id"], row["text"]
            if identifier in seen or row["split"] != split:
                raise ValueError(f"{identifier}: duplicate ID or incorrect split")
            seen.add(identifier)
            previous_end = 0
            for span in row["gold_spans"]:
                start, end = span["start"], span["end"]
                if type(start) is not int or type(end) is not int:
                    raise ValueError(f"{identifier}: offsets must be integers")
                if not 0 <= start < end <= len(text) or start < previous_end:
                    raise ValueError(f"{identifier}: invalid, unordered, or overlapping span")
                if span["category"] not in CATEGORIES or text[start:end] != span["value"]:
                    raise ValueError(f"{identifier}: category or gold slice mismatch")
                previous_end = end
                total_spans += 1
            if "negative" in row["tags"] and row["gold_spans"]:
                raise ValueError(f"{identifier}: negative document has annotations")
    print(f"Validated 30 probe documents and 5 reserved hard cases ({total_spans} gold spans).")


if __name__ == "__main__":
    validate()
