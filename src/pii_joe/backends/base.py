"""Normalized decision backend contract, independent of provider transport."""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Literal, Protocol

from ..policy import Policy
from ..types import Cost, Span, probability

Question = Literal["presence", "category", "both"]


class BackendError(RuntimeError):
    """Sanitized failure; request_started=False identifies a pre-transport rejection."""

    def __init__(self, message: str, *, request_started: bool = True) -> None:
        super().__init__(message)
        self.request_started = request_started


class OffsiteNotAllowed(BackendError):
    """Raised before any transport when offsite execution was not enabled."""

    def __init__(self, message: str) -> None:
        super().__init__(message, request_started=False)


@dataclass(frozen=True)
class BackendCapabilities:
    name: str
    offsite: bool
    probability_source: str
    max_window_characters: int | None = None

    def __post_init__(self) -> None:
        if self.max_window_characters is not None and (
            type(self.max_window_characters) is not int or self.max_window_characters < 1
        ):
            raise ValueError("max_window_characters must be a positive integer or None")


@dataclass(frozen=True)
class DecisionResult:
    model: str
    p_yes: float | None = None
    choice: str | None = None
    probabilities: Mapping[str, float] = field(default_factory=dict)
    request_id: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost: Cost = field(default_factory=Cost)
    latency_seconds: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "probabilities", MappingProxyType(dict(self.probabilities)))
        if not self.model:
            raise ValueError("Returned model identity is required")
        if self.p_yes is not None:
            probability(self.p_yes)
        if self.choice is not None:
            if self.choice not in self.probabilities:
                raise ValueError("Choice is absent from probability vector")
            for score in self.probabilities.values():
                probability(score)
            if not math.isclose(sum(self.probabilities.values()), 1.0, abs_tol=0.01):
                raise ValueError("Choice probabilities must sum approximately to one")
            if self.probabilities[self.choice] < max(self.probabilities.values()):
                raise ValueError("Choice must have maximum probability")
        elif self.probabilities:
            raise ValueError("Probability vector requires a choice")
        for count in (self.input_tokens, self.output_tokens):
            if count is not None and (type(count) is not int or count < 0):
                raise ValueError("Token usage must be nonnegative integers or unknown")
        if not math.isfinite(self.latency_seconds) or self.latency_seconds < 0:
            raise ValueError("Latency must be finite and nonnegative")


class DecisionBackend(Protocol):
    @property
    def capabilities(self) -> BackendCapabilities: ...

    async def decide(
        self, context: str, start: int, end: int, policy: Policy, *, question: Question
    ) -> DecisionResult:
        """One request, no hidden retries. Offsets address the supplied context.

        Pre-transport failures use BackendError(request_started=False). Other failures
        conservatively count as attempts that may have reached the execution endpoint.
        """
        ...


@dataclass(frozen=True)
class ExtractionResult:
    """Normalized spans address submitted text; truncated results must not be consumed."""

    model: str
    spans: tuple["Span", ...] = ()
    field_confidences: tuple[tuple[str, float], ...] = ()
    request_id: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    provider_passes: int | None = None
    cost: Cost = field(default_factory=Cost)
    latency_seconds: float = 0.0
    truncated: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "spans", tuple(self.spans))
        object.__setattr__(self, "field_confidences", tuple(self.field_confidences))
        if not self.model:
            raise ValueError("Returned model identity is required")
        for count in (self.input_tokens, self.output_tokens, self.provider_passes):
            if count is not None and (type(count) is not int or count < 0):
                raise ValueError("Usage must be nonnegative integers or unknown")
        for _, score in self.field_confidences:
            probability(score)
        if not math.isfinite(self.latency_seconds) or self.latency_seconds < 0:
            raise ValueError("Latency must be finite and nonnegative")
        if type(self.truncated) is not bool:
            raise ValueError("Truncation must be explicit boolean")
        if self.truncated and self.spans:
            raise ValueError("Truncated results cannot expose usable spans")


class ExtractionBackend(Protocol):
    @property
    def capabilities(self) -> BackendCapabilities: ...

    async def extract(self, text: str, policy: Policy) -> ExtractionResult:
        """One request with zero hidden retries. Explicitly flag truncation or fail.

        Return Exact spans with submitted Python-string indices. Reject ungrounded
        values, incomplete fields, and missing/malformed scores before returning.
        """
        ...
