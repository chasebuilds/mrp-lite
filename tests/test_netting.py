"""Hand-worked netting: safety stock, scrap, multi-level BOM with shared components, lead-time offsets,
calendars and effectivity."""

import datetime as dt
from decimal import Decimal

from conftest import MONDAY, item, make_ds, row
from mrp_lite.config import build_periods, period_of
from mrp_lite.engine import run_mrp
from mrp_lite.model import BomLine, Settings


def test_safety_stock_is_protected():
    # on hand 30, SS 20
    # P1: 30 - 5 = 25 >= 20               PAB 25
    # P2: 25 - 10 = 15 < 20 -> net 5      PAB 20
    # P3: 20 - 10 = 10 < 20 -> net 10     PAB 20
    ds = make_ds([item("CORD", on_hand=30, safety_stock=20)], demand={"CORD": {1: 5, 2: 10, 3: 10}}, horizon=3)
    plan = run_mrp(ds)
    assert row(plan, "CORD", "net") == [0, 5, 10]
    assert row(plan, "CORD", "poh") == [25, 20, 20]


def test_safety_stock_rebuilt_even_without_demand():
    # on hand 5 below SS 20 with no demand: P1 net = 20 - 5 = 15
    ds = make_ds([item("CORD", on_hand=5, safety_stock=20)], demand={}, horizon=2)
    assert row(run_mrp(ds), "CORD", "receipts") == [15, 0]


def test_item_scrap_grosses_up_the_release():
    # receipt 96 good units at 4% scrap -> start 96 / 0.96 = 100
    # receipt 50 -> 50 / 0.96 = 52.083 -> rounded up to 53
    ds = make_ds([item("BASE", type="make", scrap_pct=4)], demand={"BASE": {1: 96, 2: 50}}, horizon=2)
    plan = run_mrp(ds)
    assert [(o.receipt_qty, o.release_qty) for o in plan.orders] == [(96, 100), (50, 53)]


def test_bom_line_scrap_inflates_component_demand():
    # parent releases 100; component qty_per 2 with 20% line scrap -> 100 * 2 / 0.8 = 250
    ds = make_ds([item("ARM", type="make"), item("SPRING")], bom=[("ARM", "SPRING", 2, 20)],
                 demand={"ARM": {1: 100}}, horizon=1)
    assert row(run_mrp(ds), "SPRING", "gross") == [250]


def _lamp_and_clip():
    # LAMP needs 1 ARM and 2 SCREW; CLIP needs 1 SCREW; ARM needs 3 SCREW.
    # SCREW appears at level 1 (under LAMP and CLIP) and level 2 (under ARM) -> low-level code 2.
    items = [item("LAMP", type="make", lead_time=1), item("CLIP", type="make", lead_time=1),
             item("ARM", type="make", lead_time=1), item("SCREW", lead_time=1, on_hand=40)]
    bom = [("LAMP", "ARM", 1), ("LAMP", "SCREW", 2), ("CLIP", "SCREW", 1), ("ARM", "SCREW", 3)]
    return make_ds(items, bom=bom, demand={"LAMP": {3: 10}, "CLIP": {3: 5}}, horizon=5)


def test_multi_level_with_shared_component():
    plan = run_mrp(_lamp_and_clip())
    assert plan.llc == {"LAMP": 0, "CLIP": 0, "ARM": 1, "SCREW": 2}
    # LAMP: receive 10 in P3, release P2.  CLIP: receive 5 in P3, release P2.
    # ARM: gross P2 = 10 -> receive P2, release P1.
    assert row(plan, "ARM", "gross") == [0, 10, 0, 0, 0]
    assert row(plan, "ARM", "releases") == [10, 0, 0, 0, 0]
    # SCREW gross: P1 = ARM 10 * 3 = 30; P2 = LAMP 10 * 2 + CLIP 5 * 1 = 25
    assert row(plan, "SCREW", "gross") == [30, 25, 0, 0, 0]
    # SCREW: P1 40 - 30 = 10; P2 10 - 25 = -15 -> receive 15 in P2, release P1
    assert row(plan, "SCREW", "poh") == [10, 0, 0, 0, 0]
    assert row(plan, "SCREW", "releases") == [15, 0, 0, 0, 0]


