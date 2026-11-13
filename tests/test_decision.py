import asyncio

import pytest

from pii_joe import (
    Category,
    Cost,
    DecisionConfig,
    DecisionDetector,
    DecisionFailure,
    Policy,
    redact,
    restore,
)
from pii_joe.backends import BackendCapabilities, DecisionResult, OffsiteNotAllowed
from pii_joe.detectors.decision import sentence_intervals
from pii_joe.offsets import protect_context

POLICY = Policy((Category("person", "A private person's name"),))


class FakeBackend:
    def __init__(self, presence=None, choice="person", offsite=False, delay=0):
        self.capabilities = BackendCapabilities("scripted", offsite, "synthetic")
        self.presence = presence or (lambda region: 0.8)
        self.choice = choice
        self.calls = []
        self.active = 0
        self.peak = 0
        self.delay = delay
        self.cancelled = 0
        self.cost = Cost(0.001, "USD", "measured")

    async def decide(self, context, start, end, policy, *, question):
        index = len(self.calls)
        self.calls.append((context, start, end, question))
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            await asyncio.sleep(self.delay)
            p_yes = self.presence(context[start:end]) if question != "category" else None
            if question == "presence":
                return DecisionResult(
                    "fake-v1",
                    p_yes=p_yes,
                    request_id=f"request-{index}",
                    cost=self.cost,
                )
            choice = self.choice(context[start:end]) if callable(self.choice) else self.choice
            return DecisionResult(
                "fake-v1",
                p_yes=p_yes,
                choice=choice,
                probabilities={
                    "person": 0.7 if choice == "person" else 0.2,
                    "none": 0.3 if choice == "person" else 0.8,
                },
                request_id=f"request-{index}",
                cost=self.cost,
            )
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        finally:
            self.active -= 1


def detect(backend, text, **config):
    config.setdefault("fan_out", False)  # most tests pin the separate-request sequence
    return DecisionDetector(backend, config=DecisionConfig(**config)).detect(text, POLICY)


@pytest.mark.parametrize(
    "p_yes,expected_calls,expected_spans",
    [
        (0.049, 1, 0),
        (0.05, 2, 1),
        (0.0, 1, 0),
        (1.0, 2, 1),
    ],
)
def test_pruning_is_strict_and_leaf_score_is_choice_probability(
    p_yes, expected_calls, expected_spans
):
    backend = FakeBackend(presence=lambda region: p_yes)
    result = detect(backend, "Ada")
    assert result.calls == expected_calls
    assert len(result.spans) == expected_spans
    if result.spans:
        span = result.spans[0]
        assert span.probability == 0.7
        assert span.precision == "enclosing"
        assert span.provenance.source == "choice_probability"
        assert span.provenance.event == "winning_category"
        assert result.requests[0].p_yes == p_yes
        assert result.requests[1].probabilities == (("person", 0.7), ("none", 0.3))


def test_none_winner_and_empty_input():
    assert not detect(FakeBackend(choice="none"), "Ada").spans
    backend = FakeBackend()
    for text in ("", " \n\t"):
        result = detect(backend, text)
        assert result.calls == 0
        assert result.cost.amount == 0
        assert not result.spans
    assert not backend.calls


@pytest.mark.parametrize("text", ["one", "one two", "one two three", "mira@example.test"])
def test_three_words_or_indivisible_run_stops(text):
    backend = FakeBackend()
    result = detect(backend, text)
    assert [call[3] for call in backend.calls] == ["presence", "category"]
    assert [(s.start, s.end) for s in result.spans] == [(0, len(text))]


@pytest.mark.parametrize("score,spans,calls", [(0.90001, 1, 4), (0.9, 2, 5)])
def test_dense_stop_is_strict_and_reuses_child_results(score, spans, calls):
    text = "one two three four five six"
    backend = FakeBackend(presence=lambda region: score)
    result = detect(backend, text)
    assert len(result.spans) == spans
    assert result.calls == calls
    presence_regions = [(a, b) for _, a, b, q in backend.calls if q == "presence"]
    assert len(presence_regions) == len(set(presence_regions)) == 3
    if spans == 1:
        assert (result.spans[0].start, result.spans[0].end) == (0, len(text))


