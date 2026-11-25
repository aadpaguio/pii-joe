import asyncio
import json
from dataclasses import replace
from pathlib import Path

import pytest

from pii_joe import (
    Category,
    Cost,
    ExtractionConfig,
    ExtractionDetector,
    ExtractionFailure,
    Policy,
    ScoreProvenance,
    Span,
    redact,
    restore,
)
from pii_joe.backends import (
    BackendCapabilities,
    BackendError,
    ExtractionResult,
    OffsiteNotAllowed,
)
from pii_joe.backends.clairic import normalize_response

POLICY = Policy((Category("person", "An authored private name"),))


class FakeExtractor:
    capabilities = BackendCapabilities("fake-extraction", False, "synthetic")

    def __init__(self, values=("Ada",), *, delay=0, duplicate=False):
        self.values = values
        self.calls = []
        self.delay = delay
        self.duplicate = duplicate
        self.active = 0
        self.peak = 0

    async def extract(self, text, policy):
        self.calls.append(text)
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            await asyncio.sleep(self.delay)
            spans = []
            for value in self.values:
                start = 0
                while (start := text.find(value, start)) != -1:
                    span = Span(
                        start,
                        start + len(value),
                        "person",
                        0.8,
                        "exact",
                        ScoreProvenance("synthetic", "item correctness", 0.8),
                    )
                    spans.append(span)
                    if self.duplicate:
                        spans.append(replace(span, probability=0.7))
                    start += 1
            return ExtractionResult(
                "fake-v1", tuple(spans), provider_passes=2, cost=Cost(0.001, "USD", "estimated")
            )
        finally:
            self.active -= 1


def detect(backend, text, *, propagate=True, **kwargs):
    detector = ExtractionDetector(backend, config=ExtractionConfig(**kwargs))
    return detector.detect(text, POLICY, propagate=propagate)


def test_one_request_for_fitting_input_with_exact_spans_and_zero_call_slider():
    backend = FakeExtractor()
    detection = detect(backend, "Hi Ada 🙂")
    assert detection.calls == 1
    assert detection.spans[0].start == 3
    assert detection.spans[0].end == 6
    assert detection.spans[0].precision == "exact"
    assert detection.spans[0].provenance.request_ordinal == 0
    assert detection.cost.status == "estimated"
    assert detection.requests[0].provider_passes == 2
    for threshold in (0, 0.5, 1):
        red = redact(detection, threshold)
        assert restore(red.text, red) == detection.text
    assert len(backend.calls) == 1
    assert sum(r.offsite_original_characters for r in detection.requests) == 0


def test_captured_unicode_fixture_through_detector_offline():
    fixture = json.loads(
        (Path(__file__).parent / "fixtures/clairic/clairic-probe.json").read_text()
    )
    record = fixture["records"][2]

    class Replay:
        capabilities = BackendCapabilities("clairic-replay", False, "item_confidence")

        async def extract(self, text, policy):
            assert text == record["request"]["state"]
            return normalize_response(record["response"], text, policy)

    detection = ExtractionDetector(Replay()).detect(record["request"]["state"], Policy.default())
    assert detection.calls == 1
    assert len(detection.spans) == 3
    assert all(span.provenance.source == "item_confidence" for span in detection.spans)
    assert len(detection.requests[0].field_confidences) == 8
    assert restore(redact(detection).text, redact(detection)) == detection.text


def test_overlap_recovers_entity_crossing_first_window_edge():
    text = "xxxx Ada zzzz"
    backend = FakeExtractor()
    result = detect(backend, text, window_characters=7, overlap_characters=3)
    assert backend.calls[0] == "xxxx Ad"
    assert any("Ada" in call for call in backend.calls[1:])
    assert [(span.start, span.end) for span in result.spans] == [(5, 8)]
    assert len({(s.start, s.end, s.category) for s in result.spans}) == len(result.spans)
    assert backend.peak == 1


