import json
from pathlib import Path

import pytest

from pii_joe import Detection, RequestRecord, ScoreProvenance, Span
from pii_joe.evaluation import Document, GoldSpan, character_counts, exposure, load_synthetic
from pii_joe.evaluation.metrics import intersection_size

ROOT = Path(__file__).resolve().parents[1]


def span(a, b, p=0.5):
    return Span(a, b, "person", p, "exact", ScoreProvenance("synthetic", "item correctness", p))


def test_hand_computed_unions_overlap_threshold_equality_and_exclusions():
    document = Document("test", "0123456789", (GoldSpan(1, 4, "person"),), ((8, 10),))
    detection = Detection(document.text, (span(0, 3), span(2, 5), span(8, 10), span(6, 7, 0.49)))
    counts = character_counts(document, detection, 0.5)
    assert counts.gold == 3
    assert counts.non_pii == 5
    assert counts.true_redacted == 3
    assert counts.excess_redacted == 2
    assert counts.metrics()["character_recall"] == 1
    assert counts.metrics()["over_redaction"] == 0.4


def test_undefined_ratios_remain_none_and_negative_examples_are_not_dropped():
    empty = character_counts(Document("empty", "", ()), Detection(""), 0.5).metrics()
    assert empty["character_recall"] is None and empty["over_redaction"] is None
    negative = character_counts(
        Document("negative", "clean", ()), Detection("clean", (span(0, 2),)), 0.5
    ).metrics()
    assert negative["character_recall"] is None
    assert negative["over_redaction"] == 0.4


def test_repeated_exposure_uses_actual_visible_source_and_excludes_not_sent_and_local():
    document = Document("test", "Ada xxx", (GoldSpan(0, 3, "person"),))
    record = RequestRecord(0, "presence", (0, 7), (0, 7), ((0, 7),), 7, True)
    protected = RequestRecord(1, "category", (4, 7), (0, 7), ((3, 7),), 9, True)
    local = RequestRecord(2, "category", (0, 7), (0, 7), ((0, 7),), 7, False)
    unsent = RequestRecord(3, "category", (0, 7), (0, 7), ((0, 7),), 7, True, status="not_sent")
    counts = exposure(document, (record, protected, local, unsent))
    assert counts["offsite_requests"] == 2
    assert counts["original_characters_transmitted"] == 11
    assert counts["gold_pii_characters_transmitted"] == 3
    assert counts["gold_pii_equivalents"] == 1
    assert intersection_size(((0, 3), (2, 5)), ((1, 4),)) == 3


def test_pilot_mapping_and_reserved_split_isolation():
    documents, policy = load_synthetic(
        ROOT / "tests/fixtures/synthetic-probes.jsonl", ROOT / "configs/synthetic-mapping.json"
    )
    assert len(documents) == 30
    assert len(policy.categories) == 6
    assert any(document.excluded for document in documents)
    assert all(
        span.category in {c.name for c in policy.categories}
        for document in documents
        for span in document.gold_spans
    )
    with pytest.raises(ValueError, match="reserved"):
        load_synthetic(
            ROOT / "tests/fixtures/synthetic-hard-cases.jsonl",
            ROOT / "configs/synthetic-mapping.json",
        )


def test_unknown_mapping_and_invalid_gold_fail(tmp_path):
    mapping = tmp_path / "mapping.json"
    mapping.write_text(json.dumps({"mapping": {"person": "invented"}}))
    with pytest.raises(ValueError, match="mapping"):
        load_synthetic(ROOT / "tests/fixtures/synthetic-probes.jsonl", mapping)
    with pytest.raises(ValueError, match="identical"):
        character_counts(Document("test", "Ada", ()), Detection("Bea"), 0.5)


def test_budget_is_shared_and_stops_before_extra_calls():
    from pii_joe import Cost
    from pii_joe.backends import BackendError
    from pii_joe.evaluation.run import Budget

    budget = Budget(max_calls=1)
    budget.reserve()
    budget.observe(Cost(0.001, "USD", "estimated"))
    with pytest.raises(BackendError) as error:
        budget.reserve()
    assert not error.value.request_started
    assert budget.attempts == 1
    unknown = Budget()
    unknown.reserve()
    unknown.observe(Cost())
    with pytest.raises(BackendError):
        unknown.reserve()


