"""Self-contained frosted-glass HTML report (no external URLs, light and dark)."""

from __future__ import annotations

import html as _html
import json

from .engine import Plan
from .export import GRID_ROWS, ordered_items
from .qty import fmt


def report_data(plan: Plan, pegs: list[dict] | None = None) -> dict:
    ds = plan.ds
    codes: dict[str, int] = {}
    for m in plan.messages:
        codes[m.code] = codes.get(m.code, 0) + 1
    items = []
    for n in ordered_items(plan):
        ip = plan.items[n]
        it = ip.item
        rows = {}
        for label, attr in GRID_ROWS:
            vals = getattr(ip, attr)
            rows[label] = [fmt(v) for v in vals]
        rows["projected_on_hand"][0] = fmt(it.on_hand)
        items.append({
            "item": n, "desc": it.description, "type": it.type, "uom": it.uom, "llc": ip.llc, "rule": it.lot_rule,
            "lt": it.lead_time, "ss": fmt(it.safety_stock), "scrap": fmt(it.scrap_pct), "onhand": fmt(it.on_hand),
            "eoq": fmt(ip.eoq) if ip.eoq else "", "poq": ip.poq or "", "orders": len(ip.orders),
            "msgs": sum(m.item == n for m in plan.messages), "rows": rows,
        })
    per = ds.periods
    orders = [{"id": o.id, "item": o.item, "rel": o.release_period, "rec": o.receipt_period,
               "relq": fmt(o.release_qty), "recq": fmt(o.receipt_qty), "pd": o.past_due,
               "date": per[o.bucket - 1].start.isoformat()} for o in plan.orders]
    cap = []
    if plan.capacity:
        for wc, rows in plan.capacity.by_center().items():
            cap.append({"wc": wc, "rows": [{"p": r.period, "load": float(r.load), "avail": float(r.available)} for r in rows]})
    top = {}
    for p in pegs or []:
        top[p["order"]] = p["top_level"]
    return {
        "meta": {"name": ds.name, "bucket": ds.settings.bucket, "start": ds.settings.start.isoformat(), "horizon": ds.horizon,
                 "periods": [{"i": p.index, "label": p.start.isoformat(), "wd": p.working_days} for p in per]},
        "summary": {"items": len(plan.items), "orders": len(plan.orders), "past_due": sum(o.past_due for o in plan.orders),
                    "codes": codes, "errors": sum(i.severity == "error" for i in plan.issues),
                    "warnings": sum(i.severity == "warning" for i in plan.issues),
                    "overloads": len(plan.capacity.overloads()) if plan.capacity else 0,
                    "depth": max(plan.llc.values(), default=0)},
        "items": items,
        "orders": orders,
        "messages": [{"code": m.code, "item": m.item, "p": m.period, "qty": fmt(m.qty), "ref": m.ref, "text": m.text}
                     for m in plan.messages],
        "capacity": cap,
        "issues": [{"sev": i.severity, "code": i.code, "item": i.item, "text": i.message} for i in plan.issues],
        "pegs": top,
    }


