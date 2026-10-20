"""Versioned policies preserve old prompts and reach both provider adapters."""

import json
from pathlib import Path

import pytest

from pii_joe import Policy
from pii_joe.backends.clairic import build_request as clairic_request
from pii_joe.backends.jev import build_request as jev_request
from pii_joe.evaluation import load_synthetic

ROOT = Path(__file__).resolve().parents[1]


def test_v1_matches_recorded_pilot_policy_and_v2_keeps_names():
    old = Policy.default(version="v1")
    new = Policy.default(version="v2")
    recorded = json.loads((ROOT / "configs/runs/synthetic-pilot-v3.json").read_text())

    # The report manifest wraps the original execution manifest.
    def find_policy(value):
        if isinstance(value, dict):
            if "policy" in value:
                return value["policy"]
            for child in value.values():
                found = find_policy(child)
                if found:
                    return found
        return None

    policy = find_policy(recorded)
    assert policy
    assert {
        c.name: c.description for c in old.categories if c.name in {p["name"] for p in policy}
    } == {p["name"]: p["description"] for p in policy}
    assert [c.name for c in old.categories] == [c.name for c in new.categories]
    assert old != new
    assert Policy.default() == old
    with pytest.raises(ValueError, match="Unknown"):
        Policy.default(version="v3")


def test_v2_descriptions_reach_both_questions_and_extraction():
    policy = Policy.default(version="v2")
    decision = jev_request("test", "text", 0, 4, policy, "both")
    extraction = clairic_request("text", policy)
    for category in policy.categories:
        assert category.description in decision["questions"]["contains_pii"]["instructions"]
        assert category.description == decision["questions"]["category"]["criteria"][category.name]
        assert category.description in extraction["fields"][category.name]["instructions"]


def test_historical_loader_still_returns_v1_descriptions():
    _, policy = load_synthetic(
        ROOT / "tests/fixtures/synthetic-probes.jsonl", ROOT / "configs/synthetic-mapping.json"
    )
    old = {c.name: c.description for c in Policy.default(version="v1").categories}
    assert all(c.description == old[c.name] for c in policy.categories)
