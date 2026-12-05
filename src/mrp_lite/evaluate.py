"""Evaluation. There is no ground truth for a material plan, so two honest checks:

(a) Differential: plan hundreds of random BOMs with the engine, then replay the planned orders through
    the independent simulator in ``naive.py``. Count violations (expected 0). To show the checker can
    fail, plan again from deliberately wrong inputs (safety stock ignored, BOM-line scrap ignored, item
    scrap ignored, last order of each item dropped) and replay those plans against the true data.
(b) Lot-sizing cost: one item, 52 weekly buckets, three synthetic demand patterns, every rule plus the
    Wagner-Whitin optimum (eval only) as the floor. Cost = setups * S + h * sum of end-of-period stock.
"""

from __future__ import annotations

import copy
import math
import random
import statistics
from dataclasses import dataclass
from decimal import Decimal

from .config import build_periods
from .engine import run_mrp
from .model import Dataset, Demand, Item, Settings
from .naive import simulate
from .synth import START, random_dataset


@dataclass
class DiffResult:
    instances: int
    items: int
    orders: int
    periods: int
    past_due_orders: int
    feasible_instances: int  # no past-due release anywhere
    violations: int
    failing_instances: int
    mutations: list[tuple[str, int, int]]  # name, instances where it changed the plan, instances caught


def _mutate(ds: Dataset, kind: str) -> Dataset | None:
    m = copy.deepcopy(ds)
    if kind == "ignore safety stock":
        if not any(it.safety_stock > 0 for it in m.items.values()):
            return None
        for it in m.items.values():
            it.safety_stock = Decimal(0)
    elif kind == "ignore BOM-line scrap":
        if not any(b.scrap_pct > 0 for b in m.bom):
            return None
        for b in m.bom:
            b.scrap_pct = Decimal(0)
    elif kind == "ignore item scrap":
        if not any(it.scrap_pct > 0 for it in m.items.values()):
            return None
        for it in m.items.values():
            it.scrap_pct = Decimal(0)
    return m


MUTATIONS = ("ignore safety stock", "ignore BOM-line scrap", "ignore item scrap", "drop last order per item")


def differential(n: int = 300, seed: int = 0) -> DiffResult:
    tot_items = tot_orders = tot_periods = past_due = feasible = viol = failing = 0
    mut = {k: [0, 0] for k in MUTATIONS}
    for i in range(n):
        ds = random_dataset(random.Random(seed * 100_003 + i))
        plan = run_mrp(ds)
        rep = simulate(ds, plan.orders)
        tot_items += len(ds.items)
        tot_orders += rep.orders_checked
        tot_periods += rep.periods_checked
        past_due += rep.past_due_orders
        feasible += rep.past_due_orders == 0
        viol += len(rep.violations)
        failing += bool(rep.violations)
        for kind in MUTATIONS:
            if kind == "drop last order per item":
                last = {}
                for o in plan.orders:
                    last[o.item] = o.id
                if not last:
                    continue
                orders = [o for o in plan.orders if o.id not in set(last.values())]
            else:
                m = _mutate(ds, kind)
                if m is None:
                    continue
                orders = run_mrp(m).orders
            sig = lambda os_: [(o.item, o.receipt_period, o.release_period, o.receipt_qty, o.release_qty) for o in os_]  # noqa: E731
            if sig(orders) == sig(plan.orders):
                continue  # the wrong input did not change the plan, nothing to catch
            mut[kind][0] += 1
            mut[kind][1] += bool(simulate(ds, orders).violations)
    return DiffResult(n, tot_items, tot_orders, tot_periods, past_due, feasible, viol, failing,
                      [(k, v[0], v[1]) for k, v in mut.items()])


# ---- (b) lot-sizing cost ----

SETUP = Decimal(150)
HOLD_PER_PERIOD = Decimal("0.5")
WEEKS = 52


def demand_pattern(kind: str, rng: random.Random, weeks: int = WEEKS) -> list[int]:
    if kind == "steady":
        return [max(0, round(rng.gauss(100, 15))) for _ in range(weeks)]
    if kind == "seasonal":
        return [max(0, round(100 + 70 * math.sin(2 * math.pi * t / weeks) + rng.gauss(0, 10))) for t in range(weeks)]
    if kind == "lumpy":
        return [rng.randint(100, 400) if rng.random() < 0.35 else 0 for _ in range(weeks)]
    raise ValueError(kind)


def wagner_whitin(d: list[int], setup: Decimal, h: Decimal) -> tuple[Decimal, int]:
    """Optimal uncapacitated lot sizes, zero lead time and no starting stock. Returns (cost, orders)."""
    n = len(d)
    best: list[tuple[Decimal, int]] = [(Decimal(0), 0)] + [(Decimal("Infinity"), 0)] * n
    for j in range(1, n + 1):
        if d[j - 1] == 0 and best[j - 1][0] < best[j][0]:
            best[j] = best[j - 1]
        for i in range(1, j + 1):  # order in period i covers i..j
            if d[i - 1] == 0 and i < j:
                continue
            hold = sum(h * (k - i) * d[k - 1] for k in range(i, j + 1))
            c = best[i - 1][0] + setup + hold
            if c < best[j][0]:
                best[j] = (c, best[i - 1][1] + 1)
    return best[n]


