import asyncio
import copy
import json

import httpx
import pytest

from pii_joe import Category, Policy
from pii_joe.backends import BackendError, OffsiteNotAllowed, OpenRouterDecisionBackend
from pii_joe.backends.jev import ENDPOINT, build_request, normalize_response

POLICY = Policy((Category("email", "A personal email address"),))
VALID = {
    "model": "typesafe/jev-test",
    "id": "synthetic-request",
    "answers": {
        "contains_pii": {"type": "noul", "noul": 0.9},
        "category": {
            "type": "choice",
            "choice": "email",
            "confidence": 0.1,
            "probabilities": {"email": 0.8, "none": 0.2},
        },
    },
    "usage": {"input_tokens": 123, "output_tokens": 10, "cost": 0.00001},
}


def test_offsite_guard_before_transport_and_missing_key(monkeypatch):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=VALID)

    async def run():
        transport = httpx.MockTransport(handler)
        backend = OpenRouterDecisionBackend(api_key="fake", transport=transport)
        with pytest.raises(OffsiteNotAllowed):
            await backend.decide("text", 0, 4, POLICY)
        monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
        backend = OpenRouterDecisionBackend(allow_offsite=True, transport=transport)
        with pytest.raises(BackendError, match="not configured"):
            await backend.decide("text", 0, 4, POLICY)

    asyncio.run(run())
    assert not calls


def test_exact_payload_transport_and_normalization():
    calls = []

    def handler(request):
        assert str(request.url) == ENDPOINT
        assert request.headers["Authorization"] == "Bearer fake"
        payload = json.loads(request.content)
        assert json.loads(payload["state"]) == {
            "before": "🙂 ",
            "region": 'a"<region>',
            "after": " suffix",
        }
        assert set(payload["questions"]) == {"contains_pii", "category"}
        calls.append(request)
        return httpx.Response(200, json=VALID)

    backend = OpenRouterDecisionBackend(
        api_key="fake",
        allow_offsite=True,
        transport=httpx.MockTransport(handler),
    )
    result = asyncio.run(backend.decide('🙂 a"<region> suffix', 2, 12, POLICY))
    assert len(calls) == 1
    assert result.p_yes == 0.9
    assert result.probabilities["email"] == 0.8  # Not confidence, and not p_yes * score.
    assert result.cost.amount == 0.00001
    assert result.cost.currency == "USD"
    assert result.input_tokens == 123


@pytest.mark.parametrize(
    "mutation",
    [
        lambda x: x["answers"].pop("category"),
        lambda x: x["answers"]["contains_pii"].update(noul=True),
        lambda x: x["answers"]["contains_pii"].update(noul=1.1),
        lambda x: x["answers"]["category"].update(probabilities={"email": 0.8}),
        lambda x: x["answers"]["category"].update(choice="none"),
        lambda x: x["answers"]["category"]["probabilities"].update(none=-0.1),
        lambda x: x["usage"].update(cost=-1),
        lambda x: x["usage"].update(input_tokens=True),
        lambda x: x.update(truncated=True),
        lambda x: x.update(error={"message": "sensitive source text"}),
    ],
)
def test_reject_invalid_or_incomplete_response(mutation):
    body = copy.deepcopy(VALID)
    mutation(body)
    with pytest.raises(BackendError) as error:
        normalize_response(body, POLICY, "both", 0.1)
    assert "sensitive" not in str(error.value)


def test_missing_usage_stays_unknown_and_individual_questions():
    body = copy.deepcopy(VALID)
    body.pop("usage")
    result = normalize_response(body, POLICY, "presence", 0.1)
    assert result.input_tokens is None
    assert result.cost.status == "unknown"
    assert result.choice is None
    assert set(build_request("test", "x", 0, 1, POLICY, "category")["questions"]) == {"category"}
    with pytest.raises(ValueError, match="reserve"):
        build_request("test", "x", 0, 1, Policy((Category("none", "reserved"),)), "both")


@pytest.mark.parametrize("status", [301, 400, 401, 403, 429, 500])
def test_http_failures_are_sanitized_and_not_retried(status):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(status, json={"error": "source text secret"})

    backend = OpenRouterDecisionBackend(
        api_key="fake",
        allow_offsite=True,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(BackendError, match=f"HTTP {status}") as error:
        asyncio.run(backend.decide("text", 0, 4, POLICY))
    assert "secret" not in str(error.value)
    assert len(calls) == 1


def test_timeout_and_cancellation_propagate():
    def timeout(request):
        raise httpx.ReadTimeout("secret provider message", request=request)

    def cancelled(request):
        raise asyncio.CancelledError

    for handler, expected in [(timeout, BackendError), (cancelled, asyncio.CancelledError)]:
        backend = OpenRouterDecisionBackend(
            api_key="fake",
            allow_offsite=True,
            transport=httpx.MockTransport(handler),
        )
        with pytest.raises(expected):
            asyncio.run(backend.decide("text", 0, 4, POLICY))


def test_live_captured_synthetic_fixtures_offline():
    from pathlib import Path

    fixture = json.loads(
        (Path(__file__).parent / "fixtures/openrouter/jev-1.13-probe.json").read_text()
    )
    assert fixture["attempts"] == 3
    assert fixture["retries"] == 0
    for record in fixture["records"]:
        result = normalize_response(record["response"], Policy.default(version="v1"), "both", 0.0)
        assert result.model == "typesafe/jev-1.13-20260917"
        assert result.cost.currency == "USD"
        assert result.input_tokens > 0
        if record["case"] == "negative":
            assert result.choice == "none"
        else:
            assert result.choice == "private_email"
        # The captured question is exactly reproducible with the recorded policy.
        state = json.loads(record["request"]["state"])
        context = state["before"] + state["region"] + state["after"]
        start = len(state["before"])
        assert (
            build_request(
                record["request"]["model"],
                context,
                start,
                start + len(state["region"]),
                Policy.default(version="v1"),
                "both",
            )
            == record["request"]
        )
