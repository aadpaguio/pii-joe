import importlib.util
import json
from pathlib import Path

import pytest

from pii_joe import Policy

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "probe_jev_batching", ROOT / "scripts/probe_jev_batching.py"
)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


def test_batch_payload_changes_only_question_order_when_swapped():
    payload = probe.batch_payload("🙂 Ann Bea tail", [(2, 6), (6, 9)], Policy.default())
    swapped = probe.batch_payload("🙂 Ann Bea tail", [(2, 6), (6, 9)], Policy.default(), True)
    assert json.loads(payload["state"]) == {
        "before": "🙂 ",
        "r1": "Ann ",
        "r2": "Bea",
        "after": " tail",
    }
    assert list(payload["questions"]) == ["r1", "r2"]
    assert list(swapped["questions"]) == ["r2", "r1"]
    assert payload == swapped
    assert json.dumps(payload) != json.dumps(swapped)
    assert "only the r1 field" in payload["questions"]["r1"]["instructions"]
    assert "only the r2 field" in payload["questions"]["r2"]["instructions"]


def test_flip_definitions_match_pruning_and_strict_dense_stop():
    result = probe.compare([0.05, 0.5, 0.9], [0.049, 0.499, 0.90001])
    assert result["flips"] == {"0.05": 1, "0.5": 1, "0.9": 1}
    assert result["max_absolute_delta"] == pytest.approx(0.001)


def test_preselected_cases_are_only_development_data_and_match_registered_rule():
    plan = json.loads((ROOT / "configs/jev-batching-probe.json").read_text())
    assert plan["rule"] == probe.RULE
    assert len(plan["pairs"]) == 40
    assert plan["distinct_contexts"] == 24
    assert len(plan["leaves"]) == 6
    assert len(plan["limit_sentences"]) == 32
    documents, _ = probe._documents()
    by_id = {document.id: document for document in documents}
    for case in plan["pairs"]:
        assert case["document_id"] in by_id
        context, regions = probe.submitted_case(case, by_id[case["document_id"]])
        assert regions[0][1] == regions[1][0]
        assert all(context[a:b] for a, b in regions)


def _artifact(batch_probability=0.1, batch_cost=0.00002):
    records = []
    for index in range(40):
        for condition in ("A", "A_repeat", "B", "B_swap"):
            sides = [0, 1] if condition.startswith("A") else [None]
            for side in sides:
                answers = (
                    {"contains_pii": {"type": "noul", "noul": 0.1}}
                    if side is not None
                    else {key: {"type": "noul", "noul": batch_probability} for key in ("r1", "r2")}
                )
                records.append(
                    {
                        "case": f"pair-{index:02d}",
                        "condition": condition,
                        "side": side,
                        "valid": True,
                        "known_cost": 0.00002,
                        "request": {"questions": {key: {} for key in answers}},
                        "response": {
                            "model": "fixed",
                            "answers": answers,
                            "usage": {
                                "cost": 0.00002 if side is not None else batch_cost,
                                "input_tokens": 500,
                            },
                        },
                    }
                )
    return {"spec": {"pairs": [{}] * 40, "leaves": []}, "records": records, "reported_usd": 0.01}


def test_adoption_requires_savings_and_noise_gates_without_dropping_failures():
    assert probe.analyze(_artifact())["adopt_sibling_batching"]
    assert not probe.analyze(_artifact(batch_cost=0.00004))["adopt_sibling_batching"]
    assert not probe.analyze(_artifact(batch_probability=0.01))["adopt_sibling_batching"]
    artifact = _artifact()
    artifact["records"][0]["valid"] = False
    summary = probe.analyze(artifact)
    assert summary["complete_pairs"] == 39
    assert not summary["adopt_sibling_batching"]


def test_incomplete_probability_vector_is_not_a_valid_answer():
    payload = {"questions": {"r1": {"type": "noul"}, "r2": {"type": "noul"}}}
    body = {"model": "fixed", "answers": {"r1": {"type": "noul", "noul": 0.1}}}
    assert not probe.validate_response(body, payload)


def test_captured_batching_examples_preserve_repeat_bytes_and_swapped_order():
    import hashlib

    fixture = json.loads(
        (ROOT / "tests/fixtures/openrouter/jev-batching-examples.json").read_text()
    )
    records = fixture["records"]
    for record in records:
        assert record["valid"]
        assert probe.validate_response(record["response"], record["request"])
        encoded = json.dumps(
            record["request"], ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode()
        assert hashlib.sha256(encoded).hexdigest() == record["request_sha256"]
        assert list(record["request"]["questions"]) == record["question_order"]
    pair = [record for record in records if record["case"] == "pair-00"]
    for side in (0, 1):
        a = next(r for r in pair if r["condition"] == "A" and r["side"] == side)
        repeat = next(r for r in pair if r["condition"] == "A_repeat" and r["side"] == side)
        assert a["request_sha256"] == repeat["request_sha256"]
    batch = next(r for r in pair if r["condition"] == "B")
    swapped = next(r for r in pair if r["condition"] == "B_swap")
    assert batch["request"] == swapped["request"]
    assert batch["question_order"] == list(reversed(swapped["question_order"]))