def _single_item(rule: str, d: list[int], mean: float) -> Dataset:
    s = Settings(start=START, bucket="week", horizon=len(d))
    it = Item("WIDGET", lot_rule=rule, setup_cost=SETUP, holding_cost=HOLD_PER_PERIOD * 52)
    if rule == "FOQ":
        it.lot_qty = Decimal(max(10, round(mean * 4 / 10) * 10))  # about four weeks of supply
    if rule == "MINMAX":
        eoq = math.sqrt(2 * mean * 52 * float(SETUP) / float(HOLD_PER_PERIOD * 52))
        it.min_qty = Decimal(round(eoq / 2))
        it.max_qty = Decimal(round(eoq * 2))
        it.multiple = Decimal(25)
    demand = [Demand("WIDGET", t + 1, Decimal(q), f"W{t + 1}") for t, q in enumerate(d) if q]
    return Dataset(s, build_periods(s), {"WIDGET": it}, [], demand)


def plan_cost(ds: Dataset) -> tuple[Decimal, int, Decimal]:
    plan = run_mrp(ds)
    ip = plan.items["WIDGET"]
    stock = sum(ip.poh[1:], Decimal(0))
    return SETUP * len(plan.orders) + HOLD_PER_PERIOD * stock, len(plan.orders), stock / ds.horizon


RULES = ("LFL", "FOQ", "EOQ", "POQ", "MINMAX")


def lot_cost_table(seeds: int = 40, seed: int = 0) -> dict[str, dict[str, dict[str, float]]]:
    out: dict[str, dict[str, dict[str, float]]] = {}
    for pattern in ("steady", "seasonal", "lumpy"):
        acc: dict[str, dict[str, list[float]]] = {r: {"cost": [], "orders": [], "inv": [], "gap": []} for r in (*RULES, "WW")}
        for k in range(seeds):
            d = demand_pattern(pattern, random.Random(seed * 7919 + k * 31 + len(pattern)))
            mean = statistics.fmean(d) or 1.0
            opt, opt_orders = wagner_whitin(d, SETUP, HOLD_PER_PERIOD)
            acc["WW"]["cost"].append(float(opt))
            acc["WW"]["orders"].append(opt_orders)
            acc["WW"]["inv"].append(float((opt - SETUP * opt_orders) / HOLD_PER_PERIOD / len(d)))
            acc["WW"]["gap"].append(0.0)
            for rule in RULES:
                c, n, inv = plan_cost(_single_item(rule, d, mean))
                acc[rule]["cost"].append(float(c))
                acc[rule]["orders"].append(n)
                acc[rule]["inv"].append(float(inv))
                acc[rule]["gap"].append(float((c - opt) / opt * 100) if opt else 0.0)
        out[pattern] = {r: {m: statistics.fmean(v) for m, v in acc[r].items()} for r in acc}
    return out


def render_markdown(diff: DiffResult, costs: dict, seeds: int) -> str:
    lines = ["## (a) Differential check against an independent simulator", "",
             "| measure | value |", "|---|---|",
             f"| random BOM instances | {diff.instances} |",
             f"| items planned | {diff.items} |",
             f"| planned orders replayed | {diff.orders} |",
             f"| item-periods checked | {diff.periods} |",
             f"| instances with no past-due release (lead time fully honored) | {diff.feasible_instances} |",
             f"| past-due planned orders (release before the horizon start) | {diff.past_due_orders} |",
             f"| violations found | {diff.violations} |",
             f"| instances with any violation | {diff.failing_instances} |", "",
             "Can the checker fail? Plans built from deliberately wrong inputs, replayed against the true data:", "",
             "| mutation | instances where the wrong input changed the plan | caught by the simulator |", "|---|---|---|"]
    for name, applies, caught in diff.mutations:
        pct = f"{caught / applies * 100:.0f}%" if applies else "n/a"
        lines.append(f"| {name} | {applies} | {caught} ({pct}) |")
    lines += ["", "## (b) Lot-sizing cost on synthetic demand", "",
              f"One item, 52 weekly buckets, zero lead time, no starting stock, setup cost {SETUP}, holding "
              f"{HOLD_PER_PERIOD} per unit per week on end-of-week stock. Mean over {seeds} seeds per pattern. "
              "WW = Wagner-Whitin optimum for the same demand (eval only, not a planning rule).", ""]
    for pattern, rows in costs.items():
        lines += [f"**{pattern}**", "", "| rule | mean total cost | orders | avg stock | % above optimum |", "|---|---|---|---|---|"]
        for rule in (*RULES, "WW"):
            r = rows[rule]
            lines.append(f"| {rule} | {r['cost']:,.0f} | {r['orders']:.1f} | {r['inv']:.1f} | {r['gap']:.1f}% |")
        lines.append("")
    return "\n".join(lines)
