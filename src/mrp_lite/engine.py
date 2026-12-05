"""MRP netting by low-level code, lot sizing, lead-time offsetting and exception messages.

Per item, per period t (1..H), with PAB = projected available balance carried from t-1:
    available  = PAB[t-1] + scheduled_receipts[t] - gross[t]
    net[t]     = max(0, safety_stock - available)
    receipt[t] = lot_size(net[t])  (0 when net is 0), rounded up to order_decimals
    PAB[t]     = available + receipt[t]
    release    = receipt / (1 - item scrap%), rounded up, placed lead_time open periods earlier
Each release explodes into components: release * qty_per / (1 - line scrap%), in the release period,
using the BOM lines effective on that period's start date.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from .bom import Issue, has_errors, low_level_codes, validate
from .config import periods_per_year
from .model import Dataset, Item, Period, Receipt
from .qty import ZERO, ceil_div, floor_div, fmt, round_down, round_up, yield_factor


class PlanningError(ValueError):
    def __init__(self, issues: list[Issue]):
        self.issues = issues
        errs = [i.message for i in issues if i.severity == "error"]
        super().__init__("cannot plan: " + "; ".join(errs[:5]))


@dataclass
class GrossPiece:
    """One slice of an item's gross requirement, kept for pegging."""

    item: str
    period: int
    qty: Decimal
    kind: str  # independent | dependent
    ref: str  # demand ref, or the parent's planned order id
    parent: str = ""


@dataclass
class PlannedOrder:
    id: str
    item: str
    receipt_period: int
    release_period: int  # < 1 means the release date is already in the past
    receipt_qty: Decimal
    release_qty: Decimal

    @property
    def past_due(self) -> bool:
        return self.release_period < 1

    @property
    def bucket(self) -> int:
        """Period the release is actually placed in: past-due releases go in period 1 (release now)."""
        return max(1, self.release_period)


@dataclass
class Message:
    code: str
    item: str
    period: int
    qty: Decimal
    ref: str
    text: str


@dataclass
class ItemPlan:
    item: Item
    llc: int
    horizon: int
    gross: list[Decimal] = field(default_factory=list)
    sched: list[Decimal] = field(default_factory=list)
    poh: list[Decimal] = field(default_factory=list)
    net: list[Decimal] = field(default_factory=list)
    receipts: list[Decimal] = field(default_factory=list)
    releases: list[Decimal] = field(default_factory=list)  # index 0 = past due
    pieces: list[GrossPiece] = field(default_factory=list)
    srs: list[Receipt] = field(default_factory=list)
    orders: list[PlannedOrder] = field(default_factory=list)
    eoq: Decimal | None = None
    poq: int | None = None

    def __post_init__(self) -> None:
        n = self.horizon + 1
        for f in ("gross", "sched", "poh", "net", "receipts", "releases"):
            setattr(self, f, [ZERO] * n)


@dataclass
class Plan:
    ds: Dataset
    issues: list[Issue]
    llc: dict[str, int]
    items: dict[str, ItemPlan]
    orders: list[PlannedOrder]
    messages: list[Message]
    capacity: object = None  # capacity.CapacityResult

    def order(self, oid: str) -> PlannedOrder:
        for o in self.orders:
            if o.id == oid:
                return o
        raise KeyError(oid)


def offset(periods: list[Period], receipt_period: int, lead_time: int) -> int:
    """Step back ``lead_time`` open periods. Periods before the horizon count as open."""
    r, k = receipt_period, lead_time
    while k > 0:
        r -= 1
        if r < 1 or periods[r - 1].open:
            k -= 1
    return r


def eoq_value(it: Item, annual_demand: Decimal, decimals: int) -> Decimal | None:
    """Wilson EOQ = sqrt(2 * D * S / H), rounded up. None when any input is missing."""
    if annual_demand <= 0 or it.setup_cost <= 0 or it.holding_cost <= 0:
        return None
    return round_up((2 * annual_demand * it.setup_cost / it.holding_cost).sqrt(), decimals)


