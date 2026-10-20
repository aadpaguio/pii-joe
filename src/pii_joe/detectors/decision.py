"""Deterministic breadth-first bisection, independent of HTTP transport."""

import asyncio
import math
import re
import time
from dataclasses import asdict, dataclass, replace

from ..backends.base import (
    BackendError,
    DecisionBackend,
    DecisionResult,
    OffsiteNotAllowed,
    Question,
)
from ..offsets import Interval, protect_context
from ..policy import Policy
from ..propagation import propagate as propagate_exact
from ..types import Cost, Detection, RequestRecord, ScoreProvenance, Span, probability
from .base import Detector


@dataclass(frozen=True)
class DecisionConfig:
    pruning_threshold: float = 0.05
    leaf_words: int = 3
    dense_max_words: int = 8
    dense_threshold: float = 0.9
    concurrency: int = 4
    timeout_seconds: float = 30.0
    max_calls: int = 1000
    max_sentence_characters: int = 16000
    max_cost: float | None = None
    cost_currency: str = "USD"

    def __post_init__(self) -> None:
        probability(self.pruning_threshold)
        probability(self.dense_threshold)
        for name in (
            "leaf_words",
            "dense_max_words",
            "concurrency",
            "max_calls",
            "max_sentence_characters",
        ):
            value = getattr(self, name)
            if type(value) is not int or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if not math.isfinite(self.timeout_seconds) or self.timeout_seconds <= 0:
            raise ValueError("Timeout must be positive and finite")
        if self.max_cost is not None:
            if not math.isfinite(self.max_cost) or self.max_cost <= 0 or not self.cost_currency:
                raise ValueError("Cost stop requires positive finite amount and currency")


class DecisionFailure(BackendError):
    """Incomplete detection; retains attempted exposure/evidence without original text."""

    def __init__(self, message: str, requests: tuple[RequestRecord, ...] = ()) -> None:
        super().__init__(
            message, request_started=any(record.status != "not_sent" for record in requests)
        )
        self.requests = requests


def sentence_intervals(text: str) -> tuple[Interval, ...]:
    """Whitespace-run segmentation; never cut an unbroken email, URL, or number.

    Sentence punctuation at the end of a run or a newline ends a sentence. Common
    titles are exempt. This deterministic heuristic is not a linguistic tokenizer.
    Whitespace belongs to the preceding interval, including final whitespace.
    """
    words = list(re.finditer(r"\S+", text))
    intervals: list[Interval] = []
    cursor = 0
    titles = {"mr.", "mrs.", "ms.", "dr.", "prof.", "sr.", "jr.", "e.g.", "i.e."}
    for i, word in enumerate(words):
        next_start = words[i + 1].start() if i + 1 < len(words) else len(text)
        gap = text[word.end() : next_start]
        terminal = bool(re.search(r"""[.!?]["')\]]*$""", word.group()))
        if (terminal and word.group().lower() not in titles) or "\n" in gap or i == len(words) - 1:
            intervals.append((cursor, next_start))
            cursor = next_start
    return tuple(intervals)


def _word_count(text: str, interval: Interval) -> int:
    return len(re.findall(r"\S+", text[interval[0] : interval[1]]))


def _split(text: str, interval: Interval) -> tuple[Interval, Interval] | None:
    start, end = interval
    words = list(re.finditer(r"\S+", text[start:end]))
    boundaries = [start + word.start() for word in words[1:]]
    if not boundaries:
        return None
    middle = min(boundaries, key=lambda point: (abs(2 * point - start - end), point))
    return (start, middle), (middle, end)


@dataclass(frozen=True)
class _Node:
    region: Interval
    context: Interval
    dense_parent: Interval | None = None


def _cost(records: tuple[RequestRecord, ...]) -> Cost:
    if not records:
        return Cost(0.0, "USD", "measured")
    costs = [record.cost for record in records]
    if any(cost.status == "unknown" for cost in costs):
        return Cost()
    currencies = {cost.currency for cost in costs}
    if len(currencies) != 1:
        return Cost()
    amount = sum(cost.amount or 0 for cost in costs)
    if any(cost.status == "estimated" for cost in costs):
        return Cost(amount, costs[0].currency, "estimated")
    return Cost(amount, costs[0].currency, "measured")