def test_protection_and_offsets_after_variable_length_replacement():
    text = "Ada 12345 Bea tail"
    backend = FakeExtractor(values=("Ada", "Bea"))
    result = detect(backend, text, window_characters=12, overlap_characters=8)
    assert any("[PII]" in context for context in backend.calls)
    assert [(s.start, s.end) for s in result.spans] == [(0, 3), (10, 13)]
    for record in result.requests:
        for a, b in record.visible_intervals:
            assert 0 <= a < b <= len(text)
    assert restore(redact(result).text, redact(result)) == text


def test_identical_values_protect_later_windows_and_propagation_ablation():
    text = "Ada 11111 Ada"
    backend = FakeExtractor()
    enabled = detect(backend, text, window_characters=7, overlap_characters=2)
    assert [(s.start, s.end) for s in enabled.spans] == [(0, 3), (10, 13)]
    assert enabled.spans[1].provenance.propagated
    assert all("Ada" not in call for call in backend.calls[1:])
    disabled_backend = FakeExtractor()
    disabled = detect(
        disabled_backend, text, propagate=False, window_characters=7, overlap_characters=2
    )
    assert [(s.start, s.end) for s in disabled.spans] == [(0, 3)]
    assert (
        disabled_backend.calls == backend.calls
    )  # Protection is independent of output propagation.


def test_duplicate_scores_keep_best_and_ledger_retains_all_evidence():
    result = detect(FakeExtractor(duplicate=True), "Ada")
    assert len(result.spans) == 1
    assert result.spans[0].probability == 0.8
    assert len(result.requests[0].extracted_spans) == 2


def test_fully_protected_windows_are_skipped_and_empty_input_has_no_calls():
    result = detect(
        FakeExtractor(values=("[X]",)), "[X][X][X]", window_characters=3, overlap_characters=0
    )
    assert result.calls == 1
    assert len(result.spans) == 3
    assert dict(result.settings)["skipped_protected_windows"] == "2"
    assert detect(FakeExtractor(), "").calls == 0


def test_literal_protection_like_input_is_still_visible_original_text():
    result = detect(FakeExtractor(values=("[PII]",)), "literal [PII]")
    assert result.spans[0].start == 8
    assert result.spans[0].end == 13


def test_synthetic_protection_marker_echo_is_ignored_and_straddling_fails():
    class EchoMarkerExtractor(FakeExtractor):
        async def extract(self, text, policy):
            result = await super().extract(text, policy)
            if "[PII]" in text:
                a = text.index("[PII]")
                echo = Span(
                    a,
                    a + 5,
                    "person",
                    0.8,
                    "exact",
                    ScoreProvenance("synthetic", "item correctness", 0.8),
                )
                return replace(result, spans=(*result.spans, echo))
            return result

    detection = detect(
        EchoMarkerExtractor(values=("Ada", "Bea")),
        "Ada 12345 Bea",
        window_characters=8,
        overlap_characters=7,
    )
    assert [(s.start, s.end) for s in detection.spans] == [(0, 3), (10, 13)]

    class StraddlingMarkerExtractor(FakeExtractor):
        async def extract(self, text, policy):
            result = await super().extract(text, policy)
            if "[PII]" in text:
                a = text.index("[PII]")
                return replace(
                    result,
                    spans=(
                        Span(
                            a,
                            a + 7,
                            "person",
                            0.8,
                            "exact",
                            ScoreProvenance("synthetic", "item correctness", 0.8),
                        ),
                    ),
                )
            return result

    with pytest.raises(ExtractionFailure) as error:
        detect(
            StraddlingMarkerExtractor(), "Ada 12345 Bea", window_characters=8, overlap_characters=7
        )
    assert error.value.requests[-1].status == "failed"


def test_backend_capabilities_sets_default_window_characters():
    class LargeWindowExtractor(FakeExtractor):
        capabilities = BackendCapabilities(
            "large-window", False, "synthetic", max_window_characters=5000
        )

    text = ("x" * 4200) + " Ada"
    backend = LargeWindowExtractor()
    detection = ExtractionDetector(backend).detect(text, POLICY)
    assert detection.calls == 1
    assert dict(detection.settings)["window_characters"] == "5000"
    assert [(s.start, s.end) for s in detection.spans] == [(4201, 4204)]


