"""Sequential single-request extraction windows with source-mapped protection."""

import asyncio
import math
import time
from dataclasses import asdict, dataclass, replace

from ..backends.base import BackendError, ExtractionBackend, OffsiteNotAllowed
from ..offsets import Interval, protect_context, union_intervals
from ..policy import Policy
from ..propagation import propagate as propagate_exact
from ..types import Detection, RequestRecord, Span
from ._accounting import total_cost
from .base import Detector

DEFAULT_WINDOW_CHARACTERS = 4000


@dataclass(frozen=True)
class ExtractionConfig:
    window_characters: int | None = None
    overlap_characters: int = 512
    max_calls: int = 1000
    timeout_seconds: float = 30.0
    max_cost: float | None = None
    cost_currency: str = "USD"

    def __post_init__(self) -> None:
        if self.window_characters is not None and (
            type(self.window_characters) is not int or self.window_characters < 1
        ):
            raise ValueError("window_characters must be a positive integer or None")
        if type(self.max_calls) is not int or self.max_calls < 1:
            raise ValueError("max_calls must be a positive integer")
        if type(self.overlap_characters) is not int or self.overlap_characters < 0:
            raise ValueError("Overlap must be a nonnegative integer")
        if self.window_characters is not None and self.overlap_characters >= self.window_characters:
            raise ValueError("Overlap must be a nonnegative integer smaller than the window")
        if not math.isfinite(self.timeout_seconds) or self.timeout_seconds <= 0:
            raise ValueError("Timeout must be positive and finite")
        if self.max_cost is not None:
            if not math.isfinite(self.max_cost) or self.max_cost <= 0 or not self.cost_currency:
                raise ValueError("Cost stop requires positive finite amount and currency")


class ExtractionFailure(BackendError):
    """Incomplete extraction with a text-free attempted-request ledger."""

    def __init__(self, message: str, requests: tuple[RequestRecord, ...] = ()) -> None:
        super().__init__(
            message, request_started=any(record.status != "not_sent" for record in requests)
        )
        self.requests = requests


def _windows(length: int, size: int, overlap: int) -> tuple[Interval, ...]:
    intervals = []
    start = 0
    while start < length:
        end = min(length, start + size)
        intervals.append((start, end))
        if end == length:
            break
        start = end - overlap
    return tuple(intervals)


def _deduplicate(spans: list[Span]) -> tuple[Span, ...]:
    chosen: dict[tuple[int, int, str], Span] = {}
    # Prefer higher scores, then non-propagated evidence, then stable request order.
    for span in sorted(spans, key=lambda s: (-s.probability, s.provenance.propagated)):
        chosen.setdefault((span.start, span.end, span.category), span)
    return tuple(chosen[key] for key in sorted(chosen))