def render_report(plan: Plan, pegs: list[dict] | None = None) -> str:
    data = json.dumps(report_data(plan, pegs), separators=(",", ":")).replace("</", "<\\/")
    return PAGE.replace("__TITLE__", _html.escape(f"MRP plan: {plan.ds.name}")).replace("__DATA__", data)


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
/* Frosted glass over a painted workshop: pill bar on top, one frosted stage, pill dock of views at the bottom. */
:root {
  --wall: #cdb9a3; --wall-2: #e9ddcf; --wood: #6b4a33; --wood-2: #8a6447; --floor: #b89a80; --glow: #fff6e6; --leaf: #6f7f52; --sofa-1: #4a3a30; --sofa-2: #2c221c; --peg: rgba(42, 32, 25, .28);
  --ink: #2a2019; --ink-2: rgba(42, 32, 25, .66); --ink-3: rgba(42, 32, 25, .4);
  --glass: rgba(255, 250, 244, .20); --glass-edge: rgba(255, 255, 255, .55); --card: rgba(255, 252, 248, .52); --card-hi: rgba(255, 255, 255, .78); --solidcard: rgba(255, 252, 248, .86);
  --shadow: rgba(70, 40, 20, .22);
  --me: #e2583a; --good: #1f8a66; --good-bg: rgba(31, 154, 114, .14); --bad: #c0412a; --bad-bg: rgba(226, 88, 58, .14); --warn: #9a5f0c; --warn-bg: rgba(200, 130, 20, .15);
  --solid: #2a2019; --solid-fg: #fbf5ee; --orb-hi: #fff; --orb-lo: #3f6532;
  --f-ui: "Segoe UI", system-ui, -apple-system, "Helvetica Neue", Arial, sans-serif; --f-num: "Cascadia Mono", ui-monospace, "SF Mono", Consolas, "Liberation Mono", monospace;
  --r-lg: 28px; --r-md: 18px; --r-pill: 999px;
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --wall: #2a1f19; --wall-2: #3b2c22; --wood: #1d140e; --wood-2: #33241a; --floor: #241a14; --glow: #ffb867; --leaf: #2f3a24; --peg: rgba(0, 0, 0, .45);
  --ink: #f6ece2; --ink-2: rgba(246, 236, 226, .7); --ink-3: rgba(246, 236, 226, .42);
  --glass: rgba(34, 24, 18, .32); --glass-edge: rgba(255, 255, 255, .14); --card: rgba(48, 36, 28, .55); --card-hi: rgba(70, 54, 42, .75); --solidcard: rgba(40, 30, 23, .9);
  --shadow: rgba(0, 0, 0, .45); --me: #ff7a55; --good: #4fd1a1; --good-bg: rgba(79, 209, 161, .14); --bad: #ff8a6a; --bad-bg: rgba(255, 122, 85, .16); --warn: #f0b45a; --warn-bg: rgba(240, 180, 90, .15);
  --solid: #f6ece2; --solid-fg: #2a2019; color-scheme: dark } }
:root[data-theme="dark"] {
  --wall: #2a1f19; --wall-2: #3b2c22; --wood: #1d140e; --wood-2: #33241a; --floor: #241a14; --glow: #ffb867; --leaf: #2f3a24; --peg: rgba(0, 0, 0, .45);
  --ink: #f6ece2; --ink-2: rgba(246, 236, 226, .7); --ink-3: rgba(246, 236, 226, .42);
  --glass: rgba(34, 24, 18, .32); --glass-edge: rgba(255, 255, 255, .14); --card: rgba(48, 36, 28, .55); --card-hi: rgba(70, 54, 42, .75); --solidcard: rgba(40, 30, 23, .9);
  --shadow: rgba(0, 0, 0, .45); --me: #ff7a55; --good: #4fd1a1; --good-bg: rgba(79, 209, 161, .14); --bad: #ff8a6a; --bad-bg: rgba(255, 122, 85, .16); --warn: #f0b45a; --warn-bg: rgba(240, 180, 90, .15);
  --solid: #f6ece2; --solid-fg: #2a2019; color-scheme: dark }

* { box-sizing: border-box }
html, body { min-height: 100%; margin: 0 }
body { background: var(--wall); color: var(--ink); font-family: var(--f-ui); font-size: 14px; line-height: 1.5; -webkit-font-smoothing: antialiased }
.num { font-family: var(--f-num); font-variant-numeric: tabular-nums; letter-spacing: -.02em }

.room { position: fixed; inset: 0; z-index: 0; overflow: hidden;
  background: radial-gradient(60% 50% at 78% 18%, var(--glow), transparent 70%), linear-gradient(180deg, var(--wall-2) 0%, var(--wall) 62%, var(--floor) 62.2%, var(--floor) 100%) }
.room i { position: absolute; display: block }
.room .panel { left: 0; top: 0; width: 13%; height: 70%; background: repeating-linear-gradient(90deg, var(--wood) 0 18px, var(--wood-2) 18px 22px) }
/* the subject object: a workshop pegboard with parts bins */
.room .pegboard { right: 6%; top: 8%; width: 32%; height: 44%; border-radius: 6px;
  background: radial-gradient(circle, var(--peg) 2px, transparent 2.6px) 0 0 / 22px 22px, linear-gradient(180deg, var(--wood-2), var(--wood)); box-shadow: inset 0 -14px 0 rgba(0,0,0,.18) }
.room .bins { right: 8%; top: 38%; width: 28%; height: 11%; border-radius: 4px;
  background: repeating-linear-gradient(90deg, var(--me) 0 22%, transparent 22% 25%); opacity: .55 }
.room .sofa { left: -4%; bottom: 8%; width: 34%; height: 22%; border-radius: 40px 40px 12px 12px; background: linear-gradient(180deg, var(--sofa-1), var(--sofa-2)) }
.room .lamp { left: 26%; top: 18%; width: 160px; height: 160px; border-radius: 50%; background: radial-gradient(circle, var(--glow) 0%, transparent 65%) }
.room .plant { right: 2%; bottom: 14%; width: 120px; height: 240px; border-radius: 60px 60px 20px 20px; background: radial-gradient(ellipse at 50% 30%, var(--leaf), transparent 70%) }
.room .table { left: 40%; bottom: 4%; width: 26%; height: 9%; border-radius: 50%; background: radial-gradient(ellipse, var(--wood-2), var(--wood) 70%, transparent 72%) }

.glass { background: var(--glass); -webkit-backdrop-filter: blur(26px) saturate(150%); backdrop-filter: blur(26px) saturate(150%);
  border: 1px solid var(--glass-edge); box-shadow: inset 0 1px 0 var(--glass-edge), 0 24px 60px -20px var(--shadow) }
.card { background: var(--card); border: 1px solid var(--glass-edge); border-radius: var(--r-md); box-shadow: inset 0 1px 0 var(--glass-edge);
  transition: transform .25s cubic-bezier(.2,.8,.2,1), background .25s }
.card.lift:hover { transform: translateY(-4px); background: var(--card-hi) }
.card.solid-read { background: var(--solidcard) }

.app { position: relative; z-index: 1; max-width: 1180px; margin: 0 auto; display: flex; flex-direction: column; gap: 14px;
  padding-block: 18px 110px; padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)) }

