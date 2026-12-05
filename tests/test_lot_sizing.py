"""Hand-worked lot-sizing examples. Each comment shows the arithmetic period by period.
Notation: avail = previous PAB + scheduled receipts - gross; net = SS - avail when avail < SS."""

from decimal import Decimal

from conftest import item, make_ds, row
from mrp_lite.engine import run_mrp


def test_lot_for_lot():
    # on hand 20, SS 0, LT 1
    # P1: 20 - 10 = 10            no order, PAB 10
    # P2: 10 - 30 = -20 -> net 20  receipt 20, PAB 0, release in P1
    # P3: 0 - 0 = 0                PAB 0
    # P4: 0 - 25 = -25 -> net 25   receipt 25, PAB 0, release in P3
    ds = make_ds([item("KNOB", lead_time=1, on_hand=20)], demand={"KNOB": {1: 10, 2: 30, 4: 25}}, horizon=5)
    plan = run_mrp(ds)
    assert row(plan, "KNOB", "gross") == [10, 30, 0, 25, 0]
    assert row(plan, "KNOB", "poh") == [10, 0, 0, 0, 0]
    assert row(plan, "KNOB", "net") == [0, 20, 0, 25, 0]
    assert row(plan, "KNOB", "receipts") == [0, 20, 0, 25, 0]
    assert row(plan, "KNOB", "releases") == [20, 0, 25, 0, 0]


def test_fixed_order_quantity_orders_whole_lots():
    # FOQ 50, on hand 20
    # P1: 20 - 10 = 10                         PAB 10
    # P2: 10 - 30 = -20 -> one lot  = 50        PAB 30
    # P3: 30 - 40 = -10 -> one lot  = 50        PAB 40
    # P4: 40 - 25 = 15                         PAB 15
    # P5: 15 - 70 = -55 -> ceil(55/50)=2 lots  = 100, PAB 45
    ds = make_ds([item("BOLT", lot_rule="FOQ", lot_qty=50, on_hand=20)],
                 demand={"BOLT": {1: 10, 2: 30, 3: 40, 4: 25, 5: 70}}, horizon=5)
    plan = run_mrp(ds)
    assert row(plan, "BOLT", "receipts") == [0, 50, 50, 0, 100]
    assert row(plan, "BOLT", "poh") == [10, 30, 40, 15, 45]


def test_eoq_from_given_annual_demand():
    # EOQ = sqrt(2 * D * S / H) = sqrt(2 * 1040 * 50 / 4) = sqrt(26000) = 161.245... -> rounded up to 162
    # 20 per week, on hand 0: P1 net 20 -> order max(20, 162) = 162, PAB 142, then 122, 102, ... P8 = 142 - 7*20 = 2
    ds = make_ds([item("SHADE", lot_rule="EOQ", annual_demand=1040, setup_cost=50, holding_cost=4)],
                 demand={"SHADE": dict.fromkeys(range(1, 9), 20)}, horizon=8)
    plan = run_mrp(ds)
    assert plan.items["SHADE"].eoq == Decimal(162)
    assert row(plan, "SHADE", "receipts") == [162, 0, 0, 0, 0, 0, 0, 0]
    assert row(plan, "SHADE", "poh")[-1] == 2


def test_eoq_never_orders_less_than_net():
    # same EOQ 162, but P1 needs 200 -> order max(200, 162) = 200
    ds = make_ds([item("SHADE", lot_rule="EOQ", annual_demand=1040, setup_cost=50, holding_cost=4)],
                 demand={"SHADE": {1: 200}}, horizon=3)
    assert row(run_mrp(ds), "SHADE", "receipts") == [200, 0, 0]


def test_eoq_estimates_annual_demand_from_horizon():
    # 8 weekly buckets of 50 -> 400 in horizon -> annual 400 * 52 / 8 = 2600
    # EOQ = sqrt(2 * 2600 * 100 / 5.2) = sqrt(100000) = 316.2 -> 317
    ds = make_ds([item("ARM", lot_rule="EOQ", setup_cost=100, holding_cost=5.2)],
                 demand={"ARM": dict.fromkeys(range(1, 9), 50)}, horizon=8)
    assert run_mrp(ds).items["ARM"].eoq == Decimal(317)


