"""Synthetic data: the desk-lamp example dataset, and random BOMs for the differential eval.
Every product, part and number here is invented."""

from __future__ import annotations

import datetime as dt
import os
import random
from decimal import Decimal
from pathlib import Path

from .config import build_periods
from .model import LOT_RULES, BomLine, Dataset, Demand, Item, Receipt, Routing, Settings, WorkCenter
from .tableio import write_csv

START = dt.date(2027, 1, 4)  # a Monday

ITEM_HEADER = ["item", "description", "type", "uom", "lead_time", "lot_rule", "lot_qty", "min_qty", "max_qty", "multiple",
               "poq_periods", "annual_demand", "setup_cost", "holding_cost", "safety_stock", "scrap_pct", "on_hand"]

# item, description, type, uom, lt, rule, lot_qty, min, max, multiple, poq, annual, setup, holding, ss, scrap, on_hand
EXAMPLE_ITEMS = [
    ("LAMP-KIT", "Desk lamp kit", "make", "EA", 1, "LFL", "", "", "", "", "", "", "", "", 10, "", 170),
    ("CLIP-KIT", "Clip light kit", "make", "EA", 1, "POQ", "", "", "", "", 2, "", "", "", 0, "", 45),
    ("BASE-ASM", "Weighted base assembly", "make", "EA", 1, "FOQ", 120, "", "", "", "", "", "", "", 0, 2, 150),
    ("ARM-ASM", "Spring arm assembly", "make", "EA", 1, "EOQ", "", "", "", "", "", "", 60, 2.5, 0, 3, 230),
    ("SHADE", "Aluminum shade", "buy", "EA", 2, "MINMAX", "", 100, 400, 50, "", "", "", "", 0, "", 260),
    ("LED-MOD", "LED module 5W", "buy", "EA", 3, "POQ", "", "", "", "", 3, "", "", "", 40, "", 420),
    ("LED-MOD2", "LED module 7W (replaces 5W on the lamp)", "buy", "EA", 3, "LFL", "", "", "", "", "", "", "", "", 0, "", 0),
    ("CORD-SET", "Inline switch cord set", "buy", "EA", 2, "FOQ", 200, "", "", "", "", "", "", "", 20, "", 200),
    ("BASE-PLATE", "Powder-coated base plate", "buy", "EA", 2, "LFL", "", "", "", "", "", "", "", "", 0, "", 300),
    ("STEEL-WEIGHT", "Steel weight puck", "buy", "EA", 3, "EOQ", "", "", "", "", "", "", 40, 0.8, 0, "", 60),
    ("ARM-TUBE", "Arm tube 300 mm", "buy", "EA", 2, "MINMAX", "", 200, 1000, 100, "", "", "", "", 0, "", 1100),
    ("SPRING", "Tension spring", "buy", "EA", 1, "FOQ", 500, "", "", "", "", "", "", "", 0, "", 1000),
    ("M4-SCREW", "M4 x 10 screw", "buy", "EA", 1, "FOQ", 2000, "", "", "", "", "", "", "", 200, "", 4000),
    ("CLAMP", "Spring clamp", "buy", "EA", 2, "LFL", "", "", "", "", "", "", "", "", 0, "", 30),
    ("INSTR", "Printed instruction card", "buy", "SHEET", 1, "LFL", "", "", "", "", "", "", "", "", 0, "", 300),
    ("THREADLOCK", "Thread locker", "buy", "ML", 2, "FOQ", 250, "", "", "", "", "", "", "", 0, "", 300),
]

BOM_HEADER = ["parent", "component", "qty_per", "scrap_pct", "effective_from", "effective_to"]
EXAMPLE_BOM = [
    ("LAMP-KIT", "BASE-ASM", 1, "", "", ""),
    ("LAMP-KIT", "ARM-ASM", 1, "", "", ""),
    ("LAMP-KIT", "SHADE", 1, "", "", ""),
    ("LAMP-KIT", "LED-MOD", 1, "", "", "2027-02-14"),
    ("LAMP-KIT", "LED-MOD2", 1, "", "2027-02-15", ""),
    ("LAMP-KIT", "CORD-SET", 1, "", "", ""),
    ("LAMP-KIT", "INSTR", 1, "", "", ""),
    ("CLIP-KIT", "CLAMP", 1, "", "", ""),
    ("CLIP-KIT", "LED-MOD", 1, "", "", ""),
    ("CLIP-KIT", "CORD-SET", 1, "", "", ""),
    ("CLIP-KIT", "M4-SCREW", 2, "", "", ""),
    ("CLIP-KIT", "INSTR", 1, "", "", ""),
    ("BASE-ASM", "BASE-PLATE", 1, "", "", ""),
    ("BASE-ASM", "STEEL-WEIGHT", 1, "", "", ""),
    ("BASE-ASM", "M4-SCREW", 4, 2, "", ""),
    ("ARM-ASM", "ARM-TUBE", 2, "", "", ""),
    ("ARM-ASM", "SPRING", 2, "", "", ""),
    ("ARM-ASM", "M4-SCREW", 3, 2, "", ""),
    ("ARM-ASM", "THREADLOCK", 0.5, 5, "", ""),
]