def test_lead_time_crossing_horizon_start_is_past_due():
    # LT 3, need 10 in P2 -> release in P2 - 3 = P-1, which is 2 periods before P1 -> past due.
    # The release is placed in P1 (PD column) and the component is needed in P1.
    ds = make_ds([item("KIT", type="make", lead_time=3), item("CARD")], bom=[("KIT", "CARD", 1)],
                 demand={"KIT": {2: 10}}, horizon=4)
    plan = run_mrp(ds)
    o = plan.orders[0]
    assert (o.receipt_period, o.release_period, o.past_due, o.bucket) == (2, -1, True, 1)
    assert plan.items["KIT"].releases[0] == 10  # PD column
    assert row(plan, "CARD", "gross") == [10, 0, 0, 0]
    pd = [m for m in plan.messages if m.code == "PAST_DUE"]
    assert len(pd) == 1 and "2 period(s) late" in pd[0].text


def test_lead_time_skips_closed_weeks():
    # week 2 is a full shutdown (all 7 days holiday). Receipt in P4 with LT 2:
    # P3 open (1 left), P2 closed (skip), P1 open (0 left) -> release P1
    shutdown = [MONDAY + dt.timedelta(days=7 + k) for k in range(7)]
    ds = make_ds([item("PART", lead_time=2, on_hand=0)], demand={"PART": {4: 5}}, horizon=4, holidays=shutdown)
    assert ds.periods[1].working_days == 0
    assert run_mrp(ds).orders[0].release_period == 1


def test_daily_buckets_skip_non_working_days():
    # Friday start, daily buckets: periods are Fri, Mon, Tue, Wed, Thu. A Saturday date maps back to Friday.
    fri = dt.date(2027, 1, 8)
    s = Settings(start=fri, bucket="day", horizon=5)
    per = build_periods(s)
    assert [p.start.isoformat() for p in per] == ["2027-01-08", "2027-01-11", "2027-01-12", "2027-01-13", "2027-01-14"]
    assert period_of(per, dt.date(2027, 1, 9)) == 1
    assert period_of(per, dt.date(2027, 1, 7)) == 0
    assert period_of(per, dt.date(2027, 1, 20)) == 6


def test_bom_effectivity_switches_component_by_release_date():
    # LAMP uses LED5 until 2027-01-17 and LED7 from 2027-01-18 (start of P3). LT 0, demand 10/week.
    items = [item("LAMP", type="make"), item("LED5"), item("LED7")]
    ds = make_ds(items, demand={"LAMP": dict.fromkeys(range(1, 5), 10)}, horizon=4)
    ds.bom = [BomLine("LAMP", "LED5", Decimal(1), eff_to=dt.date(2027, 1, 17)),
              BomLine("LAMP", "LED7", Decimal(1), eff_from=dt.date(2027, 1, 18))]
    plan = run_mrp(ds)
    assert row(plan, "LED5", "gross") == [10, 10, 0, 0]
    assert row(plan, "LED7", "gross") == [0, 0, 10, 10]


def test_past_due_demand_and_receipts_land_in_period_one():
    ds = make_ds([item("SHADE", on_hand=0)], demand={"SHADE": {0: 7, 2: 3}},
                 receipts=[("PO-9", "SHADE", 0, 4)], horizon=2)
    plan = run_mrp(ds)
    assert row(plan, "SHADE", "gross") == [7, 3]
    assert row(plan, "SHADE", "sched") == [4, 0]
    codes = {m.code for m in plan.messages}
    assert {"PAST_DUE_DEMAND", "PAST_DUE_RECEIPT"} <= codes
