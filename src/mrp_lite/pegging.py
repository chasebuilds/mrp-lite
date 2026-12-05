"""Pegging: which demand each supply covers, and the top-level demand behind any planned order.

Per item, supplies (on hand, then by period: scheduled receipts before planned receipts) are matched
first-in-first-out to gross requirement slices (by period: independent demand before dependent).
Because the plan keeps projected on hand at or above safety stock, cumulative supply through any
period covers cumulative demand through it, so FIFO never pegs a demand to a later supply.
Supply left over is pegged to "stock" (safety stock or lot-size remainder).

Tracing up: if a component order covers x units of a dependent slice of size R raised by parent order P,
it carries the share x / R of whatever P covers, recursively, until independent demand.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from .engine import GrossPiece, ItemPlan, Plan
from .qty import ZERO, fmt


@dataclass
class Alloc:
    supply: str  # "on_hand", a receipt order id or a planned order id
    supply_period: int
    piece: GrossPiece | None  # None = stock
    qty: Decimal


def allocate(ip: ItemPlan) -> list[Alloc]:
    supplies: list[tuple[tuple, str, int, Decimal]] = []
    if ip.item.on_hand > 0:
        supplies.append(((0, 0, ""), "on_hand", 0, ip.item.on_hand))
    for r in ip.srs:
        if r.qty > 0:
            supplies.append(((r.period, 1, r.order_id), r.order_id, r.period, r.qty))
    for o in ip.orders:
        supplies.append(((o.receipt_period, 2, o.id), o.id, o.receipt_period, o.receipt_qty))
    supplies.sort(key=lambda s: s[0])
    demands = sorted((p for p in ip.pieces if p.qty > 0),
                     key=lambda p: (p.period, 0 if p.kind == "independent" else 1, p.ref))
    out: list[Alloc] = []
    si, left = 0, (supplies[0][3] if supplies else ZERO)
    for d in demands:
        need = d.qty
        while need > 0 and si < len(supplies):
            take = min(need, left)
            if take > 0:
                out.append(Alloc(supplies[si][1], supplies[si][2], d, take))
                need -= take
                left -= take
            if left <= 0:
                si += 1
                left = supplies[si][3] if si < len(supplies) else ZERO
    while si < len(supplies):
        if left > 0:
            out.append(Alloc(supplies[si][1], supplies[si][2], None, left))
        si += 1
        left = supplies[si][3] if si < len(supplies) else ZERO
    return out


class Pegger:
    def __init__(self, plan: Plan):
        self.plan = plan
        self.by_supply: dict[str, list[Alloc]] = defaultdict(list)
        self.allocs: dict[str, list[Alloc]] = {}
        for name, ip in plan.items.items():
            a = allocate(ip)
            self.allocs[name] = a
            for x in a:
                self.by_supply[x.supply].append(x)
        self.orders = {o.id: o for o in plan.orders}

    def top_level(self, order_id: str, share: Decimal = Decimal(1), _depth: int = 0) -> list[dict]:
        """Top-level demand slices this order supports, in end-item units, scaled by ``share``."""
        acc: dict[tuple, Decimal] = defaultdict(Decimal)
        for a in self.by_supply.get(order_id, ()):
            if a.piece is None:
                acc[("stock", self.orders[order_id].item, a.supply_period, "stock")] += share * a.qty
            elif a.piece.kind == "independent":
                acc[("demand", a.piece.item, a.piece.period, a.piece.ref)] += share * a.qty
            elif _depth < 200:
                for t in self.top_level(a.piece.ref, share * a.qty / a.piece.qty, _depth + 1):
                    acc[(t["kind"], t["item"], t["period"], t["ref"])] += Decimal(t["_q"])
        return [{"kind": k[0], "item": k[1], "period": k[2], "ref": k[3], "_q": q, "qty": fmt(q)}
                for k, q in sorted(acc.items(), key=lambda kv: (kv[0][0] != "demand", kv[0][2], kv[0][1], kv[0][3]))]

    def tree(self, order_id: str, _depth: int = 0) -> dict:
        o = self.orders[order_id]
        covers = []
        for a in self.by_supply.get(order_id, ()):
            if a.piece is None:
                covers.append({"qty": fmt(a.qty), "kind": "stock", "note": "safety stock or lot-size remainder"})
            elif a.piece.kind == "independent":
                covers.append({"qty": fmt(a.qty), "kind": "independent", "item": a.piece.item,
                               "period": a.piece.period, "ref": a.piece.ref})
            else:
                node = {"qty": fmt(a.qty), "kind": "dependent", "period": a.piece.period,
                        "parent_item": a.piece.parent, "parent_order": a.piece.ref}
                if _depth < 50:
                    node["parent"] = self.tree(a.piece.ref, _depth + 1)
                covers.append(node)
        return {"order": o.id, "item": o.item, "receipt_period": o.receipt_period, "release_period": o.release_period,
                "receipt_qty": fmt(o.receipt_qty), "release_qty": fmt(o.release_qty), "past_due": o.past_due,
                "covers": covers}

    def peg(self, order_id: str) -> dict:
        out = self.tree(order_id)
        out["top_level"] = [{k: v for k, v in t.items() if k != "_q"} for t in self.top_level(order_id)]
        return out

    def all(self) -> list[dict]:
        return [self.peg(o.id) for o in self.plan.orders]


def render_tree(node: dict, indent: int = 0) -> list[str]:
    pad = "  " * indent
    lines = [f"{pad}{node['order']} {node['item']}: receive {node['receipt_qty']} in period {node['receipt_period']}, "
             f"release {node['release_qty']} in period {node['release_period']}" + (" (PAST DUE)" if node["past_due"] else "")]
    for c in node["covers"]:
        if c["kind"] == "stock":
            lines.append(f"{pad}  {c['qty']} -> stock ({c['note']})")
        elif c["kind"] == "independent":
            lines.append(f"{pad}  {c['qty']} -> demand {c['ref']} for {c['item']} in period {c['period']}")
        else:
            lines.append(f"{pad}  {c['qty']} -> parent order {c['parent_order']} ({c['parent_item']}) in period {c['period']}")
            if "parent" in c:
                lines.extend(render_tree(c["parent"], indent + 2))
    return lines
