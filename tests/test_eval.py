import random
from decimal import Decimal

from conftest import item, make_ds
from mrp_lite.engine import run_mrp
from mrp_lite.evaluate import differential, lot_cost_table, render_markdown, wagner_whitin
from mrp_lite.naive import simulate
from mrp_lite.synth import random_dataset


def test_differential_small_run_is_clean():
    d = differential(25, seed=3)
    assert d.violations == 0 and d.failing_instances == 0
    assert d.orders > 0 and d.periods > 0


def test_simulator_catches_a_broken_plan():
    # LFL, on hand 0, need 10 in P2; drop the planned order and the simulator must complain.
    ds = make_ds([item("KNOB", lead_time=1)], demand={"KNOB": {2: 10}}, horizon=3)
    plan = run_mrp(ds)
    assert simulate(ds, plan.orders).violations == []
    assert simulate(ds, []).violations
    # wrong release period
    o = plan.orders[0]
    o.release_period += 1
    assert any("lead time" in v for v in simulate(ds, plan.orders).violations)


def test_random_datasets_are_valid_and_deterministic():
    a = random_dataset(random.Random(11))
    b = random_dataset(random.Random(11))
    assert [i.item for i in a.items.values()] == [i.item for i in b.items.values()]
    assert len(run_mrp(a).orders) == len(run_mrp(b).orders)


def test_wagner_whitin_hand_worked():
    # demand 10, 10; S 100, h 1: one order covering both = 100 + 1 * 10 = 110 < two orders 200
    assert wagner_whitin([10, 10], Decimal(100), Decimal(1)) == (Decimal(110), 1)
    # demand 10, 0, 10; S 10, h 1: two orders = 20 beats one order = 10 + 2 * 10 = 30
    assert wagner_whitin([10, 0, 10], Decimal(10), Decimal(1)) == (Decimal(20), 2)
    # leading zero demand needs no order
    assert wagner_whitin([0, 5], Decimal(10), Decimal(1)) == (Decimal(10), 1)


def test_cost_table_never_beats_the_optimum():
    t = lot_cost_table(seeds=3)
    for rows in t.values():
        for rule, r in rows.items():
            assert r["gap"] >= -1e-9, rule
    md = render_markdown(differential(5), t, 3)
    assert "| WW |" in md and "steady" in md and "lumpy" in md
