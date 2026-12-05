"""Load a dataset folder: items, bom, demand, receipts, work_centers, routings (.csv or .xlsx) + settings.toml."""

from __future__ import annotations

import os
from pathlib import Path

from .config import ConfigError, build_periods, load_settings, parse_date, period_of
from .model import LOT_RULES, BomLine, Dataset, Demand, Item, Receipt, Routing, WorkCenter
from .qty import ZERO, D
from .tableio import TableError, find_table, read_rows

TABLES = ("items", "bom", "demand", "receipts", "work_centers", "routings")

ALIASES = {
    "item": ("item", "part", "sku", "item_id"),
    "parent": ("parent", "parent_item", "assembly"),
    "component": ("component", "child", "component_item"),
    "qty_per": ("qty_per", "quantity_per", "qty"),
    "scrap_pct": ("scrap_pct", "scrap", "scrap_percent"),
    "lead_time": ("lead_time", "lt", "lead_time_periods"),
    "on_hand": ("on_hand", "onhand", "stock"),
    "order_id": ("order_id", "order", "po", "id"),
}


class DataError(ValueError):
    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("; ".join(problems[:5]) + (f" (+{len(problems) - 5} more)" if len(problems) > 5 else ""))


def _get(row: dict[str, str], key: str, default: str = "") -> str:
    for k in ALIASES.get(key, (key,)):
        if k in row and row[k] != "":
            return row[k]
    return default


def _num(row, key, where, problems, default=ZERO, allow_blank=True):
    raw = _get(row, key)
    if raw == "":
        if not allow_blank:
            problems.append(f"{where}: {key} is required")
        return default
    try:
        return D(raw)
    except ValueError:
        problems.append(f"{where}: {key} {raw!r} is not a number")
        return default


def _int(row, key, where, problems, default=0):
    v = _num(row, key, where, problems, default=None)
    if v is None:
        return default
    if v != v.to_integral_value():
        problems.append(f"{where}: {key} must be a whole number of periods, got {v}")
    return int(v)


def _period(row, where, periods, problems, col_names=("period",), date_names=("date", "due", "due_date")) -> int | None:
    for c in col_names:
        if row.get(c, "") != "":
            try:
                p = int(D(row[c]))
            except ValueError:
                problems.append(f"{where}: period {row[c]!r} is not a whole number")
                return None
            return max(0, min(p, len(periods) + 1))
    for c in date_names:
        if row.get(c, "") != "":
            try:
                return period_of(periods, parse_date(row[c]))
            except ConfigError as exc:
                problems.append(f"{where}: {exc}")
                return None
    problems.append(f"{where}: needs a period or a date")
    return None


def parse_items(rows: list[dict[str, str]], problems: list[str]) -> dict[str, Item]:
    items: dict[str, Item] = {}
    for i, r in enumerate(rows, start=2):
        where = f"items row {i}"
        name = _get(r, "item")
        if not name:
            problems.append(f"{where}: item is blank")
            continue
        if name in items:
            problems.append(f"{where}: duplicate item {name!r}")
            continue
        typ = (r.get("type", "") or "buy").strip().lower()
        if typ not in ("make", "buy"):
            problems.append(f"{where}: type must be make or buy, got {typ!r}")
        rule = (r.get("lot_rule", "") or "LFL").strip().upper().replace("-", "").replace("_", "")
        rule = {"L4L": "LFL", "LOTFORLOT": "LFL", "MINMAXMULT": "MINMAX"}.get(rule, rule)
        if rule not in LOT_RULES:
            problems.append(f"{where}: lot_rule must be one of {', '.join(LOT_RULES)}, got {rule!r}")
            rule = "LFL"
        poq = r.get("poq_periods", "")
        ad = r.get("annual_demand", "")
        items[name] = Item(
            item=name,
            description=r.get("description", ""),
            type=typ if typ in ("make", "buy") else "buy",
            uom=(r.get("uom", "") or "EA").strip().upper(),
            lead_time=_int(r, "lead_time", where, problems),
            lot_rule=rule,
            lot_qty=_num(r, "lot_qty", where, problems),
            min_qty=_num(r, "min_qty", where, problems),
            max_qty=_num(r, "max_qty", where, problems),
            multiple=_num(r, "multiple", where, problems),
            poq_periods=_int(r, "poq_periods", where, problems) if poq else None,
            annual_demand=_num(r, "annual_demand", where, problems) if ad else None,
            setup_cost=_num(r, "setup_cost", where, problems),
            holding_cost=_num(r, "holding_cost", where, problems),
            safety_stock=_num(r, "safety_stock", where, problems),
            scrap_pct=_num(r, "scrap_pct", where, problems),
            on_hand=_num(r, "on_hand", where, problems),
        )
    return items