SETTINGS_TOML = """# mrp-lite settings (synthetic example)
[planning]
start = "2027-01-04"      # first planning period starts here
bucket = "week"           # week | day
horizon = 12              # periods
order_decimals = 0        # planned orders round UP to this many decimals
reschedule_tolerance = 0  # periods of slack before expedite / de-expedite fires

[calendar]
weekend = ["sat", "sun"]
holidays = ["2027-01-18", "2027-02-15"]
"""


def example_demand(seed: int) -> list[tuple]:
    rng = random.Random(seed)
    rows = [("LAMP-KIT", "", "2026-12-28", 25, "SO-0991 (late)")]
    base = [70, 70, 75, 80, 90, 95, 85, 80, 90, 100, 110, 120]
    for w, b in enumerate(base, start=1):
        rows.append(("LAMP-KIT", w, "", b + rng.randint(-8, 8), f"MPS-LAMP-W{w:02d}"))
        if w % 2 == 1:
            rows.append(("CLIP-KIT", w, "", rng.choice([30, 40, 50, 60]), f"MPS-CLIP-W{w:02d}"))
    rows.append(("SHADE", 4, "", 12, "SVC-0042 spare shades"))
    rows.append(("CORD-SET", 6, "", 15, "SVC-0057 spare cords"))
    return rows


EXAMPLE_RECEIPTS = [
    ("PO-5101", "SHADE", "", "2027-01-20", 200),
    ("PO-5102", "CORD-SET", 1, "", 200),
    ("PO-5103", "ARM-TUBE", 9, "", 400),
    ("PO-5104", "CLAMP", "", "2026-12-30", 40),
    ("PO-5105", "SPRING", 8, "", 500),
    ("WO-7001", "BASE-ASM", 1, "", 60),
    ("PO-5106", "THREADLOCK", 10, "", 250),
]

EXAMPLE_WORK_CENTERS = [("ASSEMBLY", 6), ("MACHINING", 4)]
EXAMPLE_ROUTINGS = [
    ("LAMP-KIT", "ASSEMBLY", 0.25, 0.5),
    ("CLIP-KIT", "ASSEMBLY", 0.15, 0.5),
    ("BASE-ASM", "MACHINING", 0.06, 1.5),
    ("ARM-ASM", "MACHINING", 0.05, 2),
]


def write_example(out_dir: str | os.PathLike, seed: int = 7) -> list[Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "settings.toml").write_text(SETTINGS_TOML, encoding="utf-8", newline="\n")
    return [
        out / "settings.toml",
        write_csv(out / "items.csv", ITEM_HEADER, EXAMPLE_ITEMS),
        write_csv(out / "bom.csv", BOM_HEADER, EXAMPLE_BOM),
        write_csv(out / "demand.csv", ["item", "period", "date", "qty", "ref"], example_demand(seed)),
        write_csv(out / "receipts.csv", ["order_id", "item", "period", "date", "qty"], EXAMPLE_RECEIPTS),
        write_csv(out / "work_centers.csv", ["work_center", "hours_per_day"], EXAMPLE_WORK_CENTERS),
        write_csv(out / "routings.csv", ["item", "work_center", "hours_per_unit", "setup_hours"], EXAMPLE_ROUTINGS),
    ]


def _dec(x: float, places: int = 2) -> Decimal:
    return Decimal(str(round(x, places)))