def lot_quantities(ip: ItemPlan, net: Decimal, t: int, pab_prev: Decimal, decimals: int) -> list[Decimal]:
    """Planned receipt quantities for a net requirement in period t. Usually one order; MINMAX may split."""
    it = ip.item
    rule = it.lot_rule
    if rule == "FOQ" and it.lot_qty > 0:
        return [round_up(it.lot_qty * ceil_div(net, it.lot_qty), decimals)]
    if rule == "EOQ" and ip.eoq:
        return [round_up(max(net, ip.eoq), decimals)]
    if rule == "POQ" and ip.poq:
        end = min(ip.horizon, t + ip.poq - 1)
        cover = it.safety_stock - (pab_prev + sum(ip.sched[t:end + 1], ZERO) - sum(ip.gross[t:end + 1], ZERO))
        return [round_up(max(net, cover), decimals)]
    if rule == "MINMAX":
        q = max(net, it.min_qty)
        mult = it.multiple
        if mult > 0:
            q = mult * ceil_div(q, mult)
        q = round_up(q, decimals)
        if it.max_qty > 0 and q > it.max_qty:
            # Cap each order at max (rounded down to a multiple); the remainder is one more order,
            # lifted to min and a multiple but never above the cap.
            cap = round_down(mult * floor_div(it.max_qty, mult) if mult > 0 else it.max_qty, decimals)
            n = int(floor_div(q, cap))
            out = [cap] * n
            rest = q - cap * n
            if rest > 0:
                r = max(rest, it.min_qty)
                if mult > 0:
                    r = mult * ceil_div(r, mult)
                out.append(min(round_up(r, decimals), cap))
            return out
        return [q]
    return [round_up(net, decimals)]


