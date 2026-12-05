import csv
import json
from decimal import Decimal
from pathlib import Path

import pytest

from mrp_lite.cli import main
from mrp_lite.engine import run_mrp
from mrp_lite.export import write_outputs
from mrp_lite.loader import DataError, load_dataset
from mrp_lite.qty import D, fmt, round_up
from mrp_lite.synth import write_example
from mrp_lite.tableio import guard, read_rows, sheet_name

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def example(tmp_path):
    folder = tmp_path / "data dir ü"  # spaces and non-ASCII in the path
    write_example(folder)
    return folder


def test_decimal_helpers():
    assert D("1_000.50") == Decimal("1000.50")
    assert D(0.1) == Decimal("0.1")
    assert D("") == 0
    with pytest.raises(ValueError):
        D("abc")
    with pytest.raises(ValueError):
        D("nan")
    assert round_up(Decimal("2.0001")) == 3
    assert fmt(Decimal("12.5000")) == "12.5" and fmt(Decimal("1E+2")) == "100" and fmt(Decimal("-0.00001")) == "0"


def test_formula_guard():
    assert guard("=HYPERLINK(1)") == "'=HYPERLINK(1)"
    assert guard("+1+1") == "'+1+1"
    assert guard("@SUM") == "'@SUM"
    assert guard("-5") == "-5" and guard("-2.5e3") == "-2.5e3"
    assert guard("plain") == "plain"


def test_sheet_names_are_safe_and_unique():
    used = set()
    a = sheet_name("A/B:C*?[x]", used)
    b = sheet_name("a/b:c*?[x]", used)
    assert a == "A_B_C___x_" and b != a and len(sheet_name("x" * 40, used)) == 31


def test_cli_validate_plan_peg(example, tmp_path, capsys):
    assert main(["validate", str(example)]) == 0
    assert "OK: no errors" in capsys.readouterr().out
    out = tmp_path / "out"
    assert main(["plan", str(example), "--out", str(out)]) == 0
    for f in ("mrp_grid.csv", "planned_orders.csv", "exceptions.csv", "capacity.csv", "issues.csv", "pegging.json", "report.html"):
        assert (out / f).is_file(), f
    grid = list(csv.reader((out / "mrp_grid.csv").open(encoding="utf-8")))
    assert grid[0][:3] == ["item", "row", "PD"] and len(grid[0]) == 15
    assert {r[1] for r in grid[1:]} == {"gross_requirements", "scheduled_receipts", "projected_on_hand", "net_requirements",
                                        "planned_order_receipts", "planned_order_releases"}
    pegs = json.loads((out / "pegging.json").read_text(encoding="utf-8"))
    assert pegs["orders"] and all("top_level" in p for p in pegs["orders"])
    capsys.readouterr()
    o = next(p for p in pegs["orders"] if p["item"] == "M4-SCREW")
    assert main(["peg", "M4-SCREW", str(o["receipt_period"]), "--data", str(example)]) == 0
    assert "top-level demand supported" in capsys.readouterr().out
    assert main(["peg", "M4-SCREW", "99", "--data", str(example)]) == 1


def test_export_guards_formula_text(example, tmp_path):
    ds = load_dataset(example)
    it = ds.items.pop("INSTR")
    it.item = "=CMD|calc"
    ds.items[it.item] = it
    for b in ds.bom:
        if b.component == "INSTR":
            b.component = it.item
    out = tmp_path / "o"
    write_outputs(run_mrp(ds), out, html=False)
    rows = list(csv.reader((out / "planned_orders.csv").open(encoding="utf-8")))
    names = {r[1] for r in rows[1:]}
    assert "'=CMD|calc" in names and "=CMD|calc" not in names


def test_xlsx_round_trip(example, tmp_path):
    pytest.importorskip("openpyxl")
    out = tmp_path / "x"
    write_outputs(run_mrp(load_dataset(example)), out, xlsx=True, html=False)
    import openpyxl

    wb = openpyxl.load_workbook(out / "mrp_plan.xlsx")
    assert {"planned_orders", "exceptions", "capacity", "mrp_grid", "LAMP-KIT"} <= set(wb.sheetnames)
    # items can also be read from xlsx
    src = tmp_path / "xl"
    write_example(src)
    wb2 = openpyxl.Workbook()
    ws = wb2.active
    for r in csv.reader((src / "items.csv").open(encoding="utf-8")):
        ws.append(r)
    wb2.save(src / "items.xlsx")
    (src / "items.csv").unlink()
    assert len(read_rows(src / "items.xlsx")) == 16
    assert len(load_dataset(src).items) == 16


def test_loader_reports_problems(tmp_path):
    with pytest.raises(DataError) as e:
        load_dataset(tmp_path / "nope")
    assert "not found" in str(e.value)
    write_example(tmp_path)
    (tmp_path / "demand.csv").write_text("item,period,qty\nLAMP-KIT,1,abc\nLAMP-KIT,,5\n", encoding="utf-8")
    with pytest.raises(DataError) as e:
        load_dataset(tmp_path)
    text = " ".join(e.value.problems)
    assert "demand row 2: qty 'abc' is not a number" in text and "demand row 3: needs a period or a date" in text


def test_report_is_self_contained_and_escaped(example, tmp_path):
    ds = load_dataset(example)
    ds.items["LAMP-KIT"].description = "</script><img src=x onerror=alert(1)>"
    out = tmp_path / "r"
    write_outputs(run_mrp(ds), out)
    page = (out / "report.html").read_text(encoding="utf-8")
    assert "</script><img" not in page
    assert "http://" not in page and "https://" not in page
    assert "prefers-color-scheme: dark" in page and 'data-theme="dark"' in page


SKIP_DIRS = {"out", "build", "dist", "node_modules", "__pycache__", "site-packages"}


def test_no_em_dashes_anywhere():
    bad = chr(0x2014)
    hits = []
    for p in ROOT.rglob("*"):
        rel = p.relative_to(ROOT).parts
        if any(part.startswith(".") or part in SKIP_DIRS or part.endswith(".egg-info") for part in rel[:-1]):
            continue  # virtualenvs, caches and generated output are not ours
        textual = p.suffix in {".py", ".md", ".toml", ".yml", ".csv", ".html", ".txt"}
        if p.is_file() and textual and bad in p.read_text(encoding="utf-8", errors="ignore"):
            hits.append(str(p))
    assert hits == []