def random_dataset(rng: random.Random, max_levels: int = 4) -> Dataset:
    """A random acyclic multi-level BOM with shared components, random lot rules, scrap, safety stock,
    lead times, on hand, open orders, effectivity windows and holidays."""
    bucket = "week" if rng.random() < 0.8 else "day"
    horizon = rng.randint(8, 20)
    holidays = set()
    if rng.random() < 0.5:
        for _ in range(rng.randint(1, 6)):
            holidays.add(START + dt.timedelta(days=rng.randint(0, horizon * 7)))
    if bucket == "week" and rng.random() < 0.25:  # a whole closed week
        w = rng.randint(1, horizon - 1)
        holidays |= {START + dt.timedelta(days=7 * w + k) for k in range(7)}
    settings = Settings(start=START, bucket=bucket, horizon=horizon, order_decimals=rng.choice([0, 0, 0, 1, 2]),
                        holidays=frozenset(holidays))
    periods = build_periods(settings)

    levels: list[list[str]] = []
    n = 0
    for lvl in range(rng.randint(2, max_levels)):
        size = rng.randint(1, 3) if lvl == 0 else rng.randint(2, 5)
        levels.append([f"L{lvl}-{n + k}" for k in range(size)])
        n += size
    items: dict[str, Item] = {}
    bom: list[BomLine] = []
    for lvl, names in enumerate(levels):
        for name in names:
            rule = rng.choice(LOT_RULES)
            it = Item(item=name, type="make" if lvl < len(levels) - 1 else "buy", uom=rng.choice(["EA", "EA", "KG"]),
                      lead_time=rng.randint(0, 3), lot_rule=rule,
                      safety_stock=_dec(rng.choice([0, 0, 5, 20, rng.uniform(0, 30)])),
                      scrap_pct=_dec(rng.choice([0, 0, 0, 2, 5, rng.uniform(0, 15)])),
                      on_hand=_dec(rng.choice([0, 10, 50, rng.uniform(0, 300)]) if rng.random() < 0.5
                                   else rng.uniform(300, 4000)))
            if rule == "FOQ":
                it.lot_qty = _dec(rng.choice([25, 50, 100, rng.uniform(5, 200)]))
            elif rule in ("EOQ", "POQ"):
                it.setup_cost = _dec(rng.uniform(20, 300))
                it.holding_cost = _dec(rng.uniform(0.5, 10))
                if rule == "POQ" and rng.random() < 0.5:
                    it.poq_periods = rng.randint(1, 4)
            elif rule == "MINMAX":
                it.multiple = _dec(rng.choice([0, 5, 10, 25]), 0)
                it.min_qty = _dec(rng.choice([0, 20, 50]), 0)
                lo = max(it.min_qty, it.multiple, Decimal(1))
                it.max_qty = rng.choice([Decimal(0), lo * rng.randint(2, 8)])
            items[name] = it
        if lvl == 0:
            continue
        for parent in [p for lv in levels[:lvl] for p in lv]:
            for comp in names:
                if rng.random() < 0.45:
                    ef = et = None
                    if rng.random() < 0.15:
                        cut = START + dt.timedelta(days=rng.randint(0, horizon * 5))
                        ef, et = (cut, None) if rng.random() < 0.5 else (None, cut)
                    bom.append(BomLine(parent, comp, _dec(rng.choice([1, 1, 2, 3, rng.uniform(0.1, 4)])),
                                       _dec(rng.choice([0, 0, 0, 1, 5])), ef, et))
    # every non-top item needs at least one parent so it is reachable
    for lvl in range(1, len(levels)):
        for comp in levels[lvl]:
            if not any(b.component == comp for b in bom):
                bom.append(BomLine(rng.choice(levels[lvl - 1]), comp, Decimal(1)))
    demand = []
    tops = levels[0] + ([rng.choice(levels[1])] if len(levels) > 1 and rng.random() < 0.3 else [])
    for name in tops:
        for t in range(0, horizon + 1):
            if rng.random() < 0.7 and (t > 0 or rng.random() < 0.2):
                qty = rng.choice([rng.uniform(0, 80), rng.randint(0, 150)])
                demand.append(Demand(name, t, _dec(qty), f"D-{name}-{t}"))
    receipts = []
    for name in items:
        if rng.random() < 0.3:
            receipts.append(Receipt(f"SR-{name}", name, rng.randint(0, horizon), _dec(rng.uniform(10, 200))))
    wcs = {"WC1": WorkCenter("WC1", Decimal(8))}
    routings = [Routing(nm, "WC1", _dec(rng.uniform(0.01, 0.5)), _dec(rng.uniform(0, 2))) for nm, it in items.items()
                if it.type == "make"]
    return Dataset(settings, periods, items, bom, demand, receipts, wcs, routings, name="random")
