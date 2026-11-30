"""Daily lost-sales replay with a dated purchase-order pipeline."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Day:
    opening: int
    arrivals: int
    demand: int
    fulfilled: int
    shortage: int
    closing: int
    inventory_position: int
    ordered: int
    arrival_day: int | None
    outstanding: int


def order_up_to(position: int, target: int) -> int:
    return max(0, target - position)


def fixed_reorder(position: int, point: int, batch: int) -> int:
    return batch if point > 0 and position <= point else 0


def replay(demand: Sequence[int], initial: int, lead: int,
           order: Callable[[int, int], int]) -> list[Day]:
    if lead < 1 or initial < 0:
        raise ValueError("lead time must be at least one day and initial stock nonnegative")
    stock = initial
    pipeline: dict[int, int] = {}
    ledger = []
    for day, requested in enumerate(demand):
        if requested < 0:
            raise ValueError("demand must be nonnegative")
        opening = stock
        arrivals = pipeline.pop(day, 0)
        fulfilled = min(requested, opening + arrivals)
        stock = opening + arrivals - fulfilled
        outstanding = sum(pipeline.values())
        position = stock + outstanding
        quantity = order(day, position)
        if quantity < 0:
            raise ValueError("order quantity must be nonnegative")
        arrival = day + lead if quantity else None
        if arrival is not None:
            pipeline[arrival] = pipeline.get(arrival, 0) + quantity
        ledger.append(Day(opening, arrivals, requested, fulfilled, requested - fulfilled, stock,
                          position, quantity, arrival, outstanding + quantity))
    return ledger


def summarize(rows: list[Day], holding: float, shortage: float) -> dict:
    values = {field: sum(getattr(row, field) for row in rows) for field in
              ("demand", "fulfilled", "shortage", "arrivals", "ordered")}
    held = sum(row.closing for row in rows)
    return {
        **values,
        "unit_days_held": held,
        "fill_rate": values["fulfilled"] / values["demand"] if values["demand"] else None,
        "holding_cost": round(held * holding, 6),
        "shortage_cost": round(values["shortage"] * shortage, 6),
        "cost": round(held * holding + values["shortage"] * shortage, 6),
    }
