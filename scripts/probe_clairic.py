#!/usr/bin/env python3
"""Opt-in Clairic contract probe on three authored texts, with no retries."""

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

ROOT = Path(__file__).resolve().parents[1]
MODEL = "@cf/cloudflare/clairic"
CASES = (
    ("negative", "The kettle is warm. Please close the window."),
    ("singleton", "Customer email: mira@example.test."),
    ("unicode_multi", "🙂 A\u0301da Vale uses ada@example.test and backup@example.test."),
)


async def run(args):
    import httpx

    load_dotenv(ROOT / ".env", override=False)
    key = os.environ.get("CLOUDFLARE_AUTH_TOKEN") or os.environ.get("CLOUDFLARE_API_KEY")
    account = os.environ.get("CLOUDFLARE_ACCOUNT_ID")
    if not key or not account:
        raise SystemExit("Cloudflare API token and CLOUDFLARE_ACCOUNT_ID are required")
    endpoint = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{MODEL}"
    policy = Policy.default()
    artifact = {
        "checked_at": datetime.now(UTC).isoformat(),
        "endpoint_template": "https://api.cloudflare.com/client/v4/accounts/{ACCOUNT_ID}/ai/run/"
        + MODEL,
        "httpx": version("httpx"),
        "retries": 0,
        "records": [],
        "content_source": "authored synthetic text only",
        "cost_status": "estimated from reported input tokens; free allocation not applied",
        "price_usd_per_million_input_tokens": 0.10,
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    estimated_total = 0.0
    async with httpx.AsyncClient(timeout=30, follow_redirects=False) as client:
        for identifier, text in CASES:
            if estimated_total >= 0.01:
                raise SystemExit("Observed estimated cost reached stop limit")
            payload = {
                "model": "clairic",
                "state": text,
                "fields": {
                    c.name: {
                        "type": "list",
                        "items": "text",
                        "instructions": (
                            "Extract every matching value copied exactly from the source. "
                            + c.description
                        ),
                    }
                    for c in policy.categories
                },
            }
            record = {"case": identifier, "request": payload}
            artifact["records"].append(record)
            started = time.perf_counter()
            try:
                response = await client.post(
                    endpoint,
                    headers={"Authorization": f"Bearer {key}"},
                    json=payload,
                )
                record["http_status"] = response.status_code
                body = response.json()
                # JSON body only: no request/response headers, tokens, or account IDs.
                record["response"] = body
                if response.status_code != 200 or body.get("success") is not True:
                    raise SystemExit(f"Clairic probe failed: HTTP {response.status_code}")
                result = body["result"]
                if result.get("truncated") is not False:
                    raise SystemExit("Clairic response truncated or missing truncation flag")
                tokens = result.get("usage", {}).get("input_tokens")
                if type(tokens) is not int or tokens < 0:
                    raise SystemExit("Missing input token usage; stopping")
                estimated_total += tokens * 0.10 / 1_000_000
                print(
                    f"{identifier}: input_tokens={tokens}, "
                    f"passes={result.get('usage', {}).get('passes')}, "
                    f"estimated_usd={tokens * 0.10 / 1_000_000:.8f}"
                )
            except httpx.RequestError:
                record["transport_error"] = True
                raise SystemExit("Cloudflare transport failed (one attempt; no retries)") from None
            finally:
                record["latency_seconds"] = time.perf_counter() - started
                artifact["attempts"] = len(artifact["records"])
                artifact["estimated_total_usd"] = estimated_total
                output.write_text(json.dumps(artifact, indent=2, ensure_ascii=False) + "\n")
    print(f"Saved {len(artifact['records'])} attempts; estimated USD {estimated_total:.8f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-offsite", action="store_true", required=True)
    parser.add_argument("--output", default="results/clairic-probe.json")
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
