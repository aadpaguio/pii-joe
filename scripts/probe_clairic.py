#!/usr/bin/env python3
"""Opt-in OpenRouter extraction contract probe on four authored texts, with no retries."""

import argparse
import asyncio
import json
import os
import time
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

from dotenv import load_dotenv

from pii_joe import Policy
from pii_joe.backends.clairic import DEFAULT_MODEL, ENDPOINT, build_request

ROOT = Path(__file__).resolve().parents[1]
CASES = (
    ("negative", "The kettle is warm. Please close the window."),
    ("singleton", "Customer email: mira@example.test."),
    ("unicode_multi", "🙂 Áda Vale uses ada@example.test and backup@example.test."),
    ("repeated", "repeat@example.test was recorded twice: repeat@example.test."),
)


async def run(args):
    import httpx

    load_dotenv(ROOT / ".env", override=False)
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise SystemExit("OPENROUTER_API_KEY is required")
    policy = Policy.default()
    artifact = {
        "checked_at": datetime.now(UTC).isoformat(),
        "endpoint": ENDPOINT,
        "model": args.model,
        "httpx": version("httpx"),
        "retries": 0,
        "records": [],
        "content_source": "authored synthetic text only",
        "cost_status": "provider-reported USD",
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    total = 0.0
    async with httpx.AsyncClient(timeout=60, follow_redirects=False) as client:
        for identifier, text in CASES:
            if total >= 0.01:
                raise SystemExit("Observed cost reached stop limit")
            payload = build_request(text, policy, model=args.model)
            record = {"case": identifier, "request": payload}
            artifact["records"].append(record)
            started = time.perf_counter()
            try:
                response = await client.post(
                    ENDPOINT, headers={"Authorization": f"Bearer {key}"}, json=payload
                )
                record["http_status"] = response.status_code
                body = response.json()
                # JSON body only: no request/response headers or keys.
                record["response"] = body
                if response.status_code != 200:
                    raise SystemExit(f"Extraction probe failed: HTTP {response.status_code}")
                if body.get("truncated") is not False:
                    raise SystemExit("Response truncated or missing truncation flag")
                cost = body.get("usage", {}).get("cost")
                if not isinstance(cost, int | float) or cost < 0:
                    raise SystemExit("Missing reported cost; stopping")
                total += cost
                print(f"{identifier}: provider={body.get('provider')} cost_usd={cost:.8f}")
            except httpx.RequestError:
                record["transport_error"] = True
                raise SystemExit("OpenRouter transport failed (one attempt; no retries)") from None
            finally:
                record["latency_seconds"] = time.perf_counter() - started
                artifact["attempts"] = len(artifact["records"])
                artifact["total_usd"] = total
                output.write_text(json.dumps(artifact, indent=2, ensure_ascii=False) + "\n")
    print(f"Saved {len(artifact['records'])} attempts; USD {total:.8f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-offsite", action="store_true", required=True)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--output", default="results/clairic-probe.json")
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