.bar { display: flex; align-items: center; gap: 12px; padding: 7px 8px; border-radius: var(--r-pill) }
.who { display: flex; align-items: center; gap: 10px; font-weight: 600; font-size: 13px; white-space: nowrap }
.who b { width: 30px; height: 30px; border-radius: 50%; display: grid; place-items: center; background: var(--solid); color: var(--solid-fg); font-size: 11px; letter-spacing: .04em }
.mid { flex: 1; min-width: 0; display: flex; align-items: center; gap: 8px; max-width: 440px; margin: 0 auto; padding: 7px 14px; border-radius: var(--r-pill); background: var(--card); font-size: 13px; color: var(--ink-2); overflow: hidden; white-space: nowrap; text-overflow: ellipsis }
.mid .orb { flex: none; width: 14px; height: 14px; border-radius: 50%; background: radial-gradient(circle at 35% 35%, var(--orb-hi), var(--me) 55%, var(--orb-lo)) }
.chip { font: inherit; font-size: 12px; padding: 6px 12px; border-radius: var(--r-pill); background: var(--card); white-space: nowrap; color: var(--ink-2); border: 0 }
button.chip { cursor: pointer }

.stage { border-radius: var(--r-lg); padding: clamp(18px, 3vw, 30px); min-height: 60vh }
.head { display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 12px; margin-bottom: 20px }
h1 { margin: 0; font-size: clamp(24px, 3.4vw, 32px); font-weight: 600; letter-spacing: -.025em; text-wrap: balance }
.sub { margin: 4px 0 0; color: var(--ink-2); max-width: 70ch }
.tag { font-family: var(--f-num); font-size: 11px; padding: 7px 12px; border-radius: var(--r-pill); background: var(--solid); color: var(--solid-fg); white-space: nowrap }

.view { animation: unfrost .45s cubic-bezier(.2,.8,.2,1) both; display: flex; flex-direction: column; gap: 14px }
@keyframes unfrost { from { filter: blur(14px); opacity: .25; transform: scale(.985) } to { filter: none; opacity: 1; transform: none } }

.tiles { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px }
.tile { padding: 16px 18px; display: flex; flex-direction: column; gap: 6px; min-width: 0 }
.tile .lbl { font-size: 12px; color: var(--ink-2); display: flex; align-items: center; gap: 6px }
.tile .big { font-size: 30px; font-weight: 500 }
.tile .big small { font-size: 16px; opacity: .5 }
.tile.solid { background: var(--solid); color: var(--solid-fg); border-color: transparent }
.tile.solid .lbl, .tile.solid .note { color: inherit; opacity: .78 }
.note { font-size: 12px; color: var(--ink-2) }
.pill { display: inline-flex; align-items: center; gap: 4px; font-size: 11px; font-weight: 600; padding: 2px 8px; border-radius: var(--r-pill); width: fit-content; white-space: nowrap }
.pill.good { background: var(--good-bg); color: var(--good) }
.pill.bad { background: var(--bad-bg); color: var(--bad) }
.pill.warn { background: var(--warn-bg); color: var(--warn) }
.pill.flat { background: var(--card); color: var(--ink-2) }

.grid2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 340px), 1fr)); gap: 14px }
.panel-card { padding: 18px 20px; min-width: 0 }
.panel-card h2 { margin: 0 0 8px; font-size: 15px; font-weight: 600; display: flex; align-items: center; gap: 6px; flex-wrap: wrap }
.panel-card p { margin: 0 0 10px; max-width: 72ch }
.panel-card p:last-child { margin-bottom: 0 }
.row-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 14px }
.row-head h2 { margin: 0 }
.legend { display: flex; gap: 14px; font-size: 12px; color: var(--ink-2); flex-wrap: wrap }
.legend span { display: inline-flex; align-items: center; gap: 6px }
.legend .sw { width: 14px; height: 8px; border-radius: 3px; background: var(--c) }
.legend .tk { width: 2px; height: 12px; border-radius: 1px; background: var(--ink) }

.fc { display: grid; grid-template-columns: minmax(110px, 200px) minmax(0, 1fr) auto; column-gap: 14px; row-gap: 4px; align-items: center }
.fc .row { display: contents }
.fc .name { font-size: 13px; padding: 4px 0; min-width: 0 }
.fc .name small { display: block; font-size: 11px; color: var(--ink-3) }
.fc .row:hover .name, .fc .row:focus-visible .name { color: var(--me) }
.fc .row:focus-visible { outline: none }
.ftrack { position: relative; height: 26px; border-radius: 6px }
.fc .row:hover .ftrack, .fc .row:focus-visible .ftrack { background: var(--card) }
.ftrack::before { content: ""; position: absolute; inset: 11px 0 auto; height: 4px; background: var(--ink-3); opacity: .25; border-radius: 4px }
.ftrack .fill { position: absolute; left: 0; top: 7px; height: 12px; border-radius: 0 4px 4px 0; background: var(--c) }
.ftrack .base { position: absolute; top: 2px; width: 3px; height: 22px; margin-left: -1.5px; border-radius: 2px; background: var(--ink); box-shadow: 0 0 0 2px var(--card-hi) }
.fc .val { font-size: 12px; white-space: nowrap; text-align: right }

