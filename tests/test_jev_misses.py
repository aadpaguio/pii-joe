"""Miss attribution must account for every uncovered gold character."""

import importlib.util
from pathlib import Path

import pytest

from pii_joe.evaluation.datasets import Document, GoldSpan

spec = importlib.util.spec_from_file_location(
    "analyze_jev_misses", Path(__file__).resolve().parents[1] / "scripts/analyze_jev_misses.py"
)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def request(ordinal, region, question, *, p_yes=None, choice=None, probabilities=()):
    return dict(
        ordinal=ordinal,
        region=region,
        question=question,
        status="success",
        p_yes=p_yes,
        choice=choice,
        probabilities=probabilities,
    )


def test_misses_partition_partial_entities_and_keep_terminal_evidence():
    doc = Document("test", "abcdefgh", (GoldSpan(0, 8, "private_person"),))
    row = {
        "spans": [
            {"start": 0, "end": 2, "probability": 0.8},
            {"start": 6, "end": 8, "probability": 0.4},
        ],
        "requests": [
            request(0, [0, 8], "presence", p_yes=0.9),
            request(1, [2, 4], "presence", p_yes=0.01),
            request(2, [4, 6], "category", choice="none", probabilities=[["none", 0.9]]),
            request(
                3,
                [6, 8],
                "category",
                choice="private_person",
                probabilities=[["private_person", 0.4], ["none", 0.3]],
            ),
        ],
    }
    result = module.explain(doc, row)
    assert result["missed_characters"] == 6
    assert result["causes"] == {
        "stopped_searching": 2,
        "chose_none": 2,
        "below_redaction_cutoff": 2,
    }
    assert [m["evidence"]["ordinal"] for m in result["misses"]] == [1, 2, 3]
    assert module.explain(doc, row, threshold=0.4)["missed_characters"] == 4


def test_whitespace_inside_gold_entity_is_reported_separately():
    doc = Document("test", "A B", (GoldSpan(0, 3, "private_person"),))
    row = {
        "spans": [
            {"start": 0, "end": 1, "probability": 0.9},
            {"start": 2, "end": 3, "probability": 0.9},
        ],
        "requests": [
            request(
                0,
                [0, 2],
                "category",
                choice="private_person",
                probabilities=[["private_person", 0.9]],
            )
        ],
    }
    assert module.explain(doc, row)["causes"] == {"trimmed_boundary": 1}
    row["spans"] = []
    with pytest.raises(ValueError, match="Non-whitespace"):
        module.explain(doc, row)


def test_missing_trace_is_an_error():
    doc = Document("test", "A", (GoldSpan(0, 1, "private_person"),))
    with pytest.raises(ValueError, match="Unexplained"):
        module.explain(doc, {"spans": [], "requests": []})
