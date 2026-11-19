import asyncio
import copy
import json
from pathlib import Path

import httpx
import pytest

from pii_joe import Policy
from pii_joe.backends import BackendError, ClairicBackend, OffsiteNotAllowed
from pii_joe.backends.clairic import build_request, normalize_response

FIXTURE = json.loads((Path(__file__).parent / "fixtures/clairic/clairic-probe.json").read_text())
RECORDS = {record["case"]: record for record in FIXTURE["records"]}
SINGLE = RECORDS["singleton"]
POLICY = Policy.default(version="v1")


def test_captured_responses_normalize_to_exact_grounded_spans_and_item_scores():
    counts = []
    for case in ("negative", "singleton", "unicode_multi"):
        record = RECORDS[case]
        result = normalize_response(record["response"], record["request"]["state"], POLICY)
        counts.append(len(result.spans))
        assert build_request(record["request"]["state"], POLICY) == record["request"]
        assert result.cost.status == "measured"
        assert result.cost.amount == record["response"]["usage"]["cost"]
        assert result.request_id == record["response"]["id"]
        answers = record["response"]["answers"]
        expected = sorted(
            (start, end, name, score)
            for name, answer in answers.items()
            for (start, end), score in zip(answer["spans"], answer["confidences"], strict=True)
        )
        assert sorted((s.start, s.end, s.category, s.probability) for s in result.spans) == expected
        for span in result.spans:
            assert span.precision == "exact"
            assert span.provenance.source == "item_confidence"
            assert span.provenance.event == "provider_list_item_confidence"
        assert len(result.field_confidences) == 8
    assert counts == [0, 1, 3]  # unicode_multi includes a person false positive.


@pytest.mark.parametrize(
    "mutation",
    [
        lambda b: b.update(error={"message": "x"}),
        lambda b: b.update(id=5),
        lambda b: b.pop("truncated"),
        lambda b: b.update(truncated="false"),
        lambda b: b["answers"].pop("private_phone"),
        lambda b: b["answers"]["private_email"].update(type="text"),
        lambda b: b["answers"]["private_email"].update(spans=[]),
        lambda b: b["answers"]["private_email"].update(spans=[[True, 33]]),
        lambda b: b["answers"]["private_email"].update(spans=[[16, 99]]),
        lambda b: b["answers"]["private_email"].update(spans=[[16, 32]]),
        lambda b: b["answers"]["private_email"].update(value=["invented@example.test"]),
        lambda b: b["answers"]["private_email"].pop("confidences"),
        lambda b: b["answers"]["private_email"].update(confidences=[]),
        lambda b: b["answers"]["private_email"].update(confidences=[True]),
        lambda b: b["answers"]["private_email"].update(confidences=[1.1]),
        lambda b: b["answers"]["private_email"].update(confidence=True),
        lambda b: b["answers"]["private_email"].update(confidence=float("nan")),
        lambda b: b["answers"]["private_email"].update(confidence=1.1),
        lambda b: b["usage"].update(passes=True),
        lambda b: b["usage"].update(input_tokens=-1),
        lambda b: b["usage"].update(cost=-0.1),
        lambda b: b["usage"].update(cost="0.1"),
    ],
)
def test_invalid_or_incomplete_envelopes_fail(mutation):
    body = copy.deepcopy(SINGLE["response"])
    mutation(body)
    with pytest.raises(BackendError):
        normalize_response(body, SINGLE["request"]["state"], POLICY)


def test_truncation_is_explicit_incomplete_and_retains_usage_only():
    body = copy.deepcopy(SINGLE["response"])
    body["truncated"] = True
    result = normalize_response(body, SINGLE["request"]["state"], POLICY)
    assert result.truncated
    assert not result.spans
    assert result.input_tokens == SINGLE["response"]["usage"]["input_tokens"]
    assert result.cost.status == "measured"


def test_missing_usage_remains_unknown():
    body = copy.deepcopy(SINGLE["response"])
    body.pop("usage")
    result = normalize_response(body, SINGLE["request"]["state"], POLICY)
    assert result.cost.status == "unknown"
    assert result.provider_passes is None


def test_consent_and_credentials_fail_before_transport(monkeypatch):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=SINGLE["response"])

    async def run():
        backend = ClairicBackend(api_key="fake", transport=httpx.MockTransport(handler))
        with pytest.raises(OffsiteNotAllowed):
            await backend.extract("text", POLICY)
        monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
        backend = ClairicBackend(allow_offsite=True, transport=httpx.MockTransport(handler))
        with pytest.raises(BackendError) as error:
            await backend.extract("text", POLICY)
        assert not error.value.request_started

    asyncio.run(run())
    assert not calls


