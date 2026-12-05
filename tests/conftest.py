"""Small builders so each test states its inputs in a few lines."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

from mrp_lite.config import build_periods
from mrp_lite.model import BomLine, Dataset, Demand, Item, Receipt, Routing, Settings, WorkCenter

MONDAY = dt.date(2027, 1, 4)


def item(name: str, **kw) -> Item:
    for k, v in list(kw.items()):
        if isinstance(v, (int, float, str)) and k not in ("lead_time", "poq_periods", "lot_rule", "type", "uom", "description"):
            kw[k] = Decimal(str(v))
    return Item(name, **kw)


def make_ds(items, bom=(), demand=None, receipts=(), horizon=8, bucket="week", start=MONDAY, holidays=(),
            work_centers=None, routings=(), order_decimals=0) -> Dataset:
    s = Settings(start=start, bucket=bucket, horizon=horizon, order_decimals=order_decimals, holidays=frozenset(holidays))
    dem = []
    for name, by_period in (demand or {}).items():
        for p, q in by_period.items():
            dem.append(Demand(name, p, Decimal(str(q)), f"{name}-D{p}"))
    bl = [BomLine(p, c, Decimal(str(q)), Decimal(str(sc))) for p, c, q, *rest in bom for sc in [rest[0] if rest else 0]]
    rc = [Receipt(oid, it, p, Decimal(str(q))) for oid, it, p, q in receipts]
    wcs = {n: WorkCenter(n, Decimal(str(h))) for n, h in (work_centers or {}).items()}
    rts = [Routing(i, w, Decimal(str(hu)), Decimal(str(su))) for i, w, hu, su in routings]
    return Dataset(s, build_periods(s), {it.item: it for it in items}, bl, dem, rc, wcs, rts, name="test")


def row(plan, name, attr):
    """An MRP row as plain ints/strings for easy comparison (periods 1..H, no PD)."""
    return [_plain(v) for v in getattr(plan.items[name], attr)[1:]]


def _plain(v: Decimal):
    return int(v) if v == v.to_integral_value() else str(v.normalize())