def test_truncation_is_failed_attempt_with_usage_and_no_partial_detection():
    class Truncated(FakeExtractor):
        async def extract(self, text, policy):
            return ExtractionResult(
                "fake-v1",
                truncated=True,
                input_tokens=100,
                provider_passes=3,
                cost=Cost(0.01, "USD", "estimated"),
            )

    backend = Truncated()
    backend.capabilities = BackendCapabilities("fake-hosted", True, "synthetic")
    with pytest.raises(ExtractionFailure) as error:
        ExtractionDetector(backend, allow_offsite=True).detect("Ada", POLICY)
    record = error.value.requests[0]
    assert record.status == "failed"
    assert record.provider_passes == 3
    assert record.input_tokens == 100
    assert record.offsite_original_characters == 3
    assert record.cost.amount == 0.01


def test_offsite_guard_and_missing_credentials_have_zero_exposure(monkeypatch):
    backend = FakeExtractor()
    backend.capabilities = BackendCapabilities("hosted", True, "synthetic")
    with pytest.raises(OffsiteNotAllowed):
        ExtractionDetector(backend).detect("Ada", POLICY)
    assert not backend.calls
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(ExtractionFailure) as error:
        ExtractionDetector(allow_offsite=True).detect("Ada", POLICY)
    assert error.value.requests[0].status == "not_sent"
    assert error.value.requests[0].offsite_original_characters == 0


def test_request_budget_and_observed_cost_stop():
    with pytest.raises(ExtractionFailure, match="budget") as error:
        detect(
            FakeExtractor(),
            "long clean text",
            window_characters=5,
            overlap_characters=0,
            max_calls=1,
        )
    assert len(error.value.requests) == 1
    with pytest.raises(ExtractionFailure, match="cost stop"):
        detect(FakeExtractor(), "Ada", max_cost=0.0001)


def test_failure_timeout_and_cancellation_propagate_without_fallback():
    class Failing(FakeExtractor):
        async def extract(self, text, policy):
            raise BackendError("raw provider source text")

    with pytest.raises(ExtractionFailure) as error:
        detect(Failing(), "Ada")
    assert "raw provider" not in str(error.value)
    backend = FakeExtractor(delay=10)
    with pytest.raises(ExtractionFailure):
        detect(backend, "Ada", timeout_seconds=0.001)
    assert backend.active == 0

    async def cancel():
        backend = FakeExtractor(delay=10)
        task = asyncio.create_task(ExtractionDetector(backend).adetect("Ada", POLICY))
        while not backend.calls:
            await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert backend.active == 0

    asyncio.run(cancel())


def test_concurrent_runs_have_independent_windows_protection_and_ledger():
    async def run():
        detector = ExtractionDetector(FakeExtractor(values=("Ada", "Bea"), delay=0.001))
        first, second = await asyncio.gather(
            detector.adetect("Ada", POLICY),
            detector.adetect("xx Bea", POLICY),
        )
        assert [(s.start, s.end) for s in first.spans] == [(0, 3)]
        assert [(s.start, s.end) for s in second.spans] == [(3, 6)]
        assert first.requests[0].ordinal == second.requests[0].ordinal == 0

    asyncio.run(run())


@pytest.mark.parametrize(
    "kwargs",
    [
        {"window_characters": 0},
        {"overlap_characters": -1},
        {"window_characters": 4000, "overlap_characters": 4000},
        {"max_calls": True},
        {"timeout_seconds": 0},
        {"max_cost": float("nan")},
    ],
)
def test_invalid_configuration(kwargs):
    with pytest.raises(ValueError):
        ExtractionConfig(**kwargs)


def test_internal_protection_does_not_hide_name_inside_a_longer_word():
    backend = FakeExtractor(values=("Ann",))
    detect(backend, "Ann xxx Annual", window_characters=8, overlap_characters=0)
    assert backend.calls == ["Ann xxx ", "Annual"]
