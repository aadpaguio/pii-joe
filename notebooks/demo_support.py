"""Offline setup for the beginner notebook; provider plumbing lives here."""

import json
from pathlib import Path

from pii_joe import Detection, ExtractionDetector, Policy, redact
from pii_joe.backends import BackendCapabilities, BackendError, ExtractionResult
from pii_joe.backends.clairic import normalize_response

_ROOT = Path(__file__).resolve().parents[1]
_record = json.loads((_ROOT / "tests/fixtures/clairic/clairic-probe.json").read_text())["records"][
    1
]
text: str = _record["request"]["state"]


class _RecordedClairic:
    capabilities = BackendCapabilities("offline-example", False, "field_confidence")

    def __init__(self) -> None:
        self.calls = 0

    async def extract(self, submitted: str, policy: Policy) -> ExtractionResult:
        if submitted != text:
            raise BackendError(
                "This offline demo supports only the bundled example text", request_started=False
            )
        self.calls += 1
        return normalize_response(_record["response"], submitted, policy)


detector = ExtractionDetector(_RecordedClairic())


def threshold_slider(detection: Detection):
    """A display-only control: every update uses the same stored Detection."""
    import ipywidgets as widgets

    def preview(threshold: float) -> None:
        print(redact(detection, threshold=threshold).text)

    return widgets.interactive(
        preview,
        threshold=widgets.FloatSlider(value=0.5, min=0, max=1, step=0.05, description="Threshold"),
    )