table { width: 100%; border-collapse: collapse; font-size: 13px }
th { text-align: left; font-weight: 500; color: var(--ink-2); font-size: 12px; padding: 0 10px 10px; white-space: nowrap }
td { padding: 9px 10px; border-top: 1px solid var(--glass-edge); vertical-align: top }
tbody tr:hover td { background: var(--card) }
td.n, th.n { text-align: right; white-space: nowrap }
.scroll { overflow-x: auto }
.scroll table { min-width: 460px }
.mrp td, .mrp th { padding: 7px 8px }
.mrp th.rl, .mrp td.rl { position: sticky; left: 0; background: var(--solidcard); z-index: 1; min-width: 190px }
.mrp td.hit { color: var(--me); font-weight: 600 }
.mrp td.pdz { color: var(--bad); font-weight: 600 }
.mrp td.zero { color: var(--ink-3) }
.mrp tr.sep td { border-top: 2px solid var(--ink-3) }
.closed { opacity: .55 }

select { font: inherit; font-size: 13px; color: var(--ink); background: var(--card-hi); border: 1px solid var(--glass-edge); border-radius: var(--r-pill); padding: 7px 14px }
.kv { display: flex; flex-wrap: wrap; gap: 8px }
.steps { margin: 0; padding-left: 20px; display: flex; flex-direction: column; gap: 8px; max-width: 76ch }
.flow { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; counter-reset: s }
.flow div { padding: 12px 14px; font-size: 12.5px; line-height: 1.45 }
.flow b { display: block; font-size: 13px; margin-bottom: 2px }
.flow div::before { counter-increment: s; content: counter(s); font-family: var(--f-num); font-size: 11px; color: var(--me); display: block; margin-bottom: 4px }
code { font-family: var(--f-num); font-size: 12px }
a { color: inherit; text-decoration-color: var(--me); text-underline-offset: 3px }
.hint { font-size: 11.5px; color: var(--ink-3); margin-top: 12px }
.empty { color: var(--ink-2); padding: 8px 0 }

[data-tip], [data-o] { cursor: help }
.i { flex: none; display: inline-grid; place-items: center; width: 15px; height: 15px; border-radius: 50%; font-size: 10px; font-weight: 700; line-height: 1;
  border: 1px solid currentColor; opacity: .7; font-family: var(--f-ui) }
.i:hover, .i:focus-visible { opacity: 1 }
.tip { position: fixed; z-index: 30; left: 0; top: 0; max-width: min(320px, calc(100vw - 24px)); padding: 11px 13px; border-radius: 14px;
  background: var(--solid); color: var(--solid-fg); font-size: 12.5px; line-height: 1.5; box-shadow: 0 14px 34px -10px var(--shadow);
  pointer-events: none; opacity: 0; transform: translateY(4px); transition: opacity .15s, transform .15s }
.tip.on { opacity: 1; transform: none }
.tip .t { display: block; font-weight: 600; margin-bottom: 3px }
.tip .r { display: flex; justify-content: space-between; gap: 14px }
.tip .v { font-family: var(--f-num) }
.tip hr { border: 0; border-top: 1px solid currentColor; opacity: .2; margin: 7px 0 }

.dock { position: fixed; z-index: 5; left: 50%; transform: translateX(-50%); bottom: calc(16px + env(safe-area-inset-bottom, 0px));
  display: flex; gap: 4px; padding: 6px; border-radius: var(--r-pill); max-width: calc(100vw - 24px); overflow-x: auto }
.dock button { font: inherit; font-size: 13px; font-weight: 500; color: var(--ink-2); background: transparent; border: 0; padding: 9px 15px; border-radius: var(--r-pill); cursor: pointer; transition: background .2s, color .2s; white-space: nowrap }
.dock button:hover { color: var(--ink) }
.dock button[aria-current="page"] { background: var(--card-hi); color: var(--ink); box-shadow: 0 4px 14px -6px var(--shadow) }
button:focus-visible, select:focus-visible, [tabindex]:focus-visible { outline: 2px solid var(--me); outline-offset: 2px }

@media (prefers-reduced-motion: reduce) { .view { animation: none } .card, .tip, .dock button { transition: none } }
@media (max-width: 860px) { .tiles { grid-template-columns: repeat(2, minmax(0, 1fr)) } .bar .chip.src { display: none } }
@media (max-width: 520px) {
  .who span { display: none }
  .fc { grid-template-columns: minmax(0, 1fr) auto }
  .fc .name { grid-column: 1 / -1; margin-top: 6px }
  .tile .big { font-size: 24px }
  .dock button { padding: 9px 10px; font-size: 12.5px }
}
</style>
</head>
<body>
<div class="room" aria-hidden="true"><i class="panel"></i><i class="pegboard"></i><i class="bins"></i><i class="lamp"></i><i class="sofa"></i><i class="plant"></i><i class="table"></i></div>

<div class="app">
  <header class="bar glass">
    <div class="who" data-tip="who" tabindex="0"><b>MRP</b><span>mrp-lite</span></div>
    <div class="mid" id="mid"><span class="orb" aria-hidden="true"></span><span id="midtext"></span></div>
    <span class="chip src" data-tip="data" tabindex="0" id="srcchip"></span>
    <button type="button" class="chip" id="theme" aria-label="Switch light or dark theme">Theme</button>
  </header>
  <main class="stage glass" id="stage"></main>
</div>

