"""Shared cost aggregation; incomplete usage stays unknown."""

from ..types import Cost, RequestRecord


def total_cost(records: tuple[RequestRecord, ...]) -> Cost:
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
