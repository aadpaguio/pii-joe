"""Replay authored Clairic evidence offline; makes no inference requests."""

import json
from pathlib import Path

from pii_joe import ExtractionDetector, Policy, redact, restore
from pii_joe.backends import BackendCapabilities, ExtractionResult
from pii_joe.backends.clairic import normalize_response

fixture = Path(__file__).resolve().parents[1] / "tests/fixtures/clairic/clairic-probe.json"
record = json.loads(fixture.read_text())["records"][1]


class ReplayBackend:
    capabilities = BackendCapabilities("clairic-fixture-replay", False, "field_confidence")

    async def extract(self, text: str, policy: Policy) -> ExtractionResult:
        if text != record["request"]["state"]:
            raise ValueError("Replay supports only its authored fixture text")
        return normalize_response(record["response"], text, policy)


text = record["request"]["state"]
detection = ExtractionDetector(ReplayBackend()).detect(text, Policy.default())
redaction = redact(detection)
print(redaction.text)
print(f"{len(detection.spans)} Exact span; source: {detection.spans[0].provenance.source}")
assert restore(redaction.text, redaction) == text
assert detection.calls == 1
assert not any(request.offsite_original_characters for request in detection.requests)