def run_mrp(ds: Dataset, check: bool = True) -> Plan:
    issues = validate(ds)
    if check and has_errors(issues):
        raise PlanningError(issues)
    H = ds.horizon
    decimals = ds.settings.order_decimals
    llc = low_level_codes(ds.items, ds.bom)
    plans = {n: ItemPlan(it, llc.get(n, 0), H) for n, it in ds.items.items()}
    messages: list[Message] = []
    msg = lambda *a: messages.append(Message(*a))  # noqa: E731

    for d in ds.demand:
        if d.item not in plans or d.period > H:
            continue
        p = max(1, d.period)
        if d.period < 1:
            msg("PAST_DUE_DEMAND", d.item, 1, d.qty, d.ref, f"{d.ref}: {d.item} demand is past due; netted in period 1")
        plans[d.item].gross[p] += d.qty
        plans[d.item].pieces.append(GrossPiece(d.item, p, d.qty, "independent", d.ref))
    for r in ds.receipts:
        if r.item not in plans or r.period > H:
            continue
        p = max(1, r.period)
        if r.period < 1:
            msg("PAST_DUE_RECEIPT", r.item, 1, r.qty, r.order_id,
                f"{r.order_id}: {r.item} receipt is past due; assumed to arrive in period 1")
        ip = plans[r.item]
        ip.sched[p] += r.qty
        ip.srs.append(Receipt(r.order_id, r.item, p, r.qty, r.row))

    children: dict[str, list] = defaultdict(list)
    for b in ds.bom:
        children[b.parent].append(b)

    orders: list[PlannedOrder] = []
    seq = 0
    ppy = periods_per_year(ds.settings)
    for name in sorted(plans, key=lambda n: (plans[n].llc, n)):
        ip = plans[name]
        it = ip.item
        total_gross = sum(ip.gross[1:], ZERO)
        annual = it.annual_demand if it.annual_demand is not None else total_gross * ppy / H
        ip.eoq = eoq_value(it, annual, decimals)
        if it.lot_rule == "POQ":
            if it.poq_periods:
                ip.poq = it.poq_periods
            elif ip.eoq and total_gross > 0:
                ip.poq = max(1, int((ip.eoq / (total_gross / H)).to_integral_value()))
        yf = yield_factor(it.scrap_pct)

        pab = it.on_hand
        for t in range(1, H + 1):
            avail = pab + ip.sched[t] - ip.gross[t]
            if avail < it.safety_stock:
                net = it.safety_stock - avail
                ip.net[t] = net
                for q in lot_quantities(ip, net, t, pab, decimals):
                    seq += 1
                    rel = offset(ds.periods, t, it.lead_time)
                    o = PlannedOrder(f"P{seq:04d}", name, t, rel, q, round_up(q / yf, decimals))
                    ip.orders.append(o)
                    ip.receipts[t] += q
                    ip.releases[0 if o.past_due else rel] += o.release_qty
                    if o.past_due:
                        msg("PAST_DUE", name, t, o.release_qty, o.id,
                            f"{o.id}: release {name} {1 - rel} period(s) late to receive in period {t} "
                            f"(lead time {it.lead_time}); release now and expedite")
            ip.poh[t] = avail + ip.receipts[t]
            pab = ip.poh[t]
        orders.extend(ip.orders)

        for o in ip.orders:
            day = ds.periods[o.bucket - 1].start
            for b in children.get(name, ()):
                if b.component in plans and b.effective(day):
                    q = o.release_qty * b.qty_per / yield_factor(b.scrap_pct)
                    cp = plans[b.component]
                    cp.gross[o.bucket] += q
                    cp.pieces.append(GrossPiece(b.component, o.bucket, q, "dependent", o.id, name))

        messages.extend(_reschedule_messages(ip, ds.settings.reschedule_tolerance))
        # Shortage of firm supply inside the lead time: a new order released today cannot arrive in time.
        firm = it.on_hand
        for t in range(1, min(H, it.lead_time) + 1):
            firm += ip.sched[t] - ip.gross[t]
            if firm < 0:
                msg("NEGATIVE_POH", name, t, -firm, "",
                    f"{name}: on hand plus open orders runs {fmt(-firm)} short in period {t}, inside the "
                    f"{it.lead_time}-period lead time; only expediting can cover it")
                break

    plan = Plan(ds, issues, llc, plans, orders, messages)
    from .capacity import rough_cut  # local import keeps capacity optional for callers

    plan.capacity = rough_cut(plan)
    for row in plan.capacity.overloads():
        messages.append(Message("OVERLOAD", row.work_center, row.period, row.load - row.available, "",
                                f"{row.work_center}: load {fmt(row.load, 1)} h vs {fmt(row.available, 1)} h "
                                f"available in period {row.period}"))
    return plan


def _reschedule_messages(ip: ItemPlan, tol: int) -> list[Message]:
    """Classic re-scheduling assumption: receipt k is needed in the first period where
    on hand + receipts 1..k-1 - cumulative gross falls below safety stock."""
    out = []
    it = ip.item
    srs = sorted(ip.srs, key=lambda r: (r.period, r.order_id))
    cum_gross = []
    run = ZERO
    for t in range(1, ip.horizon + 1):
        run += ip.gross[t]
        cum_gross.append(run)
    prior = it.on_hand
    for r in srs:
        need = next((t for t in range(1, ip.horizon + 1) if prior - cum_gross[t - 1] < it.safety_stock), None)
        if need is None:
            out.append(Message("CANCEL", it.item, r.period, r.qty, r.order_id,
                               f"{r.order_id}: {it.item} is not needed within the horizon; cancel or push out"))
        elif need < r.period - tol:
            out.append(Message("EXPEDITE", it.item, need, r.qty, r.order_id,
                               f"{r.order_id}: move {it.item} in from period {r.period} to period {need}"))
        elif need > r.period + tol:
            out.append(Message("DEEXPEDITE", it.item, need, r.qty, r.order_id,
                               f"{r.order_id}: move {it.item} out from period {r.period} to period {need}"))
        prior += r.qty
    return out
