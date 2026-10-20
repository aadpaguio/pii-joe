"""Cloudflare Clairic lists, validated against captured live response contracts."""

import math
import os
import re
import time
from typing import TYPE_CHECKING, Any

from ..policy import Policy
from ..types import Cost, ScoreProvenance, Span
from .base import BackendCapabilities, BackendError, ExtractionResult, OffsiteNotAllowed

if TYPE_CHECKING:
    import httpx

MODEL = "@cf/cloudflare/clairic"
PRICE_USD_PER_MILLION_INPUT_TOKENS = 0.10  # Dated estimate, not invoice/free-tier accounting.


def build_request(text: str, policy: Policy) -> dict[str, Any]:
    if not text:
        raise ValueError("Clairic requires nonempty source text")
    return {
        "model": "clairic",
        "state": text,
        "fields": {
            category.name: {
                "type": "list",
                "items": "text",
                "instructions": "Extract every matching value copied exactly from the source. "
                + category.description,
            }
            for category in policy.categories
        },
    }


def normalize_response(
    envelope: Any,
    text: str,
    policy: Policy,
    *,
    latency: float = 0.0,
    request_id: str | None = None,
) -> ExtractionResult:
    try:
        if not isinstance(envelope, dict) or envelope.get("success") is not True:
            raise ValueError
        if envelope.get("errors"):
            raise ValueError
        result = envelope["result"]
        if not isinstance(result["model"], str) or not result["model"]:
            raise ValueError
        if type(result["truncated"]) is not bool:
            raise ValueError
        usage = result.get("usage", {})
        input_tokens = usage.get("input_tokens")
        cost = Cost()
        if input_tokens is not None:
            if type(input_tokens) is not int or input_tokens < 0:
                raise ValueError
            cost = Cost(
                input_tokens * PRICE_USD_PER_MILLION_INPUT_TOKENS / 1_000_000, "USD", "estimated"
            )
        metadata = dict(
            model=result["model"],
            request_id=request_id,
            input_tokens=input_tokens,
            output_tokens=usage.get("output_tokens"),
            provider_passes=usage.get("passes"),
            latency_seconds=latency,
            cost=cost,
            truncated=result["truncated"],
        )
        # Usage survives truncation, but partial answers must never become usable spans.
        if result["truncated"]:
            return ExtractionResult(**metadata)
        answers = result["answers"]
        if not isinstance(answers, dict) or set(answers) != {c.name for c in policy.categories}:
            raise ValueError
        spans = []
        confidences = []
        for category in policy.categories:
            answer = answers[category.name]
            if answer["type"] != "list":
                raise ValueError
            values, offsets = answer["value"], answer["spans"]
            if not isinstance(values, list) or not isinstance(offsets, list):
                raise ValueError
            score = answer["confidence"]
            if isinstance(score, bool) or not isinstance(score, int | float):
                raise ValueError
            provenance = ScoreProvenance(
                "field_confidence",
                "provider_list_answer_confidence",
                float(score),
                request_id=request_id,
                field=category.name,
            )
            confidences.append((category.name, float(score)))
            if any(not isinstance(value, str) or not value for value in values):
                raise ValueError
            expected_values = set(values)
            grounded_values = set()
            # Clairic may return unique values but all occurrence spans. Ground each
            # supplied span without assuming positional alignment or searching for offsets.
            for interval in offsets:
                if not isinstance(interval, list) or len(interval) != 2:
                    raise ValueError
                start, end = interval
                span = Span(start, end, category.name, float(score), "exact", provenance)
                if end > len(text) or text[start:end] not in expected_values:
                    raise ValueError
                grounded_values.add(text[start:end])
                spans.append(span)
            if grounded_values != expected_values:
                raise ValueError
        return ExtractionResult(
            spans=tuple(spans), field_confidences=tuple(confidences), **metadata
        )
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        raise BackendError("Invalid or incomplete Clairic extraction response") from None


class ClairicBackend:
    """One hosted request, zero retries. Cost is a dated input-token estimate."""

    capabilities = BackendCapabilities("clairic", True, "field_confidence")

    def __init__(
        self,
        *,
        account_id: str | None = None,
        api_key: str | None = None,
        allow_offsite: bool = False,
        timeout_seconds: float = 30.0,
        transport: "httpx.AsyncBaseTransport | None" = None,
    ) -> None:
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("Timeout must be positive and finite")
        self.allow_offsite = allow_offsite
        self.timeout_seconds = timeout_seconds
        self._account_id = (
            account_id if account_id is not None else os.getenv("CLOUDFLARE_ACCOUNT_ID")
        )
        self._api_key = (
            api_key
            if api_key is not None
            else (os.getenv("CLOUDFLARE_AUTH_TOKEN") or os.getenv("CLOUDFLARE_API_KEY"))
        )
        self._transport = transport

    async def extract(self, text: str, policy: Policy) -> ExtractionResult:
        if not self.allow_offsite:
            raise OffsiteNotAllowed("Clairic requires allow_offsite=True before sending text")
        if not self._api_key or not self._account_id:
            raise BackendError(
                "Cloudflare token and account ID are required", request_started=False
            )
        if not re.fullmatch(r"[0-9a-fA-F]{32}", self._account_id):
            raise BackendError("Invalid Cloudflare account ID format", request_started=False)
        if not text:
            raise BackendError("Clairic requires nonempty source text", request_started=False)
        try:
            import httpx
        except ImportError:
            raise BackendError(
                "Install pii-joe[clairic] to use Clairic", request_started=False
            ) from None
        payload = build_request(text, policy)
        endpoint = (
            f"https://api.cloudflare.com/client/v4/accounts/{self._account_id}/ai/run/{MODEL}"
        )
        tick = time.perf_counter()
        async with httpx.AsyncClient(
            timeout=self.timeout_seconds,
            transport=self._transport,
            follow_redirects=False,
        ) as client:
            try:
                response = await client.post(
                    endpoint,
                    json=payload,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                )
            except httpx.TimeoutException:
                raise BackendError("Clairic timeout (one attempt, no retries)") from None
            except httpx.RequestError:
                raise BackendError("Clairic transport failure (one attempt, no retries)") from None
        if response.status_code != 200:
            raise BackendError(f"Clairic HTTP {response.status_code} (one attempt, no retries)")
        try:
            body = response.json()
        except ValueError:
            raise BackendError("Clairic returned invalid JSON") from None
        return normalize_response(
            body,
            text,
            policy,
            latency=time.perf_counter() - tick,
            request_id=response.headers.get("cf-ray"),
        )