<nav class="dock glass" aria-label="Views">
  <button type="button" data-view="overview">Overview</button>
  <button type="button" data-view="grid">MRP grid</button>
  <button type="button" data-view="orders">Planned orders</button>
  <button type="button" data-view="exceptions">Exceptions</button>
  <button type="button" data-view="capacity">Capacity</button>
  <button type="button" data-view="how">How it works</button>
</nav>

<div class="tip" id="tip" role="tooltip"></div>

<script>
const DATA = __DATA__;
const M = DATA.meta, S = DATA.summary;
const TIPS = {
  who: `<span class="t">mrp-lite</span>Material requirements planning for small shops. This page is generated from the plan files in the same folder.`,
  data: `<span class="t">Where the numbers come from</span>Dataset <b>${esc(M.name)}</b>: ${M.horizon} ${M.bucket} buckets starting ${M.start}. Synthetic example data.`,
  gross: `<span class="t">Gross requirements</span>Independent demand (sales, forecast, spares) plus what parent planned orders consume in their release period.`,
  sched: `<span class="t">Scheduled receipts</span>Open purchase or work orders already placed, on their current due period.`,
  poh: `<span class="t">Projected on hand</span>Stock at the end of the period after receipts and requirements. The PD column shows today's on hand.`,
  net: `<span class="t">Net requirements</span>How far stock would fall below safety stock without a new order this period.`,
  por: `<span class="t">Planned order receipts</span>Good units a new order must deliver this period, after lot sizing. Rounded up.`,
  porel: `<span class="t">Planned order releases</span>When to place or start the order: receipt minus lead time, grossed up for item scrap. PD = should have been released already.`,
  llc: `<span class="t">Low-level code</span>The deepest level an item appears at in any BOM. Items are planned in this order so all parent demand is known first.`,
  pd: `<span class="t">Past due</span>The release date is before the plan start. The plan still covers the demand, but only if someone expedites.`,
  overload: `<span class="t">Rough-cut capacity</span>Hours of planned work released in a period vs hours available (hours per day times working days). Infinite-capacity plan: overloads are flagged, not moved.`,
  exc: `<span class="t">Exception messages</span>Actions for the planner: expedite or push out open orders, cancel ones not needed, release past-due orders, and fix overloads.`
};
const CODE_INFO = {
  EXPEDITE: ["bad", "Open order arrives after it is needed: pull it in."],
  DEEXPEDITE: ["warn", "Open order arrives before it is needed: push it out."],
  CANCEL: ["warn", "Open order not needed anywhere in the horizon."],
  PAST_DUE: ["bad", "Planned order should already have been released."],
  PAST_DUE_RECEIPT: ["warn", "Open order is late; assumed to arrive in period 1."],
  PAST_DUE_DEMAND: ["warn", "Demand dated before the plan start; netted in period 1."],
  NEGATIVE_POH: ["bad", "Firm supply goes negative inside the lead time."],
  OVERLOAD: ["bad", "Work center load above available hours."]
};
const stage = document.getElementById("stage"), tip = document.getElementById("tip");
function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c])) }
const info = key => `<span class="i" data-tip="${key}" tabindex="0" aria-label="What does this mean?">?</span>`;
const n = v => Number(v);
const ITEM = Object.fromEntries(DATA.items.map(i => [i.item, i]));
const ORD = Object.fromEntries(DATA.orders.map(o => [o.id, o]));

document.getElementById("midtext").textContent = `${M.name}: ${S.orders} planned orders, ${S.items} items, ${M.horizon} ${M.bucket}s`;
document.getElementById("srcchip").textContent = `${M.bucket} buckets from ${M.start}`;

function codePill(c) { const k = (CODE_INFO[c] || ["flat"])[0]; return `<span class="pill ${k}">${esc(c)}</span>` }