def test_dense_stop_only_applies_at_eight_words_or_fewer():
    text = "aa bb cc dd ee ff gg hh ii"
    result = detect(FakeBackend(presence=lambda region: 0.99), text)
    assert len(result.spans) == 2
    assert all((s.start, s.end) != (0, len(text)) for s in result.spans)


def test_sentence_offsets_preserve_all_text_and_unbroken_runs():
    text = "  Dr. Ada uses a.b@example.test and https://example.test/a.b.\n🙂 3.14 stays.  "
    roots = sentence_intervals(text)
    assert "".join(text[a:b] for a, b in roots) == text
    assert len(roots) == 2
    assert "Dr. Ada" in text[slice(*roots[0])]
    backend = FakeBackend(presence=lambda region: 0)
    result = detect(backend, text)
    assert result.calls == 2
    assert all(
        "example.test" not in context or "https://example.test/a.b." in context
        for context, _, _, _ in backend.calls
    )
    assert sum(r.original_characters for r in result.requests) == len(text)


def test_midpoint_uses_character_distance_with_deterministic_tie_break():
    backend = FakeBackend()
    detect(backend, "a b c d", dense_max_words=1)
    regions = [context[a:b] for context, a, b, q in backend.calls if q == "presence"]
    assert regions == ["a b c d", "a b ", "c d"]


def test_protection_changes_later_context_offsets_without_propagating_enclosing():
    text = "Ada has aa bb cc dd ee ff gg hh ii jj"
    backend = FakeBackend()
    result = detect(backend, text, dense_max_words=1)
    protected_calls = [call for call in backend.calls if "[PII]" in call[0]]
    assert protected_calls
    for context, a, b, _ in protected_calls:
        assert "[PII]" not in context[a:b]
    assert any(r.original_characters < len(text) for r in result.requests)
    for span in result.spans:
        assert text[span.start : span.end].strip()
        assert not span.provenance.propagated
    red = redact(result, threshold=0.5)
    assert restore(red.text, red) == text
    calls = len(backend.calls)
    redact(result, threshold=0.99)
    redact(result, mode="mask")
    assert len(backend.calls) == calls
    disabled = DecisionDetector(
        FakeBackend(), config=DecisionConfig(dense_max_words=1, fan_out=False)
    ).detect(
        text,
        POLICY,
        propagate=False,
    )
    assert disabled.spans == result.spans


def test_source_map_with_unicode_overlapping_protection_and_literal_markers():
    text = "🙂 A\u0301da <[PII]> tail"
    mapped = protect_context(text, (0, len(text)), ((2, 5), (4, 6)))
    assert mapped.text == "🙂 [PII] <[PII]> tail"
    assert mapped.submitted_interval(7, len(text)) == (8, len(mapped.text))
    assert mapped.visible_intervals == ((0, 2), (6, len(text)))
    with pytest.raises(ValueError, match="protected"):
        mapped.submitted_interval(2, 6)


def test_request_ledger_cost_offsite_and_bounded_concurrency():
    backend = FakeBackend(delay=0.001, offsite=True)
    detector = DecisionDetector(
        backend, allow_offsite=True, config=DecisionConfig(concurrency=2, fan_out=False)
    )
    text = "Ada. Bea. Cia. Dia."
    result = detector.detect(text, POLICY)
    assert backend.peak == 2
    assert result.calls == 8
    assert result.cost.amount == pytest.approx(0.008)
    assert result.offsite
    assert sum(r.offsite for r in result.requests) == 8
    assert [r.ordinal for r in result.requests] == list(range(8))
    assert all(r.status == "success" and r.model == "fake-v1" for r in result.requests)
    assert all(r.input_tokens is None for r in result.requests)
    assert "Ada" not in repr(result.requests)


