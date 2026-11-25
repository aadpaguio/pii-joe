"""Clairic lists through OpenRouter Extractions, validated against captured live responses."""

import math
import os
import time
from typing import TYPE_CHECKING, Any

from ..policy import Policy
from ..types import Cost, ScoreProvenance, Span
from .base import BackendCapabilities, BackendError, ExtractionResult, OffsiteNotAllowed

if TYPE_CHECKING:
    import httpx

ENDPOINT = "https://openrouter.ai/api/alpha/extractions"
DEFAULT_MODEL = "cloudflare/clairic"


def build_request(text: str, policy: Policy, *, model: str = DEFAULT_MODEL) -> dict[str, Any]:
    if not text:
        raise ValueError("Clairic requires nonempty source text")
    return {
        "model": model,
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
    result: Any, text: str, policy: Policy, *, latency: float = 0.0
) -> ExtractionResult:
    try:
        if not isinstance(result, dict) or result.get("error"):
            raise ValueError
        if not isinstance(result["model"], str) or not result["model"]:
            raise ValueError
        if type(result["truncated"]) is not bool:
            raise ValueError
        request_id = result.get("id")
        if request_id is not None and not isinstance(request_id, str):
            raise ValueError
        usage = result.get("usage", {})
        input_tokens = usage.get("input_tokens")
        if input_tokens is not None and (type(input_tokens) is not int or input_tokens < 0):
            raise ValueError
        cost = Cost()
        if usage.get("cost") is not None:
            amount = usage["cost"]
            if isinstance(amount, bool) or not isinstance(amount, int | float):
                raise ValueError
            if not math.isfinite(amount) or amount < 0:
                raise ValueError
            cost = Cost(float(amount), "USD", "measured")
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
        field_scores = []
        for category in policy.categories:
            answer = answers[category.name]
            if answer["type"] != "list":
                raise ValueError
            # Perplexity sends a null list for "nothing found" and omits spans and
            # confidences when a list is empty. A guess is never read.
            values = [] if answer["value"] is None else answer["value"]
            missing: list[Any] | None = [] if values == [] else None
            offsets = answer.get("spans", missing)
            scores = answer.get("confidences", missing)
            if not all(isinstance(items, list) for items in (values, offsets, scores)):
                raise ValueError
            if not len(values) == len(offsets) == len(scores):
                raise ValueError
            # Field-level confidence is optional metadata; Liquid's d1.2 does not send it.
            if "confidence" in answer:
                field_scores.append((category.name, _score(answer["confidence"])))
            for value, interval, score in zip(values, offsets, scores, strict=True):
                if not isinstance(value, str) or not value:
                    raise ValueError
                if not isinstance(interval, list) or len(interval) != 2:
                    raise ValueError
                start, end = interval
                if end > len(text) or text[start:end] != value:
                    raise ValueError
                provenance = ScoreProvenance(
                    "item_confidence",
                    "provider_list_item_confidence",
                    _score(score),
                    request_id=request_id,
                    field=category.name,
                )
                spans.append(Span(start, end, category.name, _score(score), "exact", provenance))
        return ExtractionResult(
            spans=tuple(spans), field_confidences=tuple(field_scores), **metadata
        )
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        raise BackendError("Invalid or incomplete Clairic extraction response") from None


def _score(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError
    return float(value)


class ClairicBackend:
    """One OpenRouter request, zero retries. Cost is OpenRouter's reported USD."""

    capabilities = BackendCapabilities("clairic", True, "item_confidence")

    def __init__(
        self,
        *,
        model: str = DEFAULT_MODEL,
        api_key: str | None = None,
        allow_offsite: bool = False,
        timeout_seconds: float = 30.0,
        max_window_characters: int | None = None,
        transport: "httpx.AsyncBaseTransport | None" = None,
    ) -> None:
        if not model or not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("Model and positive finite timeout are required")
        self.model = model
        self.allow_offsite = allow_offsite
        self.timeout_seconds = timeout_seconds
        self.capabilities = BackendCapabilities(
            "clairic", True, "item_confidence", max_window_characters=max_window_characters
        )
        self._api_key = api_key if api_key is not None else os.getenv("OPENROUTER_API_KEY")
        self._transport = transport

    async def extract(self, text: str, policy: Policy) -> ExtractionResult:
        if not self.allow_offsite:
            raise OffsiteNotAllowed("Clairic requires allow_offsite=True before sending text")
        if not self._api_key:
            raise BackendError("OPENROUTER_API_KEY is required", request_started=False)
        if not text:
            raise BackendError("Clairic requires nonempty source text", request_started=False)
        try:
            import httpx
        except ImportError:
            raise BackendError(
                "Install pii-joe[clairic] to use Clairic", request_started=False
            ) from None
        payload = build_request(text, policy, model=self.model)
        tick = time.perf_counter()
        async with httpx.AsyncClient(
            timeout=self.timeout_seconds,
            transport=self._transport,
            follow_redirects=False,
        ) as client:
            try:
                response = await client.post(
                    ENDPOINT,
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
        return normalize_response(body, text, policy, latency=time.perf_counter() - tick)