class DecisionDetector(Detector):
    """Locate Enclosing spans using a one-request/no-retry decision backend.

    All mutable run state is local to adetect(). Concurrency is bounded per run.
    A preflight character guard is explicit; it is not a measured token limit.
    """

    def __init__(
        self,
        backend: DecisionBackend | str = "jev-1.13",
        *,
        allow_offsite: bool = False,
        config: DecisionConfig | None = None,
    ) -> None:
        if isinstance(backend, str):
            from ..backends.jev import OpenRouterDecisionBackend

            model = backend if "/" in backend else f"typesafe/{backend}"
            backend = OpenRouterDecisionBackend(model=model, allow_offsite=allow_offsite)
        self.backend = backend
        self.allow_offsite = allow_offsite
        self.config = config or DecisionConfig()

    async def adetect(self, text: str, policy: Policy, *, propagate: bool = True) -> Detection:
        started = time.perf_counter()
        config = self.config
        offsite = self.backend.capabilities.offsite
        if offsite and not self.allow_offsite:
            raise OffsiteNotAllowed("DecisionDetector requires allow_offsite=True for this backend")
        if any(category.name == "none" for category in policy.categories):
            raise ValueError("DecisionDetector reserves Category name 'none'")
        roots = sentence_intervals(text)
        if any(end - start > config.max_sentence_characters for start, end in roots):
            raise DecisionFailure("Sentence exceeds configured character guard; no calls made")
        frontier = [_Node(root, root) for root in roots]
        spans: list[Span] = []
        ledger: dict[int, RequestRecord] = {}
        semaphore = asyncio.Semaphore(config.concurrency)
        next_ordinal = 0

        def records() -> tuple[RequestRecord, ...]:
            return tuple(ledger[key] for key in sorted(ledger))

        async def wave(nodes: list[_Node], question: Question) -> list[DecisionResult]:
            nonlocal next_ordinal
            if len(ledger) + len(nodes) > config.max_calls:
                raise DecisionFailure(
                    "Request budget would be exceeded; detection incomplete", records()
                )
            # Snapshot before launching any task; completions cannot change same-wave payloads.
            protected = tuple((span.start, span.end) for span in spans)
            prepared = []
            for node in nodes:
                mapped = protect_context(text, node.context, protected)
                a, b = mapped.submitted_interval(*node.region)
                ordinal = next_ordinal
                next_ordinal += 1
                prepared.append((node, mapped, a, b, ordinal))

            async def invoke(index: int) -> DecisionResult:
                node, mapped, a, b, ordinal = prepared[index]
                async with semaphore:
                    tick = time.perf_counter()
                    ledger[ordinal] = RequestRecord(
                        ordinal,
                        "presence" if question == "presence" else "category",
                        node.region,
                        node.context,
                        mapped.visible_intervals,
                        len(mapped.text),
                        offsite,
                    )
                    try:
                        async with asyncio.timeout(config.timeout_seconds):
                            result = await self.backend.decide(
                                mapped.text,
                                a,
                                b,
                                policy,
                                question=question,
                            )
                        if question == "presence" and result.p_yes is None:
                            raise BackendError("Missing branch probability")
                        if question == "category":
                            expected = {category.name for category in policy.categories} | {"none"}
                            if result.choice is None or set(result.probabilities) != expected:
                                raise BackendError("Invalid Category probability vector")
                        ledger[ordinal] = replace(
                            ledger[ordinal],
                            status="success",
                            model=result.model,
                            request_id=result.request_id,
                            p_yes=result.p_yes,
                            choice=result.choice,
                            probabilities=tuple(result.probabilities.items()),
                            cost=result.cost,
                            latency_seconds=time.perf_counter() - tick,
                            input_tokens=result.input_tokens,
                            output_tokens=result.output_tokens,
                        )
                        return result
                    except asyncio.CancelledError:
                        ledger[ordinal] = replace(
                            ledger[ordinal],
                            status="cancelled",
                            latency_seconds=time.perf_counter() - tick,
                        )
                        raise
                    except Exception as error:
                        not_sent = isinstance(error, BackendError) and not error.request_started
                        ledger[ordinal] = replace(
                            ledger[ordinal],
                            status="not_sent" if not_sent else "failed",
                            latency_seconds=time.perf_counter() - tick,
                        )
                        raise

            tasks = [asyncio.create_task(invoke(i)) for i in range(len(nodes))]
            try:
                results = await asyncio.gather(*tasks)
            except BaseException as error:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                if isinstance(error, asyncio.CancelledError):
                    raise
                if not isinstance(error, Exception):
                    raise
                raise DecisionFailure(
                    "Decision backend failed; detection incomplete (no fallback)", records()
                ) from None
            if config.max_cost is not None and nodes:
                total = _cost(records())
                if total.status == "unknown" or total.currency != config.cost_currency:
                    raise DecisionFailure(
                        "Cost stop cannot use unknown/mixed-currency usage", records()
                    )
                if total.amount is not None and total.amount >= config.max_cost:
                    raise DecisionFailure(
                        "Observed cost stop reached; detection incomplete", records()
                    )
            return results

        while frontier:
            results = await wave(frontier, "presence")
            dense: dict[tuple[Interval, Interval], list[int]] = {}
            for i, node in enumerate(frontier):
                if node.dense_parent is not None:
                    dense.setdefault((node.context, node.dense_parent), []).append(i)
            stopped: set[int] = set()
            classify: list[_Node] = []
            for (context, parent), indices in dense.items():
                if len(indices) == 2 and all(
                    (results[i].p_yes or 0) > config.dense_threshold for i in indices
                ):
                    stopped.update(indices)
                    classify.append(_Node(parent, context))
            next_frontier: list[_Node] = []
            for i, (node, result) in enumerate(zip(frontier, results, strict=True)):
                if i in stopped or (result.p_yes or 0) < config.pruning_threshold:
                    continue
                children = _split(text, node.region)
                count = _word_count(text, node.region)
                if count <= config.leaf_words or children is None:
                    classify.append(node)
                else:
                    dense_parent = node.region if count <= config.dense_max_words else None
                    next_frontier.extend(
                        _Node(child, node.context, dense_parent) for child in children
                    )
            classify.sort(key=lambda node: node.region)
            choices = await wave(classify, "category")
            for node, result in zip(classify, choices, strict=True):
                if result.choice is None or result.choice == "none":
                    continue
                score = result.probabilities[result.choice]
                spans.append(
                    Span(
                        *node.region,
                        result.choice,
                        score,
                        "enclosing",
                        ScoreProvenance(
                            "choice_probability",
                            "winning_category",
                            score,
                            request_id=result.request_id,
                            field="category",
                        ),
                    )
                )
            frontier = next_frontier
        detection = Detection(
            text,
            tuple(sorted(spans, key=lambda span: (span.start, span.end, span.category))),
            latency_seconds=time.perf_counter() - started,
            cost=_cost(records()),
            calls=len(ledger),
            offsite=offsite,
            backend=self.backend.capabilities.name,
            requests=records(),
            settings=tuple((key, str(value)) for key, value in asdict(config).items())
            + (("propagate", str(propagate)),),
        )
        return propagate_exact(detection) if propagate else detection