def test_offsite_preflight_and_sentence_guard_make_no_calls():
    backend = FakeBackend(offsite=True)
    with pytest.raises(OffsiteNotAllowed):
        DecisionDetector(backend).detect("Ada", POLICY)
    assert not backend.calls
    with pytest.raises(DecisionFailure, match="no calls"):
        DecisionDetector(
            backend, allow_offsite=True, config=DecisionConfig(max_sentence_characters=2)
        ).detect("Ada", POLICY)
    assert not backend.calls


def test_call_budget_keeps_prior_attempts_and_returns_no_partial_success():
    backend = FakeBackend()
    with pytest.raises(DecisionFailure, match="budget") as error:
        detect(backend, "Ada", max_calls=1)
    assert len(backend.calls) == 1
    assert len(error.value.requests) == 1
    assert error.value.requests[0].status == "success"


def test_unknown_or_reached_cost_stop_is_explicit():
    backend = FakeBackend()
    backend.cost = Cost()
    with pytest.raises(DecisionFailure, match="unknown"):
        detect(backend, "Ada", max_cost=1)
    backend.cost = Cost(0.1, "USD", "measured")
    with pytest.raises(DecisionFailure, match="cost stop"):
        detect(backend, "Ada", max_cost=0.05)


def test_failure_cancels_siblings_and_retains_attempted_exposure():
    class Failing(FakeBackend):
        async def decide(self, context, start, end, policy, *, question):
            if context.startswith("Ada"):
                await asyncio.sleep(0.001)
                raise RuntimeError("private raw provider body")
            return await super().decide(context, start, end, policy, question=question)

    backend = Failing(offsite=True, delay=10)
    detector = DecisionDetector(backend, allow_offsite=True)
    with pytest.raises(DecisionFailure) as error:
        detector.detect("Ada. Bea.", POLICY)
    assert len(error.value.requests) == 2
    assert {r.status for r in error.value.requests} == {"failed", "cancelled"}
    assert sum(r.original_characters for r in error.value.requests) == len("Ada. Bea.")
    assert all(r.offsite for r in error.value.requests)
    assert "private raw" not in str(error.value)
    assert backend.active == 0


def test_timeout_and_external_cancellation():
    backend = FakeBackend(delay=10)
    with pytest.raises(DecisionFailure) as error:
        detect(backend, "Ada", timeout_seconds=0.001)
    assert error.value.requests[0].status == "failed"
    assert backend.active == 0

    async def cancel():
        backend = FakeBackend(delay=10)
        task = asyncio.create_task(DecisionDetector(backend).adetect("Ada. Bea.", POLICY))
        while not backend.calls:
            await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert backend.active == 0

    asyncio.run(cancel())


def test_concurrent_detections_share_no_run_state():
    async def run():
        detector = DecisionDetector(FakeBackend(delay=0.001), config=DecisionConfig(fan_out=False))
        first, second = await asyncio.gather(
            detector.adetect("Ada", POLICY),
            detector.adetect("Beatrice", POLICY),
        )
        assert first.calls == second.calls == 2
        assert first.spans[0].end == 3
        assert second.spans[0].end == 8
        assert first.requests[0].ordinal == second.requests[0].ordinal == 0

    asyncio.run(run())


@pytest.mark.parametrize(
    "kwargs",
    [
        {"pruning_threshold": float("nan")},
        {"dense_threshold": -1},
        {"leaf_words": 0},
        {"concurrency": True},
        {"max_calls": 0},
        {"timeout_seconds": 0},
        {"max_cost": -1},
    ],
)
def test_configuration_validation(kwargs):
    with pytest.raises(ValueError):
        DecisionConfig(**kwargs)


