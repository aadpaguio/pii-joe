import asyncio
from dataclasses import FrozenInstanceError

import pytest

from pii_joe import (
    Category,
    Cost,
    Detection,
    Detector,
    Policy,
    ScoreProvenance,
    Span,
    propagate,
    redact,
    restore,
)


def span(start, end, score=0.9, category="person", precision="exact"):
    return Span(
        start,
        end,
        category,
        score,
        precision,
        ScoreProvenance("synthetic", "item correctness", score),
    )


@pytest.mark.parametrize("score", [-0.1, 1.1, float("nan"), float("inf"), True])
def test_invalid_probabilities(score):
    with pytest.raises(ValueError):
        span(0, 1, score)
    with pytest.raises(ValueError):
        redact(Detection(""), score)


def test_offsets_and_unicode():
    text = "🙂 A\u0301da!"
    detection = Detection(text, (span(2, 6),))
    red = redact(detection)
    assert red.text == "🙂 <PERSON_1>!"
    assert restore(red.text, red) == text
    for start, end in [(-1, 1), (0, 0), (2, 1), (0, 20), (False, 1), (0.0, 1)]:
        with pytest.raises(ValueError):
            Detection(text, (span(start, end),))


def test_overlap_chains_ties_adjacency_and_threshold():
    detection = Detection(
        "abcdefghij",
        (
            span(0, 3, 0.5, "z"),
            span(2, 5, 0.8, "z"),
            span(4, 7, 0.8, "a"),
            span(7, 8, 0.5, "b"),
            span(9, 10, 0.49),
        ),
    )
    red = redact(detection, 0.5)
    assert red.text == "<A_1><B_2>ij"
    assert [(i.start, i.end, i.category) for i in red.intervals] == [(0, 7, "a"), (7, 8, "b")]
    assert restore(red.text, red) == detection.text
    assert redact(detection, 1).text == detection.text
    assert detection.calls == 0


def test_repeated_values_and_literal_collisions():
    text = "Ada Ada <PERSON_1>"
    red = redact(Detection(text, (span(0, 3), span(4, 7, category="other"))))
    assert red.text == "<OTHER_1> <OTHER_1> <PERSON_1>"
    assert restore(red.text, red) == text
    collision = redact(Detection(text, (span(0, 3), span(4, 7))))
    assert collision.text == "<PERSON_2> <PERSON_2> <PERSON_1>"
    assert restore(collision.text, collision) == text


def test_restore_is_one_pass_and_leaves_unknown_placeholders():
    text = "<X_1> Bob"
    red = redact(Detection(text, (span(0, 5, category="value"), span(6, 9, category="x"))))
    assert restore(red.text, red) == text
    key = red.intervals[0].replacement
    assert restore(f"{key} {key} <UNKNOWN_99>", red) == "<X_1> <X_1> <UNKNOWN_99>"


def test_mask_and_private_representations():
    detection = Detection("sensitive", (span(0, 9),))
    red = redact(detection, mode="mask")
    assert red.text == "[REDACTED]"
    assert not red._lookup
    assert restore(red.text, red) == red.text
    assert "sensitive" not in repr(red)
    assert "sensitive" not in repr(detection)
    pseudonym = redact(detection)
    assert "sensitive" not in repr(pseudonym)
    with pytest.raises(TypeError):
        pseudonym._lookup["x"] = "y"
    with pytest.raises(ValueError):
        redact(detection, mode="wrong")


def test_exact_propagation_case_sensitive_overlapping_and_deduplicated():
    detection = Detection("ana banana Ana", (span(0, 3), span(0, 3, 0.7)))
    result = propagate(detection)
    assert [(s.start, s.end) for s in result.spans] == [(0, 3)]
    assert not result.spans[0].provenance.propagated
    assert all(s.provenance.propagated for s in result.spans[1:])
    assert all(s.probability == 0.9 for s in result.spans)
    assert result == propagate(result)
    enclosing = Detection("Ada Ada", (span(0, 3, precision="enclosing"),))
    assert propagate(enclosing) == enclosing
    assert len(detection.spans) == 2


def test_empty_input_and_independent_redactions():
    assert redact(Detection("")).text == ""
    a = redact(Detection("Ada", (span(0, 3),)))
    b = redact(Detection("Bob", (span(0, 3),)))
    assert restore(a.text, a) == "Ada"
    assert restore(b.text, b) == "Bob"


def test_policy_validation_immutability_and_default_names():
    category = Category("custom", "A custom Category")
    policy = Policy([category])
    assert policy.categories == (category,)
    with pytest.raises(FrozenInstanceError):
        category.name = "changed"
    for categories in [(), (category, category)]:
        with pytest.raises(ValueError):
            Policy(categories)
    for name, description in [("", "x"), ("bad name", "x"), ("good", " ")]:
        with pytest.raises(ValueError):
            Category(name, description)
    assert tuple(c.name for c in Policy.default().categories) == (
        "account_number",
        "private_address",
        "private_email",
        "private_person",
        "private_phone",
        "private_url",
        "private_date",
        "secret",
    )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"latency_seconds": -1},
        {"latency_seconds": float("nan")},
        {"calls": -1},
        {"calls": True},
    ],
)
def test_invalid_detection_metadata(kwargs):
    with pytest.raises(ValueError):
        Detection("", **kwargs)


def test_cost_unknown_is_explicit():
    assert Detection("").cost == Cost()
    assert Cost(0, "USD", "measured").amount == 0
    for args in [(1, "USD", "unknown"), (None, None, "measured"), (-1, "USD", "estimated")]:
        with pytest.raises(ValueError):
            Cost(*args)


class FakeDetector(Detector):
    async def adetect(self, text, policy, *, propagate=True):
        return Detection(text)


def test_sync_wrapper_and_active_loop_error():
    detector = FakeDetector()
    assert detector.detect("text", Policy.default()).text == "text"

    async def active_loop():
        with pytest.raises(RuntimeError, match="await adetect"):
            detector.detect("text", Policy.default())
        assert (await detector.adetect("async", Policy.default())).text == "async"

    asyncio.run(active_loop())


@pytest.mark.parametrize(
    "text,value,expected",
    [
        ("Ann filed the Annual report.", "Ann", [(0, 3)]),
        ("Ann. (Ann) Ann's", "Ann", [(0, 3), (6, 9), (11, 14)]),
        ("1234 512345", "1234", [(0, 4)]),
        ("José Joséphine", "José", [(0, 4)]),
        ("Ann Ann_suffix prefix_Ann", "Ann", [(0, 3)]),
        ("aa aaa", "aa", [(0, 2)]),
        ("@handle @handle", "@handle", [(0, 7), (8, 15)]),
        ("(555)(555)", "(555)", [(0, 5), (5, 10)]),
    ],
)
def test_exact_propagation_respects_unicode_word_boundaries(text, value, expected):
    original = Detection(text, (span(0, len(value)),))
    result = propagate(original)
    assert [(s.start, s.end) for s in result.spans] == expected
    assert not result.spans[0].provenance.propagated
