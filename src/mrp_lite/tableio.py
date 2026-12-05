"""CSV/xlsx reading, and exports with a formula-injection guard."""

from __future__ import annotations

import csv
import datetime as dt
import os
import re
from collections.abc import Iterable, Sequence
from pathlib import Path

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_NUMBER = re.compile(r"^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$")


class TableError(ValueError):
    pass


def guard(v: object) -> object:
    """Prefix text that a spreadsheet would run as a formula with an apostrophe. Plain numbers pass through."""
    if isinstance(v, str) and v and v.startswith(FORMULA_PREFIXES) and not _NUMBER.match(v):
        return "'" + v
    return v


def _cell(v: object) -> str:
    if v is None:
        return ""
    if isinstance(v, dt.datetime):
        return v.date().isoformat() if v.time() == dt.time() else v.isoformat()
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _norm(h: object) -> str:
    return re.sub(r"[^a-z0-9]+", "_", _cell(h).lower()).strip("_")


def read_rows(path: str | os.PathLike) -> list[dict[str, str]]:
    """Read a CSV or the first sheet of an xlsx into dicts keyed by normalized header (lower_snake)."""
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix == ".xlsx":
        try:
            import openpyxl
        except ImportError:
            raise TableError(f"{p.name}: reading xlsx needs the optional extra: pip install mrp-lite[xlsx]") from None
        wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
        try:
            grid = [[_cell(c) for c in row] for row in wb.worksheets[0].iter_rows(values_only=True)]
        finally:
            wb.close()
    else:
        try:
            with p.open(newline="", encoding="utf-8-sig") as fh:
                grid = [[_cell(c) for c in row] for row in csv.reader(fh)]
        except UnicodeDecodeError:
            raise TableError(f"{p.name}: not UTF-8 text") from None
    grid = [r for r in grid if any(c for c in r)]
    if not grid:
        return []
    header = [_norm(h) for h in grid[0]]
    out = []
    for r in grid[1:]:
        r = r + [""] * (len(header) - len(r))
        out.append({h: r[i] for i, h in enumerate(header) if h})
    return out


def find_table(folder: str | os.PathLike, name: str) -> Path | None:
    base = Path(folder)
    for ext in (".csv", ".xlsx"):
        p = base / f"{name}{ext}"
        if p.is_file():
            return p
    return None


def write_csv(path: str | os.PathLike, header: Sequence[str], rows: Iterable[Sequence[object]]) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow([guard(h) for h in header])
        for r in rows:
            w.writerow([guard(_cell(c)) for c in r])
    return p


_BAD_SHEET = re.compile(r"[\[\]:*?/\\]")


def sheet_name(name: str, used: set[str]) -> str:
    base = _BAD_SHEET.sub("_", name).strip("'") or "sheet"
    base = base[:31]
    cand, n = base, 2
    while cand.lower() in used:
        suffix = f"~{n}"
        cand = base[: 31 - len(suffix)] + suffix
        n += 1
    used.add(cand.lower())
    return cand


def write_xlsx(path: str | os.PathLike, sheets: Sequence[tuple[str, Sequence[str], Iterable[Sequence[object]]]]) -> Path:
    """Sheets as (name, header, rows); names are made Excel-safe and unique."""
    try:
        import openpyxl
    except ImportError:
        raise TableError("writing xlsx needs the optional extra: pip install mrp-lite[xlsx]") from None
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    used: set[str] = set()
    for name, header, rows in sheets:
        ws = wb.create_sheet(sheet_name(name, used))
        ws.append([guard(h) for h in header])
        for r in rows:
            ws.append([_xl(c) for c in r])
    wb.save(p)
    return p


def _xl(v: object) -> object:
    s = _cell(v)
    if _NUMBER.match(s):
        try:
            return int(s) if re.fullmatch(r"[+-]?\d+", s) else float(s)
        except ValueError:
            return s
    return guard(s)
