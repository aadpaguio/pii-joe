#!/usr/bin/env python3
"""Opt-in, three-request probe on authored content only; never loads .env on import."""

import argparse
import asyncio
import hashlib
import json
import os
import platform
import time
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

from dotenv import load_dotenv

from pii_joe import Policy
from pii_joe.backends import OpenRouterDecisionBackend
from pii_joe.backends.jev import ENDPOINT, build_request

ROOT = Path(__file__).resolve().parents[1]
CASES = (
    ("negative", "The kettle is warm. Please close the window."),
    ("email", "Reply to mira@example.test."),
    ("unicode", "🙂 Customer A\u0301da Vale can be reached at ada@example.test."),
)


async def run(args):
    import httpx

    load_dotenv(ROOT / ".env", override=False)
    if not os.environ.get("OPENROUTER_API_KEY"):
        raise SystemExit("OPENROUTER_API_KEY is missing")
    policy = Policy.default()
    records = []
    total_cost = 0.0
    for identifier, text in CASES:
        if total_cost >= args.stop_after_usd:
            raise SystemExit("Probe stopped at observed cost limit")
        captured = {}

        async def capture_response(response, captured=captured):
            await response.aread()
            if response.status_code == 200:
                captured.update(response.json())

        # A recording transport wraps httpx's transport to retain ONLY JSON response bodies.
        class RecordingTransport(httpx.AsyncBaseTransport):
            def __init__(self):
                self.inner = httpx.AsyncHTTPTransport(retries=0)

            async def handle_async_request(self, request):
                response = await self.inner.handle_async_request(request)
                await capture_response(response)
                return response

            async def aclose(self):
                await self.inner.aclose()

        backend = OpenRouterDecisionBackend(
            model=args.model,
            allow_offsite=True,
            transport=RecordingTransport(),
        )
        payload = build_request(args.model, text, 0, len(text), policy, "both")
        started = time.perf_counter()
        result = await backend.decide(text, 0, len(text), policy)
        if result.cost.amount is None:
            raise SystemExit("Missing usage.cost; stopping before any further requests")
        total_cost += result.cost.amount
        records.append(
            {
                "case": identifier,
                "request": payload,
                "response": captured,
                "latency_seconds": time.perf_counter() - started,
                "request_sha256": hashlib.sha256(
                    json.dumps(payload, sort_keys=True).encode()
                ).hexdigest(),
            }
        )
        print(
            f"{identifier}: p_yes={result.p_yes}, choice={result.choice}, "
            f"cost_usd={result.cost.amount:.8f}"
        )
    artifact = {
        "checked_at": datetime.now(UTC).isoformat(),
        "endpoint": ENDPOINT,
        "python": platform.python_version(),
        "httpx": version("httpx"),
        "attempts": len(records),
        "retries": 0,
        "total_cost_usd": total_cost,
        "content_source": "authored synthetic text only",
        "records": records,
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(artifact, indent=2, ensure_ascii=False) + "\n")
    print(f"Saved {len(records)} requests; observed total USD {total_cost:.8f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-offsite", action="store_true", required=True)
    parser.add_argument("--model", default="typesafe/jev-1.13")
    parser.add_argument(
        "--stop-after-usd",
        type=float,
        default=0.01,
        help="Stop before the next request once observed cost reaches this value; "
        "not a provider-enforced spending cap",
    )
    parser.add_argument("--output", default="results/openrouter-probe.json")
    args = parser.parse_args()
    if not 0 < args.stop_after_usd <= 0.01:
        parser.error("Cost stop must be in (0, 0.01] USD")
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