def test_micro_aggregation_uses_same_paired_documents_and_retains_failures():
    from pii_joe.evaluation.run import summarize

    documents = (
        Document("a", "abcdef", (GoldSpan(0, 2, "person"),)),
        Document("b", "negative", ()),
    )
    rows = []
    for method in ("decision", "extraction"):
        rows.append(
            {
                "document_id": "a",
                "method": method,
                "status": "success",
                "requests": [],
                "latency_seconds": 1,
                "exposure": {
                    "original_characters_transmitted": 0,
                    "gold_pii_characters_transmitted": 0,
                    "offsite_requests": 0,
                },
                "curves": {
                    "0.50": {"gold": 2, "non_pii": 4, "true_redacted": 1, "excess_redacted": 2}
                },
            }
        )
    rows.append({"document_id": "b", "method": "decision", "status": "failed", "requests": []})
    summary = summarize(documents, rows)
    assert summary["paired_successful_documents"] == 1
    assert summary["methods"]["decision"]["failures"] == 1
    assert summary["methods"]["extraction"]["missing"] == 1
    assert summary["methods"]["decision"]["paired_curve"]["0.50"]["character_recall"] == 0.5


def test_pilot_resume_reuses_cells_without_backend_calls_and_rejects_changed_config(
    tmp_path,
    monkeypatch,
):
    import argparse
    import asyncio
    import importlib.util
    import shutil
    import subprocess

    from pii_joe import Cost
    from pii_joe.backends import BackendCapabilities, DecisionResult, ExtractionResult

    spec = importlib.util.spec_from_file_location(
        "synthetic_pilot", ROOT / "scripts/run_synthetic_pilot.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    task_root = tmp_path / "repo"
    task_root.mkdir()
    for relative in (
        "tests/fixtures/synthetic-probes.jsonl",
        "configs/synthetic-mapping.json",
        "src/pii_joe/backends/jev.py",
        "src/pii_joe/backends/clairic.py",
        "uv.lock",
    ):
        target = task_root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / relative, target)
    (task_root / ".gitignore").write_text("results/\n")
    for cmd in (
        ["git", "init", "-q"],
        ["git", "add", "."],
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.test",
            "commit",
            "-qm",
            "fixture",
        ],
    ):
        subprocess.run(cmd, cwd=task_root, check=True, capture_output=True)
    calls = []

    class Decision:
        capabilities = BackendCapabilities("fake", False, "synthetic")

        async def decide(self, context, start, end, policy, *, question):
            calls.append("decision")
            names = [category.name for category in policy.categories] + ["none"]
            return DecisionResult(
                "fake",
                p_yes=0.01,
                choice="none",
                probabilities={name: float(name == "none") for name in names},
                cost=Cost(0, "USD", "measured"),
            )

    class Extraction:
        capabilities = BackendCapabilities("fake", False, "synthetic")

        async def extract(self, text, policy):
            calls.append("extraction")
            return ExtractionResult("fake", cost=Cost(0, "USD", "estimated"))

    monkeypatch.setattr(module, "ROOT", task_root)
    monkeypatch.setattr(module, "OpenRouterDecisionBackend", lambda **kwargs: Decision())
    monkeypatch.setattr(module, "ClairicBackend", lambda **kwargs: Extraction())
    args = argparse.Namespace(
        output=str(task_root / "results/pilot"), limit=2, max_calls=10, stop_after_usd=0.01
    )
    asyncio.run(module.run(args))
    first_calls = len(calls)
    assert first_calls == 3  # Two sentence roots + one extraction; empty doc makes no calls.
    asyncio.run(module.run(args))
    assert len(calls) == first_calls
    summary = json.loads((Path(args.output) / "summary.json").read_text())
    assert summary["cached_cells"] == 4
    assert summary["paired_successful_documents"] == 2
    args.max_calls = 9
    with pytest.raises(SystemExit, match="manifest differs"):
        asyncio.run(module.run(args))
    assert len(calls) == first_calls