function overview() {
  const codes = Object.entries(S.codes).sort((a, b) => b[1] - a[1]);
  const total = codes.reduce((a, b) => a + b[1], 0);
  const worst = DATA.items.filter(i => i.msgs).sort((a, b) => b.msgs - a.msgs).slice(0, 8);
  const peaks = DATA.capacity.map(c => { const r = c.rows.reduce((a, b) => (b.avail ? b.load / b.avail : 0) > (a.avail ? a.load / a.avail : 0) ? b : a, c.rows[0]); return {wc: c.wc, ...r, u: r.avail ? r.load / r.avail * 100 : 0, over: c.rows.filter(x => x.load > x.avail).length} });
  const scale = Math.max(100, ...peaks.map(p => p.u)) * 1.05;
  return `<div class="head"><div><h1>What to make and buy, and when</h1>
    <p class="sub">MRP explodes the demand for <b>${esc(M.name)}</b> through the bill of materials level by level, nets it against stock and open orders, and plans orders with lead times, lot sizes, scrap and safety stock.</p></div>
    <span class="tag">${M.horizon} ${M.bucket}s from ${M.start}</span></div>
  <div class="tiles">
    <div class="card lift tile solid"><span class="lbl">Planned orders</span><span class="big num">${S.orders}</span><span class="note">${S.items} items, BOM depth ${S.depth}</span></div>
    <div class="card lift tile"><span class="lbl">Past-due releases ${info("pd")}</span><span class="big num">${S.past_due}</span>${S.past_due ? `<span class="pill bad">release now</span>` : `<span class="pill good">none</span>`}</div>
    <div class="card lift tile"><span class="lbl">Exception messages ${info("exc")}</span><span class="big num">${total}</span><span class="pill flat">${codes.length} kinds</span></div>
    <div class="card lift tile"><span class="lbl">Overloaded periods ${info("overload")}</span><span class="big num">${S.overloads}</span>${S.overloads ? `<span class="pill warn">rough cut</span>` : `<span class="pill good">fits</span>`}</div>
  </div>
  <div class="grid2">
    <section class="card panel-card"><div class="row-head"><h2>Peak work-center load ${info("overload")}</h2>
      <div class="legend"><span><i class="sw" style="--c:var(--good)"></i>Fits</span><span><i class="sw" style="--c:var(--me)"></i>Over</span><span><i class="tk"></i>100%</span></div></div>
      ${peaks.length ? `<div class="fc">${peaks.map(p => `<div class="row" tabindex="0" data-tip="overload"><div class="name">${esc(p.wc)}<small>peak in period ${p.p}, ${p.over} period(s) over</small></div>
        <div class="ftrack"><i class="fill" style="width:${Math.min(100, p.u / scale * 100)}%;--c:${p.u > 100 ? "var(--me)" : "var(--good)"}"></i><i class="base" style="left:${100 / scale * 100}%"></i></div>
        <div class="val num">${p.u.toFixed(0)}%</div></div>`).join("")}</div>` : `<p class="empty">No work centers or routings in this dataset.</p>`}
      <p class="hint">Bar = highest load in any period as a share of available hours; tick = 100%.</p></section>
    <section class="card panel-card"><h2>Exception mix ${info("exc")}</h2>
      ${codes.length ? `<table><tbody>${codes.map(([c, k]) => `<tr><td>${codePill(c)}</td><td>${esc((CODE_INFO[c] || ["", ""])[1])}</td><td class="n num">${k}</td></tr>`).join("")}</tbody></table>` : `<p class="empty">No exceptions.</p>`}</section>
  </div>
  <section class="card panel-card solid-read"><h2>Items with the most messages</h2>
    ${worst.length ? `<div class="scroll"><table><thead><tr><th>Item</th><th>Description</th><th class="n">LLC ${info("llc")}</th><th>Rule</th><th class="n">Orders</th><th class="n">Messages</th></tr></thead><tbody>
    ${worst.map(i => `<tr><td><a href="#grid" data-item="${esc(i.item)}">${esc(i.item)}</a></td><td>${esc(i.desc)}</td><td class="n num">${i.llc}</td><td>${esc(i.rule)}</td><td class="n num">${i.orders}</td><td class="n num">${i.msgs}</td></tr>`).join("")}</tbody></table></div>` : `<p class="empty">Every item planned cleanly.</p>`}
  </section>`;
}

let gridItem = DATA.items.length ? DATA.items.filter(i => i.llc === 0).sort((a, b) => b.orders - a.orders)[0].item : null;
const ROWDEF = [["gross_requirements", "Gross requirements", "gross"], ["scheduled_receipts", "Scheduled receipts", "sched"], ["projected_on_hand", "Projected on hand", "poh"],
  ["net_requirements", "Net requirements", "net"], ["planned_order_receipts", "Planned order receipts", "por"], ["planned_order_releases", "Planned order releases", "porel"]];
function grid() {
  if (!gridItem) return `<p class="empty">No items.</p>`;
  const it = ITEM[gridItem];
  const ords = DATA.orders.filter(o => o.item === it.item);
  const head = `<tr><th class="rl">${esc(it.item)} (${esc(it.uom)})</th><th class="n" data-tip="pd" tabindex="0">PD</th>${M.periods.map(p => `<th class="n${p.wd ? "" : " closed"}" title="${p.label}, ${p.wd} working day(s)">${p.i}</th>`).join("")}</tr>`;
  const body = ROWDEF.map(([k, label, tipk], ri) => `<tr class="${ri === 4 ? "sep" : ""}"><td class="rl">${label} ${info(tipk)}</td>${it.rows[k].map((v, j) => {
      if (j === 0 && k !== "planned_order_releases" && k !== "projected_on_hand") return `<td class="n zero">&nbsp;</td>`;
      const z = n(v) === 0 && k !== "projected_on_hand";
      const cls = j === 0 && k === "planned_order_releases" && !z ? "pdz" : (k.startsWith("planned") || k === "net_requirements") && !z ? "hit" : z ? "zero" : "";
      return `<td class="n num ${cls}">${v}</td>`;
    }).join("")}</tr>`).join("");
  return `<div class="head"><div><h1>MRP grid</h1><p class="sub">The classic time-phased record. Pick an item; items are listed in low-level-code order, parents before components.</p></div>
    <label><span class="note">Item </span><select id="pick">${DATA.items.map(i => `<option value="${esc(i.item)}"${i.item === gridItem ? " selected" : ""}>${esc(i.item)} (LLC ${i.llc})</option>`).join("")}</select></label></div>
  <div class="kv">
    <span class="pill flat">${esc(it.desc || it.item)}</span><span class="pill flat">${esc(it.type)}</span><span class="pill flat">lead time ${it.lt}</span>
    <span class="pill flat">lot rule ${esc(it.rule)}${it.eoq ? ` (EOQ ${it.eoq})` : ""}${it.poq ? ` (POQ ${it.poq} periods)` : ""}</span>
    <span class="pill flat">safety stock ${it.ss}</span><span class="pill flat">scrap ${it.scrap}%</span><span class="pill flat">LLC ${it.llc}</span></div>
  <section class="card panel-card solid-read"><div class="scroll"><table class="mrp"><thead>${head}</thead><tbody>${body}</tbody></table></div>
  <p class="hint">Faded period numbers are closed weeks (no working days). Coral cells need action; red PD cells are releases already late.</p></section>
  <section class="card panel-card"><h2>Planned orders for ${esc(it.item)}</h2>${ordersTable(ords)}</section>`;
}

