"""Cloudflare Workers AI transport for the Clef decision models (System One API).

Same questions and response validation as the Jev backend; only the endpoint,
credentials and cost accounting differ. Save as src/pii_joe/backends/clef.py.
"""

import math
import os
import time
from typing import TYPE_CHECKING, Any, cast

from ..policy import Policy
from ..types import Cost
from .base import (
    BackendCapabilities,
    BackendError,
    DecisionResult,
    OffsiteNotAllowed,
    Question,
)
from .jev import build_request, normalize_response

if TYPE_CHECKING:
    import httpx

ENDPOINT = "https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{model}"
# Third-party-reported Workers AI price for @cf/cloudflare/clef; verify on Cloudflare's
# pricing page. Use 0.038 for clef-flash.
DEFAULT_USD_PER_MILLION_INPUT = 0.24


class ClefDecisionBackend:
    """One HTTP request per decide(), zero retries; explicit hosted execution consent.

    Reads CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_AUTH_TOKEN (or CLOUDFLARE_API_KEY) from the
    environment, like the Clairic backend. Cost is an ESTIMATE from input tokens.
    """

    capabilities = BackendCapabilities("cloudflare", True, "noul_and_choice_probabilities")

    def __init__(
        self,
        *,
        model: str = "@cf/cloudflare/clef",
        usd_per_million_input: float = DEFAULT_USD_PER_MILLION_INPUT,
        account_id: str | None = None,
        api_token: str | None = None,
        allow_offsite: bool = False,
        timeout_seconds: float = 30.0,
        transport: "httpx.AsyncBaseTransport | None" = None,
    ) -> None:
        if not model or not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("Model and positive finite timeout are required")
        if not math.isfinite(usd_per_million_input) or usd_per_million_input < 0:
            raise ValueError("Price must be a finite non-negative number")
        self.model = model
        self.usd_per_million_input = usd_per_million_input
        self.allow_offsite = allow_offsite
        self.timeout_seconds = timeout_seconds
        self._account_id = account_id or os.environ.get("CLOUDFLARE_ACCOUNT_ID")
        self._api_token = (
            api_token
            or os.environ.get("CLOUDFLARE_AUTH_TOKEN")
            or os.environ.get("CLOUDFLARE_API_KEY")
        )
        self._transport = transport

    async def decide(
        self, context: str, start: int, end: int, policy: Policy, *, question: Question = "both"
    ) -> DecisionResult:
        if not self.allow_offsite:
            raise OffsiteNotAllowed("Cloudflare requires allow_offsite=True before sending text")
        if not self._account_id or not self._api_token:
            raise BackendError(
                "CLOUDFLARE_ACCOUNT_ID and a Cloudflare token are not configured",
                request_started=False,
            )
        # Cloudflare's example passes the short name ("clef") in the body as well.
        short_name = self.model.rsplit("/", 1)[-1]
        payload = build_request(short_name, context, start, end, policy, question)
        try:
            import httpx
        except ImportError:
            raise BackendError(
                "Install pii-joe[clairic] to use this backend", request_started=False
            ) from None
        url = ENDPOINT.format(account_id=self._account_id, model=self.model)
        started = time.perf_counter()
        async with httpx.AsyncClient(
            timeout=self.timeout_seconds, transport=self._transport, follow_redirects=False
        ) as client:
            try:
                response = await client.post(
                    url, json=payload, headers={"Authorization": f"Bearer {self._api_token}"}
                )
            except httpx.TimeoutException:
                raise BackendError("Cloudflare timeout (one attempt, no retries)") from None
            except httpx.RequestError:
                raise BackendError(
                    "Cloudflare transport failure (one attempt, no retries)"
                ) from None
        if response.status_code != 200:
            raise BackendError(f"Cloudflare HTTP {response.status_code} (one attempt, no retries)")
        try:
            body = response.json()
        except ValueError:
            raise BackendError("Cloudflare returned invalid JSON") from None
        # Workers AI's REST API may wrap the model output as {"result": ..., "success": ...}.
        if isinstance(body, dict) and "result" in body:
            if body.get("success") is False or body.get("errors"):
                raise BackendError("Cloudflare reported an error")
            body = body["result"]
        result = normalize_response(
            cast(Any, body), policy, question, time.perf_counter() - started
        )
        # Estimate cost from input tokens; unknown usage stays an unknown Cost so the budget
        # stops the run instead of silently treating it as free.
        tokens = result.input_tokens
        cost = Cost()
        if isinstance(tokens, int) and not isinstance(tokens, bool) and tokens >= 0:
            cost = Cost(tokens * self.usd_per_million_input / 1_000_000, "USD", "estimated")
        return DecisionResult(
            model=result.model,
            p_yes=result.p_yes,
            choice=result.choice,
            probabilities=result.probabilities,
            request_id=result.request_id,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            cost=cost,
            latency_seconds=result.latency_seconds,
        )