import datetime as dt

from conftest import MONDAY, item, make_ds
from mrp_lite.engine import run_mrp


def _msgs(plan, code):
    return [m for m in plan.messages if m.code == code]


def test_expedite_when_open_order_arrives_late():
    # on hand 10, demand 30 in P2. Without PO-1: 10 - 30 < 0 in P2 -> PO-1 (due P4) is needed in P2.
    ds = make_ds([item("SHADE", on_hand=10)], demand={"SHADE": {2: 30}}, receipts=[("PO-1", "SHADE", 4, 30)], horizon=5)
    m = _msgs(run_mrp(ds), "EXPEDITE")
    assert [(x.ref, x.period) for x in m] == [("PO-1", 2)]


def test_de_expedite_when_open_order_arrives_early():
    # on hand 10, demand 30 in P5: stock lasts until P5, PO-2 due P2 can move out to P5
    ds = make_ds([item("SHADE", on_hand=10)], demand={"SHADE": {5: 30}}, receipts=[("PO-2", "SHADE", 2, 30)], horizon=6)
    m = _msgs(run_mrp(ds), "DEEXPEDITE")
    assert [(x.ref, x.period) for x in m] == [("PO-2", 5)]


def test_cancel_when_open_order_is_never_needed():
    # on hand 100 covers the 30 of demand; PO-3 is not needed in the horizon
    ds = make_ds([item("SHADE", on_hand=100)], demand={"SHADE": {3: 30}}, receipts=[("PO-3", "SHADE", 2, 50)], horizon=4)
    assert [x.ref for x in _msgs(run_mrp(ds), "CANCEL")] == ["PO-3"]


def test_reschedule_tolerance_suppresses_small_moves():
    ds = make_ds([item("SHADE", on_hand=10)], demand={"SHADE": {3: 30}}, receipts=[("PO-4", "SHADE", 2, 30)], horizon=4)
    assert _msgs(run_mrp(ds), "DEEXPEDITE")
    ds.settings.reschedule_tolerance = 1
    assert not _msgs(run_mrp(ds), "DEEXPEDITE")


def test_second_receipt_is_judged_after_the_first():
    # on hand 0; demand 20 in P2 and 20 in P4. PO-A (P1, 20) needed P2 -> de-expedite to 2.
    # PO-B (P3, 20) needed when 0 + 20 - cumulative gross < 0 -> P4 -> de-expedite to 4.
    ds = make_ds([item("CLAMP")], demand={"CLAMP": {2: 20, 4: 20}},
                 receipts=[("PO-A", "CLAMP", 1, 20), ("PO-B", "CLAMP", 3, 20)], horizon=5)
    m = _msgs(run_mrp(ds), "DEEXPEDITE")
    assert [(x.ref, x.period) for x in m] == [("PO-A", 2), ("PO-B", 4)]


def test_negative_projected_on_hand_inside_lead_time():
    # on hand 5, LT 2, demand 10 in P1: firm supply is -5 in P1 (inside the lead time) -> message + past due order
    ds = make_ds([item("CORD", lead_time=2, on_hand=5)], demand={"CORD": {1: 10, 4: 10}}, horizon=4)
    plan = run_mrp(ds)
    neg = _msgs(plan, "NEGATIVE_POH")
    assert [(x.period, x.qty) for x in neg] == [(1, 5)]
    assert len(_msgs(plan, "PAST_DUE")) == 1


def test_no_negative_message_outside_lead_time():
    # shortage in P4 with LT 1: a new order released in P3 covers it, so no NEGATIVE_POH
    ds = make_ds([item("CORD", lead_time=1, on_hand=5)], demand={"CORD": {4: 10}}, horizon=4)
    assert not _msgs(run_mrp(ds), "NEGATIVE_POH")


def test_rough_cut_capacity_load_and_holiday():
    # 8 h/day; week 1 has 5 working days = 40 h, week 2 has a holiday = 32 h.
    # LAMP (LT 0) releases 100 in P1 and 60 in P2. Load = setup 2 + 0.5 h * qty.
    # P1: 2 + 50 = 52 > 40 -> overload by 12. P2: 2 + 30 = 32 = 32 -> fits.
    ds = make_ds([item("LAMP", type="make")], demand={"LAMP": {1: 100, 2: 60}}, horizon=2,
                 holidays=[MONDAY + dt.timedelta(days=8)], work_centers={"ASSEMBLY": 8},
                 routings=[("LAMP", "ASSEMBLY", 0.5, 2)])
    plan = run_mrp(ds)
    rows = [(r.period, r.load, r.available) for r in plan.capacity.rows]
    assert rows == [(1, 52, 40), (2, 32, 32)]
    over = _msgs(plan, "OVERLOAD")
    assert [(x.item, x.period, x.qty) for x in over] == [("ASSEMBLY", 1, 12)]