function ordersTable(list) {
  if (!list.length) return `<p class="empty">No planned orders.</p>`;
  return `<div class="scroll"><table><thead><tr><th>Order</th><th>Item</th><th class="n">Release</th><th class="n">Receipt</th><th class="n">Release qty</th><th class="n">Receipt qty</th><th>Status</th><th>Pegged to</th></tr></thead><tbody>
  ${list.map(o => { const top = (DATA.pegs[o.id] || []).filter(t => t.kind === "demand"); return `<tr><td class="num" data-o="${esc(o.id)}" tabindex="0">${esc(o.id)}</td><td>${esc(o.item)}</td><td class="n num">${o.rel < 1 ? `PD (${o.rel})` : o.rel}</td><td class="n num">${o.rec}</td><td class="n num">${o.relq}</td><td class="n num">${o.recq}</td>
    <td>${o.pd ? `<span class="pill bad">past due</span>` : `<span class="pill good">on time</span>`}</td><td class="note">${top.slice(0, 2).map(t => esc(t.ref)).join(", ")}${top.length > 2 ? ` +${top.length - 2}` : ""}</td></tr>` }).join("")}</tbody></table></div>`;
}
function orders() {
  return `<div class="head"><div><h1>Planned orders</h1><p class="sub">Every order the plan proposes, in planning order. Hover an order id for the top-level demand it supports (pegging).</p></div><span class="tag">${DATA.orders.length} orders</span></div>
  <section class="card panel-card solid-read">${ordersTable(DATA.orders)}</section>`;
}
function exceptions() {
  const iss = DATA.issues;
  return `<div class="head"><div><h1>Exception messages</h1><p class="sub">What a planner should act on, item by item.</p></div><span class="tag">${DATA.messages.length} messages</span></div>
  <section class="card panel-card solid-read">${DATA.messages.length ? `<div class="scroll"><table><thead><tr><th>Code</th><th>Item / center</th><th class="n">Period</th><th class="n">Qty</th><th>Message</th></tr></thead><tbody>
    ${DATA.messages.map(m => `<tr><td>${codePill(m.code)}</td><td style="white-space:nowrap">${esc(m.item)}</td><td class="n num">${m.p}</td><td class="n num">${esc(m.qty)}</td><td>${esc(m.text)}</td></tr>`).join("")}</tbody></table></div>` : `<p class="empty">No exceptions.</p>`}</section>
  <section class="card panel-card"><h2>Validation warnings</h2>${iss.length ? `<table><tbody>${iss.map(i => `<tr><td><span class="pill ${i.sev === "error" ? "bad" : "warn"}">${esc(i.code)}</span></td><td>${esc(i.text)}</td></tr>`).join("")}</tbody></table>` : `<p class="empty">The BOM and inputs passed every check.</p>`}</section>`;
}
function capacity() {
  if (!DATA.capacity.length) return `<div class="head"><div><h1>Capacity</h1></div></div><p class="empty">No work centers in this dataset.</p>`;
  return `<div class="head"><div><h1>Rough-cut capacity ${info("overload")}</h1><p class="sub">Load of planned orders, placed in the release period, against available hours. Scheduled receipts are not loaded.</p></div></div>
  ${DATA.capacity.map(c => { const sc = Math.max(100, ...c.rows.map(r => r.avail ? r.load / r.avail * 100 : 0)) * 1.05; return `<section class="card panel-card"><div class="row-head"><h2>${esc(c.wc)}</h2>
    <div class="legend"><span><i class="sw" style="--c:var(--good)"></i>Fits</span><span><i class="sw" style="--c:var(--me)"></i>Over</span><span><i class="tk"></i>100%</span></div></div>
    <div class="fc">${c.rows.map(r => { const u = r.avail ? r.load / r.avail * 100 : (r.load ? 999 : 0); return `<div class="row" tabindex="0" aria-label="period ${r.p}: ${r.load.toFixed(1)} of ${r.avail.toFixed(1)} hours">
      <div class="name">Period ${r.p}<small>${esc(M.periods[r.p - 1].label)}</small></div>
      <div class="ftrack"><i class="fill" style="width:${Math.min(100, u / sc * 100)}%;--c:${r.load > r.avail ? "var(--me)" : "var(--good)"}"></i><i class="base" style="left:${100 / sc * 100}%"></i></div>
      <div class="val num">${r.load.toFixed(1)} / ${r.avail.toFixed(1)} h</div></div>` }).join("")}</div></section>` }).join("")}`;
}
function how() {
  return `<div class="head"><div><h1>How the plan is built</h1><p class="sub">Plain MRP, the way it is taught, with exact decimal arithmetic.</p></div></div>
  <div class="flow">
    <div class="card"><b>Validate</b>Cycles (with the loop path), missing items, unit problems, orphans, bad parameters.</div>
    <div class="card"><b>Low-level codes</b>Each item gets the deepest level it appears at, so parents are planned first.</div>
    <div class="card"><b>Net</b>Gross minus on hand and open orders; anything below safety stock is a net requirement.</div>
    <div class="card"><b>Lot size</b>LFL, FOQ, EOQ, POQ or min/max with multiples. Planned orders round up.</div>
    <div class="card"><b>Offset</b>Release = receipt minus lead time in open periods, grossed up for scrap.</div>
    <div class="card"><b>Explode</b>Releases become component gross requirements, by effective BOM line.</div>
  </div>
  <section class="card panel-card solid-read"><h2>Rules of the arithmetic</h2><ol class="steps">
    <li><code>available = on hand (or last period's projected on hand) + scheduled receipts - gross requirements</code></li>
    <li><code>net = safety stock - available</code> when available is below safety stock, else 0.</li>
    <li>Planned receipt = lot-sized net, rounded up. Projected on hand = available + planned receipt.</li>
    <li>Planned release = receipt / (1 - item scrap %), rounded up, placed lead-time open periods earlier. Releases before period 1 are past due and placed in period 1.</li>
    <li>Component gross requirement = parent release x qty per / (1 - BOM-line scrap %).</li>
    <li>Open orders are rescheduled by message only: each is needed in the first period where on hand plus earlier open orders falls below safety stock.</li>
  </ol></section>`;
}