def test_period_order_quantity_fixed_periods():
    # POQ 3 periods, on hand 0, demand 10, 20, 30, 40, 50, 60
    # P1: net 10; cover P1..P3 = 10 + 20 + 30 = 60 -> receipt 60, PAB 50, 30, 0
    # P4: net 40; cover P4..P6 = 40 + 50 + 60 = 150 -> receipt 150, PAB 110, 60, 0
    ds = make_ds([item("LENS", lot_rule="POQ", poq_periods=3)],
                 demand={"LENS": {1: 10, 2: 20, 3: 30, 4: 40, 5: 50, 6: 60}}, horizon=6)
    plan = run_mrp(ds)
    assert row(plan, "LENS", "receipts") == [60, 0, 0, 150, 0, 0]
    assert row(plan, "LENS", "poh") == [50, 30, 0, 110, 60, 0]


def test_period_order_quantity_derived_from_eoq():
    # EOQ 317 (see above) / average 50 per period = 6.34 -> 6 periods per order
    ds = make_ds([item("ARM", lot_rule="POQ", setup_cost=100, holding_cost=5.2)],
                 demand={"ARM": dict.fromkeys(range(1, 9), 50)}, horizon=8)
    plan = run_mrp(ds)
    assert plan.items["ARM"].poq == 6
    # P1 covers P1..P6 = 300; P7 covers P7..P8 (horizon end) = 100
    assert row(plan, "ARM", "receipts") == [300, 0, 0, 0, 0, 0, 100, 0]


def test_poq_cover_respects_later_scheduled_receipt():
    # POQ 3, demand 10/period, open order of 100 arrives P2
    # P1: net 10; cover = 0 - (0 + 100 - 30) = -70 -> max(net 10, -70) = 10
    ds = make_ds([item("LENS", lot_rule="POQ", poq_periods=3)], demand={"LENS": {1: 10, 2: 10, 3: 10}},
                 receipts=[("PO-1", "LENS", 2, 100)], horizon=3)
    assert row(run_mrp(ds), "LENS", "receipts") == [10, 0, 0]


def test_min_max_with_multiples():
    # min 40, max 100, multiple 25, on hand 0
    # P1: net 10 -> max(10, 40) = 40 -> next multiple of 25 = 50. PAB 40
    # P2: 40 - 260 = -220 -> 225 (multiple) > max 100
    #     cap = floor(100 / 25) * 25 = 100 -> 2 orders of 100, remainder 25 -> max(25, 40) = 40 -> 50
    #     receipts 100 + 100 + 50 = 250, PAB 30
    ds = make_ds([item("TUBE", lot_rule="MINMAX", min_qty=40, max_qty=100, multiple=25)],
                 demand={"TUBE": {1: 10, 2: 260}}, horizon=2)
    plan = run_mrp(ds)
    p2 = sorted(o.receipt_qty for o in plan.orders if o.receipt_period == 2)
    assert p2 == [50, 100, 100]
    assert row(plan, "TUBE", "poh") == [40, 30]


def test_min_max_cap_rounds_down_to_a_multiple():
    # max 90 with multiple 25 -> largest legal order is 75; net 160 -> 175 -> 75 + 75 + 25
    ds = make_ds([item("TUBE", lot_rule="MINMAX", max_qty=90, multiple=25)], demand={"TUBE": {1: 160}}, horizon=1)
    assert sorted(o.receipt_qty for o in run_mrp(ds).orders) == [25, 75, 75]


def test_planned_orders_round_up_to_order_decimals():
    # net 10.01 kg with order_decimals 1 -> 10.1 (rounded up, never down)
    ds = make_ds([item("RESIN", uom="KG")], demand={"RESIN": {1: Decimal("10.01")}}, horizon=1, order_decimals=1)
    assert run_mrp(ds).orders[0].receipt_qty == Decimal("10.1")
    ds = make_ds([item("RESIN", uom="KG")], demand={"RESIN": {1: Decimal("10.01")}}, horizon=1)
    assert run_mrp(ds).orders[0].receipt_qty == Decimal(11)