def parse_bom(rows, problems) -> list[BomLine]:
    out = []
    for i, r in enumerate(rows, start=2):
        where = f"bom row {i}"
        parent, comp = _get(r, "parent"), _get(r, "component")
        if not parent or not comp:
            problems.append(f"{where}: parent and component are required")
            continue
        ef = et = None
        try:
            if r.get("effective_from"):
                ef = parse_date(r["effective_from"], f"{where} effective_from")
            if r.get("effective_to"):
                et = parse_date(r["effective_to"], f"{where} effective_to")
        except ConfigError as exc:
            problems.append(str(exc))
        out.append(BomLine(parent, comp, _num(r, "qty_per", where, problems, allow_blank=False),
                           _num(r, "scrap_pct", where, problems), ef, et, row=i))
    return out


def parse_demand(rows, periods, problems) -> list[Demand]:
    out = []
    for i, r in enumerate(rows, start=2):
        where = f"demand row {i}"
        item = _get(r, "item")
        p = _period(r, where, periods, problems)
        if not item or p is None:
            if not item:
                problems.append(f"{where}: item is blank")
            continue
        q = _num(r, "qty", where, problems, allow_blank=False)
        if q < 0:
            problems.append(f"{where}: qty is negative")
            continue
        out.append(Demand(item, p, q, r.get("ref", "") or f"demand row {i}", row=i))
    return out


def parse_receipts(rows, periods, problems) -> list[Receipt]:
    out = []
    for i, r in enumerate(rows, start=2):
        where = f"receipts row {i}"
        item = _get(r, "item")
        p = _period(r, where, periods, problems)
        if not item or p is None:
            if not item:
                problems.append(f"{where}: item is blank")
            continue
        q = _num(r, "qty", where, problems, allow_blank=False)
        if q < 0:
            problems.append(f"{where}: qty is negative")
            continue
        out.append(Receipt(_get(r, "order_id") or f"SR-{i}", item, p, q, row=i))
    return out


def parse_work_centers(rows, problems) -> dict[str, WorkCenter]:
    out = {}
    for i, r in enumerate(rows, start=2):
        name = r.get("work_center", "")
        if not name:
            problems.append(f"work_centers row {i}: work_center is blank")
            continue
        out[name] = WorkCenter(name, _num(r, "hours_per_day", f"work_centers row {i}", problems, allow_blank=False))
    return out


def parse_routings(rows, problems) -> list[Routing]:
    out = []
    for i, r in enumerate(rows, start=2):
        where = f"routings row {i}"
        item, wc = _get(r, "item"), r.get("work_center", "")
        if not item or not wc:
            problems.append(f"{where}: item and work_center are required")
            continue
        out.append(Routing(item, wc, _num(r, "hours_per_unit", where, problems, allow_blank=False),
                           _num(r, "setup_hours", where, problems)))
    return out


def load_dataset(folder: str | os.PathLike) -> Dataset:
    base = Path(folder)
    if not base.is_dir():
        raise DataError([f"data folder not found: {base}"])
    settings_path = base / "settings.toml"
    try:
        settings = load_settings(settings_path)
    except ConfigError as exc:
        raise DataError([str(exc)]) from None
    periods = build_periods(settings)
    problems: list[str] = []

    def rows(name: str, required: bool) -> list[dict[str, str]]:
        p = find_table(base, name)
        if p is None:
            if required:
                problems.append(f"missing table: {name}.csv (or {name}.xlsx)")
            return []
        try:
            return read_rows(p)
        except (TableError, OSError) as exc:
            problems.append(f"{p.name}: {exc}")
            return []

    ds = Dataset(
        settings=settings,
        periods=periods,
        items=parse_items(rows("items", True), problems),
        bom=parse_bom(rows("bom", False), problems),
        demand=parse_demand(rows("demand", True), periods, problems),
        receipts=parse_receipts(rows("receipts", False), periods, problems),
        work_centers=parse_work_centers(rows("work_centers", False), problems),
        routings=parse_routings(rows("routings", False), problems),
        name=base.resolve().name,
    )
    if problems:
        raise DataError(problems)
    return ds