class ExtractionDetector(Detector):
    """One request for a fitting nonempty input; otherwise sequential overlapping windows.

    Character windows are explicit controls, not measured provider token limits.
    Truncation is rejected without retries; partial results are never returned as success.
    """

    def __init__(
        self,
        backend: ExtractionBackend | str = "liquid/d1.2",
        *,
        allow_offsite: bool = False,
        config: ExtractionConfig | None = None,
    ) -> None:
        if isinstance(backend, str):
            from ..backends.clairic import ClairicBackend

            model = "cloudflare/clairic" if backend == "clairic" else backend
            if "/" not in model:
                raise ValueError("Unknown extraction backend")
            backend = ClairicBackend(model=model, allow_offsite=allow_offsite)
        self.backend = backend
        self.allow_offsite = allow_offsite
        self.config = config or ExtractionConfig()

    async def adetect(self, text: str, policy: Policy, *, propagate: bool = True) -> Detection:
        started = time.perf_counter()
        offsite = self.backend.capabilities.offsite
        if offsite and not self.allow_offsite:
            raise OffsiteNotAllowed(
                "ExtractionDetector requires allow_offsite=True for this backend"
            )
        config = self.config
        window_size = (
            config.window_characters
            if config.window_characters is not None
            else (self.backend.capabilities.max_window_characters or DEFAULT_WINDOW_CHARACTERS)
        )
        if config.overlap_characters >= window_size:
            raise ValueError("Overlap must be a nonnegative integer smaller than the window")
        windows = _windows(len(text), window_size, config.overlap_characters)
        spans: list[Span] = []
        protected: tuple[Interval, ...] = ()
        ledger: list[RequestRecord] = []
        skipped = 0
        for window in windows:
            mapped = protect_context(text, window, protected)
            if not mapped.visible_intervals:
                skipped += 1
                continue
            if len(ledger) >= config.max_calls:
                raise ExtractionFailure(
                    "Request budget reached; extraction incomplete", tuple(ledger)
                )
            ordinal = len(ledger)
            tick = time.perf_counter()
            ledger.append(
                RequestRecord(
                    ordinal,
                    "extraction",
                    window,
                    window,
                    mapped.visible_intervals,
                    len(mapped.text),
                    offsite,
                )
            )
            try:
                async with asyncio.timeout(config.timeout_seconds):
                    result = await self.backend.extract(mapped.text, policy)
                ledger[-1] = replace(
                    ledger[-1],
                    model=result.model,
                    request_id=result.request_id,
                    cost=result.cost,
                    input_tokens=result.input_tokens,
                    output_tokens=result.output_tokens,
                    provider_passes=result.provider_passes,
                    field_confidences=result.field_confidences,
                )
                if result.truncated:
                    raise BackendError("Clairic response truncated; extraction incomplete")
                normalized = []
                categories = {category.name for category in policy.categories}
                for span in result.spans:
                    if span.precision != "exact" or span.category not in categories:
                        raise BackendError("Invalid normalized extraction span")
                    if mapped.is_protected_span(span.start, span.end):
                        continue
                    a, b = mapped.original_interval(span.start, span.end)
                    normalized.append(
                        replace(
                            span,
                            start=a,
                            end=b,
                            provenance=replace(span.provenance, request_ordinal=ordinal),
                        )
                    )
                ledger[-1] = replace(
                    ledger[-1],
                    status="success",
                    extracted_spans=tuple(normalized),
                    latency_seconds=time.perf_counter() - tick,
                )
            except asyncio.CancelledError:
                raise
            except Exception as error:
                not_sent = isinstance(error, BackendError) and not error.request_started
                ledger[-1] = replace(
                    ledger[-1],
                    status="not_sent" if not_sent else "failed",
                    latency_seconds=time.perf_counter() - tick,
                )
                raise ExtractionFailure(
                    "Extraction backend failed or returned invalid/incomplete spans",
                    tuple(ledger),
                ) from None
            spans.extend(normalized)
            # Internal protection always covers identical Exact values, even in the no-propagation
            # output ablation. It never treats a synthetic marker as original source text.
            protection = propagate_exact(Detection(text, _deduplicate(spans)))
            protected = union_intervals([(span.start, span.end) for span in protection.spans])
            if config.max_cost is not None:
                total = total_cost(tuple(ledger))
                if total.status == "unknown" or total.currency != config.cost_currency:
                    raise ExtractionFailure(
                        "Cost stop requires known same-currency usage", tuple(ledger)
                    )
                if total.amount is not None and total.amount >= config.max_cost:
                    raise ExtractionFailure("Observed cost stop reached", tuple(ledger))
        detection = Detection(
            text,
            _deduplicate(spans),
            latency_seconds=time.perf_counter() - started,
            cost=total_cost(tuple(ledger)),
            calls=len(ledger),
            offsite=offsite,
            backend=self.backend.capabilities.name,
            requests=tuple(ledger),
            settings=tuple(
                (key, str(window_size if key == "window_characters" else value))
                for key, value in asdict(config).items()
            )
            + (
                ("propagate", str(propagate)),
                ("planned_windows", str(len(windows))),
                ("skipped_protected_windows", str(skipped)),
            ),
        )
        return propagate_exact(detection) if propagate else detection
