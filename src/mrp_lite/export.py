"""Write plan outputs: MRP grid, planned orders, exceptions, capacity, issues, pegging JSON, xlsx, HTML."""

from __future__ import annotations

import json
import os
from pathlib import Path

from .engine import Plan
from .pegging import Pegger
from .qty import fmt
from .tableio import write_csv, write_xlsx

GRID_ROWS = (
    ("gross_requirements", "gross"),
    ("scheduled_receipts", "sched"),
    ("projected_on_hand", "poh"),
    ("net_requirements", "net"),
    ("planned_order_receipts", "receipts"),
    ("planned_order_releases", "releases"),
)


def grid_header(plan: Plan) -> list[str]:
    return ["item", "row", "PD", *[str(p.index) for p in plan.ds.periods]]


def item_grid(plan: Plan, name: str) -> list[list[str]]:
    ip = plan.items[name]
    rows = []
    for label, attr in GRID_ROWS:
        vals = getattr(ip, attr)
        pd = fmt(vals[0]) if attr == "releases" else ("" if attr != "poh" else fmt(ip.item.on_hand))
        rows.append([name, label, pd, *[fmt(v) for v in vals[1:]]])
    return rows


def ordered_items(plan: Plan) -> list[str]:
    return sorted(plan.items, key=lambda n: (plan.items[n].llc, n))


def grid_rows(plan: Plan) -> list[list[str]]:
    out = []
    for n in ordered_items(plan):
        out.extend(item_grid(plan, n))
    return out


ORDER_HEADER = ["order_id", "item", "type", "release_period", "release_date", "receipt_period", "receipt_date",
                "release_qty", "receipt_qty", "uom", "past_due"]


def order_rows(plan: Plan) -> list[list[str]]:
    per = plan.ds.periods
    out = []
    for o in plan.orders:
        it = plan.items[o.item].item
        out.append([o.id, o.item, it.type, o.release_period, per[o.bucket - 1].start.isoformat() if not o.past_due else "PAST DUE",
                    o.receipt_period, per[o.receipt_period - 1].start.isoformat(), fmt(o.release_qty), fmt(o.receipt_qty),
                    it.uom, "yes" if o.past_due else "no"])
    return out


MSG_HEADER = ["code", "item", "period", "qty", "ref", "message"]


def message_rows(plan: Plan) -> list[list[str]]:
    return [[m.code, m.item, m.period, fmt(m.qty), m.ref, m.text] for m in plan.messages]


CAP_HEADER = ["work_center", "period", "load_hours", "available_hours", "utilization_pct", "overloaded"]


def capacity_rows(plan: Plan) -> list[list[str]]:
    out = []
    for r in plan.capacity.rows if plan.capacity else []:
        u = r.utilization
        out.append([r.work_center, r.period, fmt(r.load, 2), fmt(r.available, 2), "" if u is None else fmt(u * 100, 1),
                    "yes" if r.over else "no"])
    return out


ISSUE_HEADER = ["severity", "code", "item", "message"]


def write_outputs(plan: Plan, out_dir: str | os.PathLike, xlsx: bool = False, html: bool = True) -> list[Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    written = [
        write_csv(out / "mrp_grid.csv", grid_header(plan), grid_rows(plan)),
        write_csv(out / "planned_orders.csv", ORDER_HEADER, order_rows(plan)),
        write_csv(out / "exceptions.csv", MSG_HEADER, message_rows(plan)),
        write_csv(out / "capacity.csv", CAP_HEADER, capacity_rows(plan)),
        write_csv(out / "issues.csv", ISSUE_HEADER, [i.as_row() for i in plan.issues]),
    ]
    pegs = Pegger(plan).all()
    p = out / "pegging.json"
    p.write_text(json.dumps({"dataset": plan.ds.name, "orders": pegs}, indent=2), encoding="utf-8", newline="\n")
    written.append(p)
    if xlsx:
        sheets = [
            ("planned_orders", ORDER_HEADER, order_rows(plan)),
            ("exceptions", MSG_HEADER, message_rows(plan)),
            ("capacity", CAP_HEADER, capacity_rows(plan)),
            ("mrp_grid", grid_header(plan), grid_rows(plan)),
        ]
        sheets += [(n, grid_header(plan), item_grid(plan, n)) for n in ordered_items(plan)]
        written.append(write_xlsx(out / "mrp_plan.xlsx", sheets))
    if html:
        from .html import render_report

        p = out / "report.html"
        p.write_text(render_report(plan, pegs), encoding="utf-8", newline="\n")
        written.append(p)
    return written