def test_pretransport_backend_rejection_is_not_offsite_exposure():
    from pii_joe.backends import BackendError

    class Rejected(FakeBackend):
        async def decide(self, context, start, end, policy, *, question):
            raise BackendError("Missing local credential", request_started=False)

    with pytest.raises(DecisionFailure) as error:
        DecisionDetector(Rejected(offsite=True), allow_offsite=True).detect("Ada", POLICY)
    record = error.value.requests[0]
    assert record.status == "not_sent"
    assert record.offsite_original_characters == 0


def test_local_inference_has_zero_offsite_exposure_and_unknown_cost_preserved():
    backend = FakeBackend()
    backend.cost = Cost()
    result = detect(backend, "Ada")
    assert result.cost.status == "unknown"
    assert sum(record.offsite_original_characters for record in result.requests) == 0
    assert sum(record.original_characters for record in result.requests) == 6


def test_malformed_fake_backend_fails_instead_of_clean_negative():
    class MissingProbability(FakeBackend):
        async def decide(self, context, start, end, policy, *, question):
            return DecisionResult("fake-v1")

    with pytest.raises(DecisionFailure):
        detect(MissingProbability(), "Ada")


def test_scheduler_results_do_not_depend_on_request_completion_order():
    class Reordered(FakeBackend):
        async def decide(self, context, start, end, policy, *, question):
            await asyncio.sleep(0.002 if start == 0 else 0)
            return await super().decide(context, start, end, policy, question=question)

    text = "Ada has aa bb cc dd ee ff gg hh ii jj"
    normal = detect(FakeBackend(), text, dense_max_words=1)
    reordered = detect(Reordered(), text, dense_max_words=1)
    assert [(s.start, s.end, s.category, s.probability) for s in normal.spans] == [
        (s.start, s.end, s.category, s.probability) for s in reordered.spans
    ]
    assert [(r.region, r.question, r.visible_intervals) for r in normal.requests] == [
        (r.region, r.question, r.visible_intervals) for r in reordered.requests
    ]


@pytest.mark.parametrize(
    "text,dense",
    [
        ("  Ada \n", False),
        ("  one two three four five six \n", True),
    ],
)
def test_emitted_spans_trim_whitespace_without_changing_requests(text, dense):
    backend = FakeBackend(presence=lambda region: 0.99 if dense else 0.8)
    result = detect(backend, text)
    assert result.spans
    for s in result.spans:
        assert text[s.start : s.end] == text[s.start : s.end].strip()
        assert text[s.start : s.end]
        assert not text[s.start : s.end].endswith("\n")
    assert backend.calls[0][0] == text
    assert backend.calls[0][1:3] == (0, len(text))
    assert redact(result).text.endswith(" \n")


def test_trimmed_discoveries_protect_pii_but_keep_whitespace_in_later_context():
    text = "Ada has aa bb cc dd ee ff gg hh ii jj"
    backend = FakeBackend()
    result = detect(backend, text, dense_max_words=1)
    assert all(text[s.start : s.end] == text[s.start : s.end].strip() for s in result.spans)
    later = [context for context, _, _, _ in backend.calls if "[PII]" in context]
    assert later
    assert all("Ada" not in context for context in later)
    assert any("[PII] " in context for context in later)


def test_whitespace_only_emission_region_is_empty():
    from pii_joe.detectors.decision import _trim

    assert _trim(" \t\n", (0, 3)) is None


@pytest.mark.parametrize("text", ["one", "one two three four five six", "a b c d e f g h i j"])
def test_fan_out_matches_separate_requests_with_fewer_calls(text):
    score = lambda region: 0.95 if len(region.split()) <= 3 else 0.6  # noqa: E731
    separate = detect(FakeBackend(presence=score), text)
    backend = FakeBackend(presence=score)
    fanned = detect(backend, text, fan_out=True)
    assert [(s.start, s.end, s.category, s.probability) for s in fanned.spans] == [
        (s.start, s.end, s.category, s.probability) for s in separate.spans
    ]
    assert "category" not in [call[3] for call in backend.calls]
    assert "both" in [r.question for r in fanned.requests]
    assert fanned.calls < separate.calls
