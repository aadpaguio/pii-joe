"""Normalized decision backend contract, independent of provider transport."""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Literal, Protocol

from ..policy import Policy
from ..types import Cost, probability

Question = Literal["presence", "category", "both"]


class BackendError(RuntimeError):
    """Sanitized backend failure. No response bodies, input text, or credentials."""


class OffsiteNotAllowed(BackendError):
    """Raised before any transport when offsite execution was not enabled."""


@dataclass(frozen=True)
class BackendCapabilities:
    name: str
    offsite: bool
    probability_source: str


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
        """Score a region in its context. Offsets address the supplied context."""
        ...
