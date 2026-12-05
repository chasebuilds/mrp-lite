from decimal import Decimal

import pytest

from conftest import item, make_ds
from mrp_lite.bom import find_cycles, low_level_codes, validate
from mrp_lite.engine import PlanningError, run_mrp
from mrp_lite.model import BomLine


def _codes(issues):
    return [i.code for i in issues]


def test_cycle_reports_the_loop_path():
    edges = {"A": ["B"], "B": ["C"], "C": ["A"], "D": ["D"], "E": ["A"]}
    cycles = find_cycles(edges)
    assert ["A", "B", "C", "A"] in cycles
    assert ["D", "D"] in cycles
    assert len(cycles) == 2  # E -> A enters the loop but is not part of it


def test_cycle_found_through_validate_and_blocks_planning():
    items = [item(n, type="make") for n in ("KIT", "SUB", "PART")]
    ds = make_ds(items, bom=[("KIT", "SUB", 1), ("SUB", "PART", 1), ("PART", "SUB", 2)], demand={"KIT": {1: 1}})
    issues = validate(ds)
    msgs = [i.message for i in issues if i.code == "BOM_CYCLE"]
    assert msgs == ["BOM loop: PART -> SUB -> PART"]
    with pytest.raises(PlanningError):
        run_mrp(ds)


def test_deep_bom_does_not_hit_recursion_limit():
    n = 3000
    edges = {f"I{k}": [f"I{k + 1}"] for k in range(n)}
    assert find_cycles(edges) == []
    edges[f"I{n}"] = ["I0"]
    assert len(find_cycles(edges)[0]) == n + 2


def test_missing_items_and_bad_quantities():
    ds = make_ds([item("KIT", type="make"), item("SCREW")],
                 bom=[("KIT", "GHOST", 1), ("KIT", "SCREW", 0)], demand={"KIT": {1: 1}, "NOPE": {1: 1}})
    codes = _codes(validate(ds))
    assert codes.count("MISSING_ITEM") == 2
    assert "BAD_QTY_PER" in codes


def test_unit_checks():
    ds = make_ds([item("ARM", type="make"), item("SCREW", uom="EA"), item("GLUE", uom="ML"), item("WIDGET", uom="BLOB")],
                 bom=[("ARM", "SCREW", Decimal("2.5")), ("ARM", "GLUE", Decimal("0.5")), ("ARM", "WIDGET", 1)],
                 demand={"ARM": {1: 1}})
    issues = validate(ds)
    frac = [i.item for i in issues if i.code == "UOM_FRACTION"]
    assert frac == ["SCREW"]  # 0.5 ML of glue is fine
    assert [i.item for i in issues if i.code == "UOM_UNKNOWN"] == ["WIDGET"]


def test_orphans_and_structure_warnings():
    ds = make_ds([item("KIT", type="make"), item("SCREW"), item("DUST"), item("SUB", type="make"), item("BUYKIT")],
                 bom=[("KIT", "SCREW", 1), ("KIT", "SUB", 1), ("BUYKIT", "SCREW", 1)], demand={"KIT": {1: 1}})
    by = {(i.code, i.item) for i in validate(ds)}
    assert ("ORPHAN", "DUST") in by
    assert ("MAKE_NO_BOM", "SUB") in by
    assert ("BUY_HAS_BOM", "BUYKIT") in by
    assert ("NO_DEMAND", "BUYKIT") in by


def test_lot_parameter_errors():
    ds = make_ds([item("A", lot_rule="FOQ"), item("B", lot_rule="MINMAX", min_qty=50, max_qty=10),
                  item("C", lot_rule="EOQ")], demand={"A": {1: 1}, "B": {1: 1}, "C": {1: 1}})
    issues = validate(ds)
    assert sum(1 for i in issues if i.code == "LOT_PARAM" and i.severity == "error") == 2
    assert any(i.code == "LOT_PARAM" and i.item == "C" and i.severity == "warning" for i in issues)


def test_low_level_codes_diamond_and_depth():
    # KIT -> SUB -> SCREW and KIT -> SCREW: SCREW's lowest appearance is level 2
    bom = [BomLine("KIT", "SUB", Decimal(1)), BomLine("SUB", "SCREW", Decimal(1)), BomLine("KIT", "SCREW", Decimal(1))]
    assert low_level_codes(["KIT", "SUB", "SCREW", "LONER"], bom) == {"KIT": 0, "SUB": 1, "SCREW": 2, "LONER": 0}


def test_overlapping_duplicate_lines_warned():
    ds = make_ds([item("KIT", type="make"), item("SCREW")], bom=[("KIT", "SCREW", 1), ("KIT", "SCREW", 2)],
                 demand={"KIT": {1: 1}})
    assert "DUPLICATE_LINE" in _codes(validate(ds))
