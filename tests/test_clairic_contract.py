"""Offline assertions about captured live evidence, not an invented provider schema."""

import json
from pathlib import Path

from pii_joe import Policy

FIXTURE = Path(__file__).parent / "fixtures/clairic/clairic-probe.json"


def test_captured_clairic_lists_offsets_and_reported_cost():
    artifact = json.loads(FIXTURE.read_text())
    assert artifact["attempts"] == 4
    assert artifact["retries"] == 0
    fields = {category.name for category in Policy.default().categories}
    pairs = 0
    null_spans = []
    total = 0.0
    for record in artifact["records"]:
        assert record["http_status"] == 200
        result = record["response"]
        assert result["truncated"] is False
        assert set(result["answers"]) == fields
        usage = result["usage"]
        total += usage["cost"]
        text = record["request"]["state"]
        for name, answer in result["answers"].items():
            assert answer["type"] == "list"
            assert 0 <= answer["confidence"] <= 1
            assert len(answer["value"]) == len(answer["spans"])
            for value, span in zip(answer["value"], answer["spans"], strict=True):
                if span is None:
                    null_spans.append((record["case"], name, value))
                    continue
                start, end = span
                assert 0 <= start < end <= len(text)
                assert text[start:end] == value
                pairs += 1
    assert pairs == 4
    assert null_spans == [("repeated", "private_email", "repeat@example.test")]
    assert abs(total - artifact["total_usd"]) < 1e-12
