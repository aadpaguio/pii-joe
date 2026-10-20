"""Bounded, text-free paired pilot execution and reporting helpers."""

import math
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from statistics import median
from typing import Any

from ..backends import (
    BackendError,
    DecisionBackend,
    DecisionResult,
    ExtractionBackend,
    ExtractionResult,
)
from ..backends.base import Question
from ..detectors import DecisionFailure, Detector, ExtractionFailure
from ..policy import Policy
from ..types import Cost
from .datasets import Document
from .metrics import character_counts, exposure, ratio, size


@dataclass
class Budget:
    max_calls: int = 400
    stop_after_usd: float = 0.05
    attempts: int = 0
    observed_usd: float = 0.0
    stopped: str | None = None

    def __post_init__(self) -> None:
        if type(self.max_calls) is not int or self.max_calls < 1:
            raise ValueError("Positive request budget required")
        if not math.isfinite(self.stop_after_usd) or self.stop_after_usd <= 0:
            raise ValueError("Positive finite cost stop required")

    def reserve(self) -> None:
        if (
            self.stopped
            or self.attempts >= self.max_calls
            or self.observed_usd >= self.stop_after_usd
        ):
            self.stopped = self.stopped or "global request or observed cost budget reached"
            raise BackendError(
                "Global pilot budget stopped before transport", request_started=False
            )
        self.attempts += 1

    def observe(self, cost: Cost) -> None:
        if cost.amount is None or cost.currency != "USD":
            self.stopped = "unknown or non-USD usage; no further requests"
        else:
            self.observed_usd += cost.amount
            if self.observed_usd >= self.stop_after_usd:
                self.stopped = "observed cost stop reached"

    def failure(self, error: BaseException) -> None:
        if isinstance(error, BackendError) and not error.request_started:
            self.attempts -= 1
        self.stopped = (
            self.stopped or "backend failure with unresolved billing; no further requests"
        )


class BudgetedDecision:
    def __init__(self, backend: DecisionBackend, budget: Budget) -> None:
        self.backend, self.budget = backend, budget
        self.capabilities = backend.capabilities

    async def decide(
        self, context: str, start: int, end: int, policy: Policy, *, question: Question
    ) -> DecisionResult:
        self.budget.reserve()
        try:
            result = await self.backend.decide(context, start, end, policy, question=question)
        except BaseException as error:
            self.budget.failure(error)
            raise
        self.budget.observe(result.cost)
        return result


class BudgetedExtraction:
    def __init__(self, backend: ExtractionBackend, budget: Budget) -> None:
        self.backend, self.budget = backend, budget
        self.capabilities = backend.capabilities

    async def extract(self, text: str, policy: Policy) -> ExtractionResult:
        self.budget.reserve()
        try:
            result = await self.backend.extract(text, policy)
        except BaseException as error:
            self.budget.failure(error)
            raise
        self.budget.observe(result.cost)
        return result


async def evaluate_document(
    document: Document, detector: Detector, policy: Policy, thresholds: Sequence[float]
) -> dict[str, Any]:
    tick = time.perf_counter()
    try:
        detection = await detector.adetect(document.text, policy, propagate=True)
    except (DecisionFailure, ExtractionFailure) as error:
        return {
            "status": "failed",
            "error": str(error),
            "requests": [asdict(record) for record in error.requests],
            "exposure": exposure(document, error.requests),
            "latency_seconds": time.perf_counter() - tick,
        }
    return {
        "status": "success",
        "spans": [asdict(span) for span in detection.spans],
        "requests": [asdict(record) for record in detection.requests],
        "settings": dict(detection.settings),
        "latency_seconds": detection.latency_seconds,
        "cost": asdict(detection.cost),
        "exposure": exposure(document, detection.requests),
        "curves": {
            f"{threshold:.2f}": character_counts(document, detection, threshold).metrics()
            for threshold in thresholds
        },
    }


def summarize(documents: Sequence[Document], rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    methods = ("decision", "extraction")
    success = {
        method: {
            row["document_id"]
            for row in rows
            if row["method"] == method and row["status"] == "success"
        }
        for method in methods
    }
    paired = success["decision"] & success["extraction"]
    paired_documents = [doc for doc in documents if doc.id in paired]
    summary: dict[str, Any] = {
        "requested_documents": len(documents),
        "completed_cells": len(rows),
        "paired_successful_documents": len(paired),
        "paired_ids": sorted(paired),
        "methods": {},
        "scorable_gold_characters": sum(
            size((s.start, s.end) for s in doc.gold_spans) for doc in paired_documents
        ),
        "excluded_characters": sum(size(doc.excluded) for doc in paired_documents),
    }
    for method in methods:
        all_rows = [row for row in rows if row["method"] == method]
        paired_rows = [row for row in all_rows if row["document_id"] in paired]
        curves = {}
        if paired_rows:
            for threshold in paired_rows[0]["curves"]:
                counts = {
                    key: sum(row["curves"][threshold][key] for row in paired_rows)
                    for key in ("gold", "non_pii", "true_redacted", "excess_redacted")
                }
                curves[threshold] = {
                    **counts,
                    "character_recall": ratio(counts["true_redacted"], counts["gold"]),
                    "over_redaction": ratio(counts["excess_redacted"], counts["non_pii"]),
                }
        requests = [request for row in all_rows for request in row["requests"]]
        cost_groups: dict[str, float] = {}
        for request in requests:
            cost = request["cost"]
            if cost["amount"] is not None:
                key = cost["status"] + "_" + cost["currency"]
                cost_groups[key] = cost_groups.get(key, 0.0) + cost["amount"]
        latencies = sorted(row["latency_seconds"] for row in paired_rows)
        tx = sum(row["exposure"]["original_characters_transmitted"] for row in paired_rows)
        pii_tx = sum(row["exposure"]["gold_pii_characters_transmitted"] for row in paired_rows)
        summary["methods"][method] = {
            "successes": len(success[method]),
            "failures": sum(row["status"] == "failed" for row in all_rows),
            "missing": len(documents) - len(all_rows),
            "attempted_requests": sum(request["status"] != "not_sent" for request in requests),
            "cost_groups_all_attempts": cost_groups,
            "unknown_cost_attempts": sum(
                request["status"] != "not_sent" and request["cost"]["status"] == "unknown"
                for request in requests
            ),
            "provider_passes": sum(request["provider_passes"] or 0 for request in requests),
            "requests_with_unknown_passes": sum(
                request["provider_passes"] is None for request in requests
            ),
            "returned_models": sorted({r["model"] for r in requests if r["model"]}),
            "paired_curve": curves,
            "paired_latency_p50_seconds": median(latencies) if latencies else None,
            "paired_latency_p95_seconds": latencies[math.ceil(0.95 * len(latencies)) - 1]
            if latencies
            else None,
            "paired_offsite_requests": sum(
                row["exposure"]["offsite_requests"] for row in paired_rows
            ),
            "paired_original_characters_transmitted": tx,
            "paired_gold_pii_characters_transmitted": pii_tx,
            "paired_document_equivalents": ratio(
                tx, sum(len(doc.text) for doc in paired_documents)
            ),
            "paired_gold_pii_equivalents": ratio(pii_tx, summary["scorable_gold_characters"]),
        }
    return summary