function tipHTML(el) {
  if (el.dataset.tip) return TIPS[el.dataset.tip] || "";
  if (el.dataset.o) {
    const o = ORD[el.dataset.o]; if (!o) return "";
    const top = DATA.pegs[o.id] || [];
    return `<span class="t">${esc(o.id)}: ${esc(o.item)}</span><div class="r"><span>Receive</span><span class="v">${o.recq} in period ${o.rec}</span></div><div class="r"><span>Release</span><span class="v">${o.relq} in ${o.rel < 1 ? "PD" : "period " + o.rel}</span></div><hr>
      ${top.length ? top.map(t => `<div class="r"><span>${t.kind === "stock" ? "stock" : esc(t.ref)}</span><span class="v">${esc(t.qty)}</span></div>`).join("") : "No pegging data."}`;
  }
  return "";
}
let tipFor = null;
function showTip(el) {
  const h = tipHTML(el); if (!h) return hideTip();
  tipFor = el; tip.innerHTML = h; tip.classList.add("on");
  const r = el.getBoundingClientRect(), t = tip.getBoundingClientRect(), pad = 12;
  let left = Math.max(pad, Math.min(r.left + r.width / 2 - t.width / 2, innerWidth - t.width - pad));
  let top = r.top - t.height - 10; if (top < pad) top = Math.min(r.bottom + 10, innerHeight - t.height - pad);
  tip.style.left = left + "px"; tip.style.top = Math.max(pad, top) + "px";
}
function hideTip() { tipFor = null; tip.classList.remove("on") }
const SEL = "[data-tip],[data-o]";
document.addEventListener("pointerover", e => { if (e.pointerType !== "mouse") return; const el = e.target.closest(SEL); if (el && el !== tipFor) showTip(el); else if (!el && tipFor) hideTip() });
document.addEventListener("click", e => {
  const a = e.target.closest("a[data-item]"); if (a) { e.preventDefault(); gridItem = a.dataset.item; show("grid"); return }
  const el = e.target.closest(SEL); if (el) { el === tipFor && e.pointerType !== "mouse" ? hideTip() : showTip(el) } else hideTip();
});
document.addEventListener("focusin", e => { const el = e.target.closest(SEL); if (el && e.target === el) showTip(el) });
document.addEventListener("focusout", hideTip);
document.addEventListener("keydown", e => { if (e.key === "Escape") hideTip() });
document.addEventListener("change", e => { if (e.target.id === "pick") { gridItem = e.target.value; show("grid") } });
addEventListener("scroll", hideTip, {passive: true});
addEventListener("resize", hideTip);

const root = document.documentElement;
try { const t = new URLSearchParams(location.search).get("theme"); if (t === "dark" || t === "light") root.dataset.theme = t } catch (_) {}
document.getElementById("theme").addEventListener("click", () => {
  const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  root.dataset.theme = dark ? "light" : "dark";
});

const VIEWS = {overview, grid, orders, exceptions, capacity, how};
let current = "overview";
function show(name, keepHash) {
  hideTip();
  current = VIEWS[name] ? name : "overview";
  stage.innerHTML = `<div class="view">${VIEWS[current]()}</div>`;
  document.querySelectorAll(".dock button").forEach(b => b.dataset.view === current ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"));
  if (!keepHash) { try { history.replaceState(null, "", location.pathname + location.search + "#" + current) } catch (_) {} scrollTo({top: 0}) }
}
document.querySelectorAll(".dock button").forEach(b => b.addEventListener("click", () => show(b.dataset.view)));
addEventListener("hashchange", () => show(location.hash.slice(1), true));
show(location.hash.slice(1), true);
</script>
</body>
</html>
"""
