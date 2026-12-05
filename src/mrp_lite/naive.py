"""Independent per-period simulator used by the eval as a differential check.

It shares no planning code with the engine. Given only the dataset and the planned order list, it
"ships" the orders period by period: each order's release consumes components in its release period,
each receipt adds good units in its receipt period, demand and scheduled receipts land as given.
It then checks, with its own arithmetic:
  1. stock never drops below safety stock in any period;
  2. every release sits exactly lead_time open periods before its receipt (lead time honored),
     with releases before the horizon counted separately as past due;
  3. release_qty * (1 - scrap%) covers receipt_qty (scrap yield);
  4. order quantities respect the item's lot rule and the rounding step.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal


@dataclass
class SimReport:
    periods_checked: int = 0
    orders_checked: int = 0
    past_due_orders: int = 0
    violations: list[str] = field(default_factory=list)


def simulate(ds, orders) -> SimReport:
    rep = SimReport()
    H = len(ds.periods)
    tiny = Decimal("1e-9")
    step = Decimal(1).scaleb(-ds.settings.order_decimals)

    # 2-4: per-order checks
    for o in orders:
        it = ds.items[o.item]
        rep.orders_checked += 1
        # walk back over open periods by hand
        r, left = o.receipt_period, it.lead_time
        while left:
            r -= 1
            if r < 1 or ds.periods[r - 1].working_days > 0:
                left -= 1
        if o.release_period != r:
            rep.violations.append(f"{o.id}: release period {o.release_period}, lead time says {r}")
        if o.release_period < 1:
            rep.past_due_orders += 1
        good = o.release_qty * (1 - it.scrap_pct / 100)
        if good + tiny < o.receipt_qty:
            rep.violations.append(f"{o.id}: release {o.release_qty} yields {good} < receipt {o.receipt_qty}")
        if o.receipt_qty <= 0:
            rep.violations.append(f"{o.id}: non-positive receipt")
        for q, what in ((o.receipt_qty, "receipt"), (o.release_qty, "release")):
            if q % step != 0:
                rep.violations.append(f"{o.id}: {what} {q} is not a multiple of {step}")
        rule = it.lot_rule
        if rule == "FOQ" and it.lot_qty > 0:
            k = (o.receipt_qty / it.lot_qty).to_integral_value()
            want = (k * it.lot_qty).quantize(step, rounding="ROUND_CEILING")
            if k < 1 or o.receipt_qty != want:
                rep.violations.append(f"{o.id}: FOQ receipt {o.receipt_qty} is not a whole number of lots of {it.lot_qty}")
        if rule == "MINMAX":
            if it.max_qty > 0 and o.receipt_qty > it.max_qty:
                rep.violations.append(f"{o.id}: MINMAX receipt {o.receipt_qty} above max {it.max_qty}")
            if it.multiple > 0 and o.receipt_qty % it.multiple != 0:
                rep.violations.append(f"{o.id}: MINMAX receipt {o.receipt_qty} not a multiple of {it.multiple}")

    # 1: stock walk
    lines_by_parent: dict[str, list] = {}
    for b in ds.bom:
        lines_by_parent.setdefault(b.parent, []).append(b)
    for name, it in ds.items.items():
        stock = it.on_hand
        for t in range(1, H + 1):
            start = ds.periods[t - 1].start
            for d in ds.demand:
                if d.item == name and (d.period == t or (t == 1 and d.period < 1)):
                    stock -= d.qty
            for s in ds.receipts:
                if s.item == name and (s.period == t or (t == 1 and s.period < 1)):
                    stock += s.qty
            for o in orders:
                if o.item == name and o.receipt_period == t:
                    stock += o.receipt_qty
                rel = o.release_period if o.release_period >= 1 else 1
                if rel != t:
                    continue
                for b in lines_by_parent.get(o.item, ()):
                    if b.component != name:
                        continue
                    if (b.eff_from and start < b.eff_from) or (b.eff_to and start > b.eff_to):
                        continue
                    stock -= o.release_qty * b.qty_per / (1 - b.scrap_pct / 100)
            rep.periods_checked += 1
            if stock + tiny < it.safety_stock:
                rep.violations.append(f"{name} period {t}: stock {stock:.4f} below safety stock {it.safety_stock}")
    return rep
