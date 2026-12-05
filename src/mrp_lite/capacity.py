"""Rough-cut capacity check: planned-order load per work center per period vs available hours.

Load of a planned order = setup_hours + hours_per_unit * release_qty, placed in the release period
(past-due releases load period 1). Available hours = hours_per_day * working days in the period.
Scheduled receipts are not loaded: their remaining work is unknown. This is infinite-capacity
planning; overloads are reported, never leveled.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from .qty import ZERO


@dataclass
class LoadRow:
    work_center: str
    period: int
    load: Decimal
    available: Decimal

    @property
    def utilization(self) -> Decimal | None:
        return self.load / self.available if self.available > 0 else None

    @property
    def over(self) -> bool:
        return self.load > self.available


@dataclass
class CapacityResult:
    rows: list[LoadRow] = field(default_factory=list)

    def overloads(self) -> list[LoadRow]:
        return [r for r in self.rows if r.over]

    def by_center(self) -> dict[str, list[LoadRow]]:
        out: dict[str, list[LoadRow]] = defaultdict(list)
        for r in self.rows:
            out[r.work_center].append(r)
        return dict(out)


def rough_cut(plan) -> CapacityResult:
    ds = plan.ds
    if not ds.work_centers:
        return CapacityResult()
    H = ds.horizon
    load = {wc: [ZERO] * (H + 1) for wc in ds.work_centers}
    routes = defaultdict(list)
    for r in ds.routings:
        if r.work_center in load:
            routes[r.item].append(r)
    for o in plan.orders:
        for r in routes.get(o.item, ()):
            load[r.work_center][o.bucket] += r.setup_hours + r.hours_per_unit * o.release_qty
    rows = []
    for wc, w in ds.work_centers.items():
        for p in ds.periods:
            rows.append(LoadRow(wc, p.index, load[wc][p.index], w.hours_per_day * p.working_days))
    return CapacityResult(rows)
