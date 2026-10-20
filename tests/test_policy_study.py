"""Validate frozen data and exact reconstruction of category inputs."""

import importlib.util
import json
from pathlib import Path

from pii_joe import Policy
from pii_joe.evaluation import load_synthetic

ROOT = Path(__file__).resolve().parents[1]


def load_script(name, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_validation_is_reproducible_separate_and_does_not_copy_policy_examples(monkeypatch):
    generator = load_script("generate_policy_validation", monkeypatch)
    stored = [
        json.loads(line)
        for line in (ROOT / "tests/fixtures/policy-validation.jsonl").read_text().splitlines()
    ]
    assert stored == generator.build()
    assert len(stored) == 20
    descriptions = " ".join(c.description for c in Policy.default(version="v2").categories)
    old_rows = [
        json.loads(line)
        for line in (ROOT / "tests/fixtures/synthetic-probes.jsonl").read_text().splitlines()
    ]
    assert not {r["text"] for r in stored} & {r["text"] for r in old_rows}
    assert not {r["id"] for r in stored} & {r["id"] for r in old_rows}
    for row in old_rows + stored:
        for span in row["gold_spans"]:
            assert span["value"] not in descriptions
            assert row["text"][span["start"] : span["end"]] == span["value"]
    docs, _ = load_synthetic(
        ROOT / "tests/fixtures/policy-validation.jsonl", ROOT / "configs/synthetic-mapping.json"
    )
    assert len(docs) == 20
    assert sum(not doc.gold_spans for doc in docs) == 6


def test_category_inputs_restore_protected_text_without_gold_in_prompt(monkeypatch):
    probe = load_script("probe_jev_batching", monkeypatch)
    from pii_joe.evaluation.datasets import Document

    doc = Document("test", "Ann works with Bea.", ())
    case = {"context": [0, 19], "regions": [[15, 19]], "visible_intervals": [[3, 19]]}
    context, regions = probe.submitted_case(case, doc)
    assert context == "[PII] works with Bea."
    assert context[slice(*regions[0])] == "Bea."


def test_category_result_is_json_serializable_despite_frozen_probability_map(monkeypatch):
    from pii_joe import Cost
    from pii_joe.backends import DecisionResult

    study = load_script("study_policy_v2", monkeypatch)
    result = DecisionResult(
        model="test",
        choice="none",
        probabilities={"none": 1.0},
        cost=Cost(0.001, "USD", "measured"),
    )
    row = study.category_row(result, {"gold_categories": []})
    assert json.loads(json.dumps(row))["result"]["probabilities"] == {"none": 1.0}


def test_category_comparison_keeps_wrong_labels_separate_from_recovered_pii(monkeypatch):
    report = load_script("report_policy_v2", monkeypatch)

    def row(gold, choice):
        return {
            "gold_categories": gold,
            "result": {"choice": choice, "input_tokens": 10, "cost": {"amount": 0.001}},
        }

    result = report.compare_categories(
        [
            (row(["private_person"], "none"), row(["private_person"], "private_person")),
            (row(["private_address"], "none"), row(["private_address"], "account_number")),
            (row([], "none"), row([], "private_address")),
            (row([], "private_person"), row([], "none")),
        ]
    )
    assert result["pii_none_to_category"] == 2
    assert result["pii_none_to_correct_category"] == 1
    assert result["new_false_positives"] == 1
    assert result["removed_false_positives"] == 1
    assert result["versions"]["v2"]["pii_wrong_category"] == 1


def test_fresh_comparison_excludes_documents_missing_one_condition(monkeypatch):
    report = load_script("report_policy_v2", monkeypatch)
    rows = []
    for identifier in ("complete", "incomplete"):
        for version in ("v1", "v2"):
            for method in ("decision", "extraction"):
                if identifier == "incomplete" and version == "v2" and method == "extraction":
                    continue
                rows.append(
                    {
                        "identifier": identifier,
                        "version": version,
                        "method": method,
                        "status": "success",
                        "requests": [],
                        "curves": {
                            "0.50": {
                                "gold": 10,
                                "non_pii": 20,
                                "true_redacted": 8,
                                "excess_redacted": 2,
                            }
                        },
                        "exposure": {"gold_pii_characters_transmitted": 30},
                    }
                )
    for row in rows:
        row["curves"]["0.00"] = row["curves"]["0.50"]
    result = report.summarize_fresh(rows, ["complete", "incomplete"])
    assert result["paired_documents"] == 1
    assert result["missing_or_failed_documents"] == ["incomplete"]
    assert all(c["gold"] == 10 and c["recall"] == 0.8 for c in result["conditions"].values())
