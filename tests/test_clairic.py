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
SINGLE = FIXTURE["records"][1]
POLICY = Policy.default(version="v1")


def test_captured_responses_normalize_to_exact_grounded_spans_and_field_scores():
    counts = []
    for record in FIXTURE["records"]:
        result = normalize_response(record["response"], record["request"]["state"], POLICY)
        counts.append(len(result.spans))
        assert build_request(record["request"]["state"], POLICY) == record["request"]
        assert result.cost.status == "estimated"
        assert result.provider_passes == 1
        for span in result.spans:
            assert span.precision == "exact"
            assert span.provenance.source == "field_confidence"
            assert span.provenance.event == "provider_list_answer_confidence"
            assert span.probability == dict(result.field_confidences)[span.category]
    assert counts == [1, 1, 4]  # Includes the known negative's false positive.


@pytest.mark.parametrize(
    "mutation",
    [
        lambda b: b.update(success=False),
        lambda b: b["result"].pop("truncated"),
        lambda b: b["result"].update(truncated="false"),
        lambda b: b["result"]["answers"].pop("private_phone"),
        lambda b: b["result"]["answers"]["private_email"].update(value=None, guess="invented"),
        lambda b: b["result"]["answers"]["private_email"].update(type="text"),
        lambda b: b["result"]["answers"]["private_email"].update(spans=[]),
        lambda b: b["result"]["answers"]["private_email"].update(spans=[[True, 33]]),
        lambda b: b["result"]["answers"]["private_email"].update(spans=[[16, 99]]),
        lambda b: b["result"]["answers"]["private_email"].update(spans=[[16, 32]]),
        lambda b: b["result"]["answers"]["private_email"].update(value=["invented@example.test"]),
        lambda b: b["result"]["answers"]["private_email"].pop("confidence"),
        lambda b: b["result"]["answers"]["private_email"].update(confidence=True),
        lambda b: b["result"]["answers"]["private_email"].update(confidence=float("nan")),
        lambda b: b["result"]["answers"]["private_email"].update(confidence=1.1),
        lambda b: b["result"]["usage"].update(passes=True),
        lambda b: b["result"]["usage"].update(input_tokens=-1),
    ],
)
def test_invalid_or_incomplete_envelopes_fail(mutation):
    body = copy.deepcopy(SINGLE["response"])
    mutation(body)
    with pytest.raises(BackendError):
        normalize_response(body, SINGLE["request"]["state"], POLICY)


def test_truncation_is_explicit_incomplete_and_retains_usage_only():
    body = copy.deepcopy(SINGLE["response"])
    body["result"]["truncated"] = True
    result = normalize_response(body, SINGLE["request"]["state"], POLICY)
    assert result.truncated
    assert not result.spans
    assert result.input_tokens == 563
    assert result.cost.status == "estimated"


def test_missing_usage_remains_unknown():
    body = copy.deepcopy(SINGLE["response"])
    body["result"].pop("usage")
    result = normalize_response(body, SINGLE["request"]["state"], POLICY)
    assert result.cost.status == "unknown"
    assert result.provider_passes is None


def test_consent_and_credentials_fail_before_transport(monkeypatch):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=SINGLE["response"])

    async def run():
        backend = ClairicBackend(
            api_key="fake", account_id="0" * 32, transport=httpx.MockTransport(handler)
        )
        with pytest.raises(OffsiteNotAllowed):
            await backend.extract("text", POLICY)
        for variable in ("CLOUDFLARE_API_KEY", "CLOUDFLARE_AUTH_TOKEN", "CLOUDFLARE_ACCOUNT_ID"):
            monkeypatch.delenv(variable, raising=False)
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
        assert request.url.host == "api.cloudflare.com"
        assert request.url.path.endswith("/ai/run/@cf/cloudflare/clairic")
        assert request.headers["Authorization"] == "Bearer fake"
        assert json.loads(request.content) == SINGLE["request"]
        return httpx.Response(200, json=SINGLE["response"], headers={"cf-ray": "fake-ray"})

    backend = ClairicBackend(
        api_key="fake",
        account_id="0" * 32,
        allow_offsite=True,
        transport=httpx.MockTransport(handler),
    )
    result = asyncio.run(backend.extract(SINGLE["request"]["state"], POLICY))
    assert len(calls) == 1
    assert result.request_id == "fake-ray"
    assert all(span.provenance.request_id == "fake-ray" for span in result.spans)


@pytest.mark.parametrize("status", [301, 401, 429, 500])
def test_http_errors_are_sanitized_and_never_retried(status):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(status, json={"errors": [{"message": "private raw text"}]})

    backend = ClairicBackend(
        api_key="fake",
        account_id="0" * 32,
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
            account_id="0" * 32,
            allow_offsite=True,
            transport=httpx.MockTransport(handler),
        )
        with pytest.raises(expected):
            asyncio.run(backend.extract("text", POLICY))


def test_unique_value_with_multiple_supplied_occurrence_spans_is_grounded():
    fixture = json.loads(
        (Path(__file__).parent / "fixtures/clairic/repeated-value-probe.json").read_text()
    )
    policy = Policy(
        tuple(
            category
            for category in Policy.default(version="v1").categories
            if category.name in fixture["request"]["fields"]
        )
    )
    text = fixture["request"]["state"]
    result = normalize_response(fixture["response"], text, policy)
    email = [span for span in result.spans if span.category == "private_email"]
    assert [(s.start, s.end) for s in email] == [(0, 19), (40, 59)]
    assert all(text[s.start : s.end] == "repeat@example.test" for s in email)
    assert all(s.provenance.source == "field_confidence" for s in email)
    body = copy.deepcopy(fixture["response"])
    body["result"]["answers"]["private_email"]["spans"][1] = [39, 59]
    with pytest.raises(BackendError):
        normalize_response(body, text, policy)
