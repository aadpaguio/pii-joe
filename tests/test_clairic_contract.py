"""Offline assertions about captured live evidence, not an invented provider schema."""

import json
from pathlib import Path

from pii_joe import Policy

FIXTURE = Path(__file__).parent / "fixtures/clairic/clairic-probe.json"


def test_captured_clairic_lists_offsets_and_score_provenance():
    artifact = json.loads(FIXTURE.read_text())
    assert artifact["attempts"] == 3
    assert artifact["retries"] == 0
    fields = {category.name for category in Policy.default().categories}
    pairs = 0
    list_lengths = set()
    tokens = 0
    for record in artifact["records"]:
        assert record["http_status"] == 200
        envelope = record["response"]
        assert envelope["success"] is True
        result = envelope["result"]
        assert result["truncated"] is False
        assert set(result["answers"]) == fields
        usage = result["usage"]
        assert usage["passes"] == 1
        assert usage["input_tokens"] == usage["state_tokens"] + usage["schema_tokens"]
        tokens += usage["input_tokens"]
        text = record["request"]["state"]
        for answer in result["answers"].values():
            assert answer["type"] == "list"
            assert "p_null" not in answer
            assert 0 <= answer["confidence"] <= 1
            assert len(answer["value"]) == len(answer["spans"])
            list_lengths.add(len(answer["value"]))
            for value, (start, end) in zip(answer["value"], answer["spans"], strict=True):
                assert 0 <= start < end <= len(text)
                assert text[start:end] == value
                pairs += 1
    assert pairs == 6
    assert {0, 1, 2} <= list_lengths
    assert tokens == 1698


def test_known_false_positive_is_preserved_not_filtered_from_fixture():
    artifact = json.loads(FIXTURE.read_text())
    negative = next(record for record in artifact["records"] if record["case"] == "negative")
    answer = negative["response"]["result"]["answers"]["private_person"]
    assert answer["value"] == ["kettle"]
    assert answer["confidence"] > 0.5