def test_transport_and_payload_from_fixture():
    calls = []

    def handler(request):
        calls.append(request)
        assert str(request.url) == "https://openrouter.ai/api/alpha/extractions"
        assert request.headers["Authorization"] == "Bearer fake"
        assert json.loads(request.content) == SINGLE["request"]
        return httpx.Response(200, json=SINGLE["response"])

    backend = ClairicBackend(
        api_key="fake",
        allow_offsite=True,
        transport=httpx.MockTransport(handler),
    )
    result = asyncio.run(backend.extract(SINGLE["request"]["state"], POLICY))
    assert len(calls) == 1
    assert result.request_id == SINGLE["response"]["id"]
    assert all(span.provenance.request_id == result.request_id for span in result.spans)


@pytest.mark.parametrize("status", [301, 401, 429, 500])
def test_http_errors_are_sanitized_and_never_retried(status):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(status, json={"errors": [{"message": "private raw text"}]})

    backend = ClairicBackend(
        api_key="fake",
        allow_offsite=True,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(BackendError, match=f"HTTP {status}") as error:
        asyncio.run(backend.extract("text", POLICY))
    assert len(calls) == 1
    assert "private raw" not in str(error.value)


def test_invalid_json_timeout_and_cancellation():
    def invalid_json(request):
        return httpx.Response(200, content=b"not json")

    def timeout(request):
        raise httpx.ReadTimeout("private raw text", request=request)

    def cancelled(request):
        raise asyncio.CancelledError

    for handler, expected in [
        (invalid_json, BackendError),
        (timeout, BackendError),
        (cancelled, asyncio.CancelledError),
    ]:
        backend = ClairicBackend(
            api_key="fake",
            allow_offsite=True,
            transport=httpx.MockTransport(handler),
        )
        with pytest.raises(expected):
            asyncio.run(backend.extract("text", POLICY))


def test_repeated_value_without_a_unique_span_is_rejected():
    # Clairic returns a null span when "the value has no unique match in the input".
    record = RECORDS["repeated"]
    assert record["response"]["answers"]["private_email"]["spans"] == [None]
    with pytest.raises(BackendError):
        normalize_response(record["response"], record["request"]["state"], POLICY)


def test_null_list_is_nothing_found_and_its_guess_is_ignored():
    body = copy.deepcopy(SINGLE["response"])
    body["answers"]["private_email"] = {"type": "list", "value": None, "guess": ["mira"]}
    result = normalize_response(body, SINGLE["request"]["state"], POLICY)
    assert not [span for span in result.spans if span.category == "private_email"]


def test_empty_list_may_omit_spans_and_confidences():
    body = copy.deepcopy(SINGLE["response"])
    body["answers"]["secret"] = {"type": "list", "value": []}
    result = normalize_response(body, SINGLE["request"]["state"], POLICY)
    assert [span.category for span in result.spans] == ["private_email"]
    body["answers"]["private_email"] = {"type": "list", "value": ["mira@example.test"]}
    with pytest.raises(BackendError):
        normalize_response(body, SINGLE["request"]["state"], POLICY)


def test_field_confidence_is_optional_and_never_replaces_item_scores():
    # Liquid's d1.2 sends per-item confidences and p_null but no field confidence.
    body = copy.deepcopy(SINGLE["response"])
    body["answers"]["private_email"].pop("confidence")
    body["answers"]["private_email"]["confidences"] = [0.25]
    result = normalize_response(body, SINGLE["request"]["state"], POLICY)
    assert [span.probability for span in result.spans] == [0.25]
    assert "private_email" not in dict(result.field_confidences)


def test_repeated_value_listed_once_per_occurrence_is_grounded_in_order():
    record = RECORDS["repeated"]
    text = record["request"]["state"]
    body = copy.deepcopy(record["response"])
    body["answers"]["private_email"].update(
        value=["repeat@example.test"] * 2, spans=[[0, 19], [40, 59]], confidences=[0.9, 0.6]
    )
    result = normalize_response(body, text, POLICY)
    email = [(s.start, s.end, s.probability) for s in result.spans if s.category == "private_email"]
    assert email == [(0, 19, 0.9), (40, 59, 0.6)]
    body["answers"]["private_email"]["spans"] = [[0, 19], [39, 59]]
    with pytest.raises(BackendError):
        normalize_response(body, text, POLICY)
