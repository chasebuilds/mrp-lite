import random
from decimal import Decimal

from mrp_lite.engine import run_mrp
from mrp_lite.pegging import Pegger, allocate, render_tree
from mrp_lite.synth import random_dataset
from test_netting import _lamp_and_clip

TINY = Decimal("1e-18")  # 28-digit Decimal division (scrap yields) leaves last-digit residue


def test_pegging_hand_worked():
    # Order ids follow planning order (low-level code, then name): CLIP P0001, LAMP P0002, ARM P0003, SCREW P0004.
    # SCREW demand slices: P1 ARM order 30; P2 CLIP order 5, LAMP order 20 (independent first, then by ref).
    # Supplies FIFO: on hand 40 -> 30 to ARM slice, 5 to CLIP slice, 5 to LAMP slice; P0004 (15) -> 15 to LAMP slice.
    # LAMP slice is 20 screws for LAMP order P0002 (10 lamps): P0004 covers 15/20 of it -> 7.5 lamps of demand LAMP-D3.
    plan = run_mrp(_lamp_and_clip())
    assert [(o.id, o.item) for o in plan.orders] == [("P0001", "CLIP"), ("P0002", "LAMP"), ("P0003", "ARM"), ("P0004", "SCREW")]
    peg = Pegger(plan).peg("P0004")
    assert [(c["kind"], c["qty"], c["parent_order"]) for c in peg["covers"]] == [("dependent", "15", "P0002")]
    assert peg["covers"][0]["parent"]["covers"] == [{"qty": "10", "kind": "independent", "item": "LAMP", "period": 3, "ref": "LAMP-D3"}]
    assert peg["top_level"] == [{"kind": "demand", "item": "LAMP", "period": 3, "ref": "LAMP-D3", "qty": "7.5"}]
    text = "\n".join(render_tree(peg))
    assert "P0004 SCREW: receive 15 in period 2" in text and "demand LAMP-D3" in text


def test_pegging_through_two_levels():
    # ARM order P0003 (10) covers the whole ARM slice of LAMP order P0002 -> all 10 lamps
    plan = run_mrp(_lamp_and_clip())
    assert Pegger(plan).peg("P0003")["top_level"] == [{"kind": "demand", "item": "LAMP", "period": 3, "ref": "LAMP-D3", "qty": "10"}]


def test_allocation_invariants_on_random_plans():
    for seed in range(60):
        ds = random_dataset(random.Random(seed))
        plan = run_mrp(ds)
        peg = Pegger(plan)
        for name, ip in plan.items.items():
            allocs = allocate(ip)
            # every demand slice is fully covered
            for p in ip.pieces:
                got = sum((a.qty for a in allocs if a.piece is p), Decimal(0))
                assert abs(got - p.qty) < TINY, (seed, name, p)
            # no demand is pegged to a supply that arrives later
            for a in allocs:
                if a.piece is not None:
                    assert a.supply_period <= a.piece.period, (seed, name, a)
            # every planned order's receipt is fully pegged (demand or stock)
            for o in ip.orders:
                assert abs(sum((a.qty for a in peg.by_supply[o.id]), Decimal(0)) - o.receipt_qty) < TINY


def test_top_level_shares_sum_to_end_item_demand():
    # Every unit of LAMP demand is carried by LAMP orders or LAMP on hand; summing order pegs of the end item
    # plus on-hand pegs gives back the demand.
    plan = run_mrp(_lamp_and_clip())
    peg = Pegger(plan)
    total = sum((Decimal(t["qty"]) for o in plan.orders if o.item == "LAMP" for t in peg.peg(o.id)["top_level"]
                 if t["kind"] == "demand"), Decimal(0))
    assert total == 10
