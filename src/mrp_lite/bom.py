"""BOM validation (cycles, missing items, units, orphans, parameters) and low-level codes."""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass

from .model import BomLine, Dataset, Item
from .qty import HUNDRED, ZERO

DISCRETE_UOMS = {"EA", "EACH", "PC", "PCS", "SET", "KIT", "PR", "PAIR", "BOX", "ROLL", "SHEET", "UNIT"}
_MIN, _MAX = dt.date.min, dt.date.max
CONTINUOUS_UOMS = {"KG", "G", "LB", "OZ", "M", "CM", "MM", "FT", "IN", "L", "ML", "GAL", "M2", "FT2", "H", "HR"}


@dataclass
class Issue:
    severity: str  # error | warning
    code: str
    message: str
    item: str = ""

    def as_row(self) -> list[str]:
        return [self.severity, self.code, self.item, self.message]


def find_cycles(edges: dict[str, list[str]]) -> list[list[str]]:
    """Every distinct cycle reachable by DFS back edges, each as a closed path [a, b, ..., a].
    Iterative so a deep BOM cannot hit the recursion limit."""
    WHITE, GRAY, BLACK = 0, 1, 2
    color: dict[str, int] = defaultdict(int)
    seen: set[tuple[str, ...]] = set()
    cycles: list[list[str]] = []
    nodes = sorted(set(edges) | {c for cs in edges.values() for c in cs})
    for root in nodes:
        if color[root] != WHITE:
            continue
        path: list[str] = [root]
        stack = [iter(sorted(edges.get(root, ())))]
        color[root] = GRAY
        while stack:
            nxt = next(stack[-1], None)
            if nxt is None:
                color[path.pop()] = BLACK
                stack.pop()
                continue
            if color[nxt] == GRAY:
                loop = path[path.index(nxt):]
                k = loop.index(min(loop))
                canon = tuple(loop[k:] + loop[:k])
                if canon not in seen:
                    seen.add(canon)
                    cycles.append([*canon, canon[0]])
            elif color[nxt] == WHITE:
                color[nxt] = GRAY
                path.append(nxt)
                stack.append(iter(sorted(edges.get(nxt, ()))))
    return cycles


def bom_edges(bom: list[BomLine]) -> dict[str, list[str]]:
    edges: dict[str, list[str]] = defaultdict(list)
    for b in bom:
        if b.component not in edges[b.parent]:
            edges[b.parent].append(b.component)
    return edges


def low_level_codes(items: dict[str, Item] | list[str], bom: list[BomLine]) -> dict[str, int]:
    """Lowest level at which each item appears in any BOM (0 = never a component).
    Longest path from a root, computed in topological order. Requires an acyclic BOM."""
    names = set(items) | {b.parent for b in bom} | {b.component for b in bom}
    edges = bom_edges(bom)
    indeg = {n: 0 for n in names}
    for cs in edges.values():
        for c in cs:
            indeg[c] += 1
    llc = dict.fromkeys(names, 0)
    ready = sorted(n for n in names if indeg[n] == 0)
    done = 0
    while ready:
        n = ready.pop()
        done += 1
        for c in edges.get(n, ()):
            llc[c] = max(llc[c], llc[n] + 1)
            indeg[c] -= 1
            if indeg[c] == 0:
                ready.append(c)
    if done != len(names):
        raise ValueError("BOM has a cycle; run validate for the loop path")
    return llc


