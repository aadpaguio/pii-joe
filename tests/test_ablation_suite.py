"""Offline tests for the authored S1M ablation & stress-test suite."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUITE_PATH = ROOT / "tests" / "fixtures" / "ablation-suite.jsonl"
GENERATOR_PATH = ROOT / "scripts" / "generate_ablation_suite.py"
COMPARE_PATH = ROOT / "nemotron-comparison" / "compare.py"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_ablation_suite_matches_generator_and_invariants() -> None:
    gen = _load_module("generate_ablation_suite", GENERATOR_PATH)
    rows = [json.loads(line) for line in SUITE_PATH.read_text(encoding="utf-8").splitlines()]
    expected = gen.build()
    gen.validate(rows, expected)
    assert len(rows) == 108
    # Verify multiple documents cross ExtractionDetector's 4000-char default window seam.
    assert sum(len(row["text"]) > 4000 for row in rows) >= 3


def test_compare_loads_ablation_suite_and_self_checks(monkeypatch) -> None:
    # Ensure compare.py can be imported without real provider credentials.
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-offline")
    compare = _load_module("nemotron_compare", COMPARE_PATH)
    compare._self_check()

    all_rows = compare.load_rows(SUITE_PATH)
    assert len(all_rows) == 108

    slice_rows = compare.load_rows(SUITE_PATH, slice_filter="public_vs_private")
    assert len(slice_rows) == 18

    compare.set_policy("v1")
    docs = [compare.to_document(row) for row in all_rows]
    assert len(docs) == 108
    assert sum(len(doc.gold_spans) for doc in docs) == 290
    assert compare.PRESIDIO_MAP["URL"] == "private_url"

    # Restore default policy state for any subsequent callers.
    compare.set_policy("nemotron")
    assert compare.PRESIDIO_MAP["URL"] == "url"


def test_export_eval_packet_creates_all_files(tmp_path) -> None:
    exporter = _load_module("export_eval_packet", ROOT / "scripts" / "export_eval_packet.py")
    payload = {
        "sample_path": "tests/fixtures/ablation-suite.jsonl",
        "policy_mode": "v2",
        "threshold": 0.5,
        "thresholds": {},
        "threshold_grid": [0.0, 0.5, 1.0],
        "doc_count": 1,
        "paired_ids": ["ablation-001"],
        "slices": ["public_vs_private"],
        "budgets": {"choice:jev": {"observed_usd": 0.001, "attempts": 5, "stopped": None}},
        "records": {
            "choice:jev": {
                "ablation-001": {
                    "ok": True,
                    "slice": "public_vs_private",
                    "author_model": "gemini-4-neon",
                    "counts": {
                        "gold": 10,
                        "non_pii": 90,
                        "true_redacted": 9,
                        "excess_redacted": 2,
                        "character_recall": 0.9,
                        "over_redaction": 2 / 90,
                    },
                    "threshold_counts": {
                        "0.0": {
                            "gold": 10,
                            "non_pii": 90,
                            "true_redacted": 10,
                            "excess_redacted": 10,
                        },
                        "0.5": {
                            "gold": 10,
                            "non_pii": 90,
                            "true_redacted": 9,
                            "excess_redacted": 2,
                        },
                        "1.0": {
                            "gold": 10,
                            "non_pii": 90,
                            "true_redacted": 0,
                            "excess_redacted": 0,
                        },
                    },
                    "by_category": {"private_person": {"gold": 10, "true_redacted": 9}},
                    "exposure": {"document_equivalents": 2.5},
                    "cost_usd": 0.001,
                    "spans": 1,
                    "calls": 5,
                    "latency_seconds": 0.8,
                    "text_length": 100,
                }
            }
        },
    }
    exporter.export_packet(payload, tmp_path)
    for filename in (
        "summary.md",
        "summary.csv",
        "raw_per_doc.csv",
        "threshold_curve.csv",
        "metrics.json",
    ):
        assert (tmp_path / filename).is_file()
    summary_md = (tmp_path / "summary.md").read_text(encoding="utf-8")
    assert "choice:jev" in summary_md
    assert "gemini-4-neon" in summary_md
    assert "private_person" in summary_md
