"""Plain data records shared by the loader, engine, checks and exports."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal

from .qty import ZERO

LOT_RULES = ("LFL", "FOQ", "EOQ", "POQ", "MINMAX")


@dataclass
class Item:
    item: str
    description: str = ""
    type: str = "buy"  # make | buy
    uom: str = "EA"
    lead_time: int = 0  # in planning periods
    lot_rule: str = "LFL"
    lot_qty: Decimal = ZERO  # FOQ size
    min_qty: Decimal = ZERO  # MINMAX
    max_qty: Decimal = ZERO  # MINMAX, 0 = no cap
    multiple: Decimal = ZERO  # MINMAX, 0 = none
    poq_periods: int | None = None  # POQ; blank = derived from EOQ
    annual_demand: Decimal | None = None  # EOQ/POQ; blank = estimated from the horizon
    setup_cost: Decimal = ZERO
    holding_cost: Decimal = ZERO  # per unit per year
    safety_stock: Decimal = ZERO
    scrap_pct: Decimal = ZERO  # item yield loss, percent of started units
    on_hand: Decimal = ZERO


@dataclass
class BomLine:
    parent: str
    component: str
    qty_per: Decimal
    scrap_pct: Decimal = ZERO  # component scrap at the parent operation, percent
    eff_from: dt.date | None = None
    eff_to: dt.date | None = None
    row: int = 0

    def effective(self, day: dt.date) -> bool:
        return (self.eff_from is None or self.eff_from <= day) and (self.eff_to is None or day <= self.eff_to)


@dataclass
class Demand:
    item: str
    period: int  # 0 = past due, 1..H in horizon, H+1 = beyond
    qty: Decimal
    ref: str = ""
    row: int = 0


@dataclass
class Receipt:
    order_id: str
    item: str
    period: int
    qty: Decimal
    row: int = 0


@dataclass
class WorkCenter:
    name: str
    hours_per_day: Decimal


@dataclass
class Routing:
    item: str
    work_center: str
    hours_per_unit: Decimal
    setup_hours: Decimal = ZERO


@dataclass
class Period:
    index: int  # 1-based
    start: dt.date
    end: dt.date
    working_days: int

    @property
    def open(self) -> bool:
        return self.working_days > 0

    @property
    def label(self) -> str:
        return self.start.isoformat()


@dataclass
class Settings:
    start: dt.date
    bucket: str = "week"  # week | day
    horizon: int = 12
    order_decimals: int = 0
    weekend: tuple[int, ...] = (5, 6)  # Monday = 0
    holidays: frozenset[dt.date] = frozenset()
    reschedule_tolerance: int = 0  # periods of slack before expedite/de-expedite fires


@dataclass
class Dataset:
    settings: Settings
    periods: list[Period]
    items: dict[str, Item]
    bom: list[BomLine] = field(default_factory=list)
    demand: list[Demand] = field(default_factory=list)
    receipts: list[Receipt] = field(default_factory=list)
    work_centers: dict[str, WorkCenter] = field(default_factory=dict)
    routings: list[Routing] = field(default_factory=list)
    name: str = "dataset"

    @property
    def horizon(self) -> int:
        return len(self.periods)

    def components_of(self, parent: str) -> list[BomLine]:
        return [b for b in self.bom if b.parent == parent]