def validate(ds: Dataset) -> list[Issue]:
    issues: list[Issue] = []
    add = lambda sev, code, msg, item="": issues.append(Issue(sev, code, msg, item))  # noqa: E731
    items = ds.items

    for cyc in find_cycles(bom_edges(ds.bom)):
        add("error", "BOM_CYCLE", "BOM loop: " + " -> ".join(cyc), cyc[0])

    parents = {b.parent for b in ds.bom}
    components = {b.component for b in ds.bom}
    for b in ds.bom:
        where = f"bom row {b.row}"
        for name, role in ((b.parent, "parent"), (b.component, "component")):
            if name not in items:
                add("error", "MISSING_ITEM", f"{where}: {role} {name!r} is not in the item master", name)
        if b.parent == b.component:
            add("error", "BOM_CYCLE", f"{where}: {b.parent!r} lists itself as a component", b.parent)
        if b.qty_per <= 0:
            add("error", "BAD_QTY_PER", f"{where}: qty_per must be > 0, got {b.qty_per}", b.component)
        if not ZERO <= b.scrap_pct < HUNDRED:
            add("error", "BAD_SCRAP", f"{where}: scrap_pct must be in [0, 100), got {b.scrap_pct}", b.component)
        if b.eff_from and b.eff_to and b.eff_from > b.eff_to:
            add("error", "BAD_EFFECTIVITY", f"{where}: effective_from {b.eff_from} is after effective_to {b.eff_to}", b.component)
        comp = items.get(b.component)
        if comp:
            if comp.uom in DISCRETE_UOMS and b.qty_per > 0 and b.qty_per != b.qty_per.to_integral_value():
                add("warning", "UOM_FRACTION",
                    f"{where}: {b.component} is counted in {comp.uom} but qty_per is fractional ({b.qty_per})", b.component)
            if comp.uom not in DISCRETE_UOMS | CONTINUOUS_UOMS:
                add("warning", "UOM_UNKNOWN", f"{b.component}: unit {comp.uom!r} is not a recognized unit", b.component)

    # Overlapping duplicate lines for the same parent/component
    by_pair: dict[tuple[str, str], list[BomLine]] = defaultdict(list)
    for b in ds.bom:
        by_pair[(b.parent, b.component)].append(b)
    for (p, c), lines in by_pair.items():
        for i in range(len(lines)):
            for j in range(i + 1, len(lines)):
                a, z = lines[i], lines[j]
                lo = max(a.eff_from or _MIN, z.eff_from or _MIN)
                hi = min(a.eff_to or _MAX, z.eff_to or _MAX)
                if lo <= hi:
                    add("warning", "DUPLICATE_LINE",
                        f"bom rows {a.row} and {z.row}: {p} -> {c} overlap in effectivity; both are used", c)

    demanded = {d.item for d in ds.demand}
    for d in ds.demand:
        if d.item not in items:
            add("error", "MISSING_ITEM", f"demand row {d.row}: item {d.item!r} is not in the item master", d.item)
        elif d.period > ds.horizon:
            add("warning", "BEYOND_HORIZON", f"demand row {d.row}: {d.item} falls after the horizon and is ignored", d.item)
    for r in ds.receipts:
        if r.item not in items:
            add("error", "MISSING_ITEM", f"receipts row {r.row}: item {r.item!r} is not in the item master", r.item)
        elif r.period > ds.horizon:
            add("warning", "BEYOND_HORIZON", f"receipt {r.order_id}: {r.item} is due after the horizon and is ignored", r.item)

    for it in items.values():
        n = it.item
        if n not in parents and n not in components and n not in demanded:
            add("warning", "ORPHAN", f"{n}: not in any BOM and has no demand", n)
        elif n in components and n not in parents and it.type == "make":
            add("warning", "MAKE_NO_BOM", f"{n}: type is make but it has no components", n)
        elif n in parents and n not in components and n not in demanded:
            add("warning", "NO_DEMAND", f"{n}: top-level item with no independent demand", n)
        if it.type == "buy" and n in parents:
            add("warning", "BUY_HAS_BOM", f"{n}: type is buy but it has a BOM; components are still exploded", n)
        if it.lead_time < 0:
            add("error", "BAD_LEAD_TIME", f"{n}: lead_time must be >= 0", n)
        if not ZERO <= it.scrap_pct < HUNDRED:
            add("error", "BAD_SCRAP", f"{n}: scrap_pct must be in [0, 100), got {it.scrap_pct}", n)
        for f in ("safety_stock", "on_hand", "lot_qty", "min_qty", "max_qty", "multiple", "setup_cost", "holding_cost"):
            if getattr(it, f) < 0:
                add("error", "NEGATIVE_PARAM", f"{n}: {f} is negative", n)
        if it.lot_rule == "FOQ" and it.lot_qty <= 0:
            add("error", "LOT_PARAM", f"{n}: FOQ needs lot_qty > 0", n)
        if it.lot_rule == "MINMAX":
            if it.max_qty > 0 and it.min_qty > it.max_qty:
                add("error", "LOT_PARAM", f"{n}: min_qty {it.min_qty} is above max_qty {it.max_qty}", n)
            if it.max_qty > 0 and it.multiple > 0 and it.max_qty < it.multiple:
                add("error", "LOT_PARAM", f"{n}: max_qty {it.max_qty} is below one multiple ({it.multiple})", n)
        if (it.lot_rule in ("EOQ", "POQ") and (it.setup_cost <= 0 or it.holding_cost <= 0)
                and not (it.lot_rule == "POQ" and it.poq_periods)):
            add("warning", "LOT_PARAM", f"{n}: {it.lot_rule} needs setup_cost and holding_cost > 0; falls back to lot-for-lot", n)
        if it.lot_rule == "POQ" and it.poq_periods is not None and it.poq_periods < 1:
            add("error", "LOT_PARAM", f"{n}: poq_periods must be >= 1", n)

    for r in ds.routings:
        if r.work_center not in ds.work_centers:
            add("error", "MISSING_WORK_CENTER", f"routing for {r.item}: work center {r.work_center!r} is not defined", r.item)
        if r.item not in items:
            add("error", "MISSING_ITEM", f"routing: item {r.item!r} is not in the item master", r.item)
        if r.hours_per_unit < 0 or r.setup_hours < 0:
            add("error", "NEGATIVE_PARAM", f"routing for {r.item}: hours are negative", r.item)
    return issues



def has_errors(issues: list[Issue]) -> bool:
    return any(i.severity == "error" for i in issues)
