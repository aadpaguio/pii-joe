"""Shared values use Python string indices with exclusive ends."""

import math
from dataclasses import dataclass, field
from typing import Literal

Precision = Literal["exact", "enclosing"]


def probability(value: float) -> None:
    if isinstance(value, bool) or not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError("Probability must be finite and in [0, 1]")


@dataclass(frozen=True)
class ScoreProvenance:
    source: str
    event: str
    raw_score: float
    calibration_version: str | None = None
    request_id: str | None = None
    field: str | None = None
    propagated: bool = False
    request_ordinal: int | None = None

    def __post_init__(self) -> None:
        probability(self.raw_score)
        if not self.source.strip() or not self.event.strip():
            raise ValueError("Score source and event are required")


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    category: str
    probability: float
    precision: Precision
    provenance: ScoreProvenance

    def __post_init__(self) -> None:
        if type(self.start) is not int or type(self.end) is not int:
            raise ValueError("Offsets must be integers")
        if not 0 <= self.start < self.end:
            raise ValueError("Span requires 0 <= start < end")
        if not self.category.strip():
            raise ValueError("Span requires a Category")
        probability(self.probability)
        if self.precision not in ("exact", "enclosing"):
            raise ValueError("Precision must be exact or enclosing")


@dataclass(frozen=True)
class Cost:
    amount: float | None = None
    currency: str | None = None
    status: Literal["unknown", "measured", "estimated"] = "unknown"

    def __post_init__(self) -> None:
        if self.status not in ("unknown", "measured", "estimated"):
            raise ValueError("Invalid cost status")
        if self.status == "unknown":
            if self.amount is not None or self.currency is not None:
                raise ValueError("Unknown cost cannot have an amount or currency")
        elif (
            self.amount is None
            or not math.isfinite(self.amount)
            or self.amount < 0
            or not self.currency
            or not self.currency.strip()
        ):
            raise ValueError("Known cost requires nonnegative amount and currency")


@dataclass(frozen=True)
class Detection:
    text: str = field(repr=False)
    spans: tuple[Span, ...] = ()
    latency_seconds: float = 0.0
    cost: Cost = field(default_factory=Cost)
    calls: int = 0
    offsite: bool = False
    backend: str | None = None
    run_id: str | None = None
    requests: tuple["RequestRecord", ...] = ()
    settings: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "spans", tuple(self.spans))
        object.__setattr__(self, "requests", tuple(self.requests))
        object.__setattr__(self, "settings", tuple(self.settings))
        if any(span.end > len(self.text) for span in self.spans):
            raise ValueError("Span extends beyond original text")
        if not math.isfinite(self.latency_seconds) or self.latency_seconds < 0:
            raise ValueError("Latency must be finite and nonnegative")
        if type(self.calls) is not int or self.calls < 0:
            raise ValueError("Calls must be a nonnegative integer")


@dataclass(frozen=True)
class RequestRecord:
    """Text-free ledger of one started backend invocation (one request, zero retries)."""

    ordinal: int
    question: Literal["presence", "category", "both", "extraction"]
    region: tuple[int, int]
    context: tuple[int, int]
    visible_intervals: tuple[tuple[int, int], ...]
    submitted_characters: int
    offsite: bool
    status: Literal["started", "success", "failed", "cancelled", "not_sent"] = "started"
    model: str | None = None
    request_id: str | None = None
    p_yes: float | None = None
    choice: str | None = None
    probabilities: tuple[tuple[str, float], ...] = ()
    cost: Cost = field(default_factory=Cost)
    latency_seconds: float = 0.0
    input_tokens: int | None = None
    output_tokens: int | None = None
    provider_passes: int | None = None
    field_confidences: tuple[tuple[str, float], ...] = ()
    extracted_spans: tuple[Span, ...] = ()

    @property
    def original_characters(self) -> int:
        return sum(end - start for start, end in self.visible_intervals)

    @property
    def offsite_original_characters(self) -> int:
        """Conservative transmission count, excluding explicit pre-transport failures."""
        return self.original_characters if self.offsite and self.status != "not_sent" else 0
