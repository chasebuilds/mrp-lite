# mrp-lite

Material requirements planning for small manufacturers and makers. Give it an item master, a bill of
materials, demand by period and your open orders; it validates the BOM, nets requirements level by level,
sizes lots, offsets lead times, pegs every planned order back to the demand that caused it, raises
exception messages and checks rough-cut capacity. Pure Python standard library at runtime, exact
`Decimal` arithmetic, CSV or xlsx in and out, and a self-contained HTML report.

![Overview of the HTML report](docs/overview.png)

| MRP grid | Dark theme, rough-cut capacity |
|---|---|
| ![MRP grid view](docs/grid.png) | ![Capacity view in dark theme](docs/dark.png) |

![Exception messages view](docs/exceptions.png)

## Quickstart

```bash
pip install -e ".[xlsx]"          # xlsx extra is optional (openpyxl)
mrp-lite generate --out examples/desk-lamp   # synthetic desk lamp kit dataset
mrp-lite validate examples/desk-lamp
mrp-lite plan examples/desk-lamp --out out --xlsx
mrp-lite peg ARM-ASM 4 --data examples/desk-lamp
mrp-lite eval --out docs/eval.md
```

`plan` writes to `out/`:

| file | what it holds |
|---|---|
| `mrp_grid.csv` | the classic rows per item: gross requirements, scheduled receipts, projected on hand, net requirements, planned order receipts, planned order releases; a `PD` (past due) column then periods 1..H |
| `planned_orders.csv` | every planned order: release and receipt period and date, release and receipt quantity, past-due flag |
| `exceptions.csv` | expedite, de-expedite, cancel, past due, negative projected on hand, overload |
| `capacity.csv` | load vs available hours per work center per period |
| `issues.csv` | validation warnings |
| `pegging.json` | per planned order: what it covers, the parent orders above it, and the top-level demand it supports |
| `mrp_plan.xlsx` | all of the above, one sheet per item (with `--xlsx`) |
| `report.html` | frosted-glass report, light and dark, no external files or fonts |

Example from the synthetic data:

```text
$ mrp-lite plan examples/desk-lamp --out out
planned 62 orders for 16 items over 12 periods (1 past due)
exceptions: DEEXPEDITE 4, EXPEDITE 2, NEGATIVE_POH 1, OVERLOAD 5, PAST_DUE 1, PAST_DUE_DEMAND 1, PAST_DUE_RECEIPT 1

$ mrp-lite peg ARM-ASM 4 --data examples/desk-lamp
P0017 ARM-ASM: receive 440 in period 4, release 454 in period 3
  17 -> parent order P0009 (LAMP-KIT) in period 4
    P0009 LAMP-KIT: receive 93 in period 5, release 93 in period 4
      83 -> demand MPS-LAMP-W05 for LAMP-KIT in period 5
      10 -> demand MPS-LAMP-W06 for LAMP-KIT in period 6
  ...
  top-level demand supported (in units of the item that carries each demand):
    15.172 -> MPS-LAMP-W05 (LAMP-KIT, period 5)
    94.828 -> MPS-LAMP-W06 (LAMP-KIT, period 6)
    ...
```

## Inputs

A dataset is a folder. Each table can be `.csv` or `.xlsx` (first sheet). Headers are case-insensitive.

| table | columns |
|---|---|
| `items` (required) | `item, description, type` (make/buy)`, uom, lead_time` (periods)`, lot_rule` (LFL, FOQ, EOQ, POQ, MINMAX)`, lot_qty, min_qty, max_qty, multiple, poq_periods, annual_demand, setup_cost, holding_cost` (per unit per year)`, safety_stock, scrap_pct, on_hand` |
| `bom` | `parent, component, qty_per, scrap_pct, effective_from, effective_to` |
| `demand` (required) | `item, period` or `date, qty, ref` (MPS lines, sales orders, spares) |
| `receipts` | `order_id, item, period` or `date, qty` (open purchase and work orders) |
| `work_centers` | `work_center, hours_per_day` |
| `routings` | `item, work_center, hours_per_unit, setup_hours` |
| `settings.toml` (required) | see below |

```toml
[planning]
start = "2027-01-04"      # first period starts here
bucket = "week"           # week | day
horizon = 12              # number of periods
order_decimals = 0        # planned orders round UP to this many decimals
reschedule_tolerance = 0  # periods of slack before expedite / de-expedite fires

[calendar]
weekend = ["sat", "sun"]
holidays = ["2027-01-18", "2027-02-15"]
```

Weekly buckets are seven calendar days from `start`; a week with no working days is a closed period.
Daily buckets contain working days only. A date that falls on a non-working day maps to the previous
working period (needed earlier, never later). Dates before `start` are past due; dates after the horizon
are ignored with a warning.

## The MRP logic, step by step

1. **Validate.** Cycles in the BOM (reported with the loop path, for example `PART -> SUB -> PART`),
   parents or components missing from the item master, `qty_per <= 0`, fractional quantities of a
   counted unit (EA, PCS, SET ...), unknown units, orphan items (no BOM and no demand), make items
   without components, buy items with a BOM, overlapping duplicate lines, bad effectivity windows,
   negative parameters and missing lot-size parameters. Errors stop planning; warnings do not.
2. **Low-level codes.** Every item gets the deepest level at which it appears in any BOM (longest path
   from a top-level item, in topological order). A shared screw used directly by a kit and inside a
   subassembly gets the deeper code, so it is planned once, after every parent.
3. **Gross requirements.** Independent demand per period, plus, for components, each parent planned
   order release times `qty_per / (1 - line scrap %)`, in the release period, using the BOM lines whose
   effectivity window contains that period's start date. Past-due demand and receipts land in period 1.
4. **Netting.** For t = 1..H, carrying projected on hand (PAB) from the previous period:
   `available = PAB[t-1] + scheduled receipts[t] - gross[t]`. If `available < safety stock`, the net
   requirement is `safety stock - available`.
5. **Lot sizing.** The net requirement becomes one or more planned receipts:
   - **LFL** (lot for lot): exactly the net.
   - **FOQ**: whole multiples of `lot_qty`, `lot_qty * ceil(net / lot_qty)`.
   - **EOQ**: `max(net, EOQ)` with `EOQ = sqrt(2 * D * S / H)`; `D` is `annual_demand`, or if blank the
     horizon's gross requirements annualized (52 weeks, or 52 x working days per week).
   - **POQ**: covers the net plus the requirements of the next `P - 1` periods. `P = poq_periods`, or if
     blank `round(EOQ / average demand per period)`, at least 1.
   - **MINMAX**: `max(net, min_qty)` rounded up to `multiple`; if that exceeds `max_qty`, it is split
     into orders capped at `max_qty` (rounded down to a multiple) plus a remainder order.
   - EOQ or POQ without the cost inputs fall back to lot for lot, with a warning.
   Then `PAB[t] = available + planned receipts[t]`, which is never below safety stock.
6. **Scrap yield.** The release quantity is `receipt / (1 - item scrap %)`, rounded up, so the good
   output covers the receipt. BOM-line scrap (step 3) inflates the component requirement instead.
7. **Lead-time offset.** The release goes `lead_time` open periods before the receipt (closed weeks are
   skipped; days before the horizon count as open). A release before period 1 is **past due**: it is
   placed in the `PD` column, its components are needed in period 1, and a `PAST_DUE` message says how
   many periods late it is.
8. **Explode** releases into the next level and repeat in low-level-code order.
9. **Exception messages.**
   - Each open order is needed in the first period where on hand plus the earlier open orders, minus
     cumulative gross requirements, falls below safety stock (the classic re-scheduling assumption).
     Needed earlier than due: `EXPEDITE`. Later: `DEEXPEDITE`. Never within the horizon: `CANCEL`.
     `reschedule_tolerance` adds slack. The plan itself keeps open orders on their current dates.
   - `NEGATIVE_POH`: on hand plus open orders goes negative inside the item's lead time, so only
     expediting can cover it.
   - `PAST_DUE`, `PAST_DUE_DEMAND`, `PAST_DUE_RECEIPT` as above, and `OVERLOAD` from the capacity check.
10. **Pegging.** Per item, supplies (on hand, then by period: open orders before planned orders) are
    matched first-in-first-out to gross requirement slices (by period: independent demand first). Because
    PAB never drops below safety stock, no demand is ever pegged to a later supply (a test checks this on
    random plans). A component order that covers `x` of a parent order's slice of size `R` carries the
    share `x / R` of whatever that parent order covers, up to independent demand. Supply left over is
    pegged to stock (safety stock or lot-size remainder).
11. **Rough-cut capacity.** Each planned order of a routed item loads `setup_hours + hours_per_unit x
    release qty` onto its work center in the release period (past due loads period 1). Available hours
    are `hours_per_day x working days`. Overloads are reported, not moved.

**Rounding.** Quantities are `Decimal` throughout. Gross requirements, dependent demand and projected
on hand are exact. Planned order receipts and releases are rounded **up** (`ROUND_CEILING`) to
`order_decimals` places (default 0, whole units), so a plan never under-orders. Exports round half-up
to 4 places for display only.

**Exports.** Text cells that start with `=`, `+`, `-`, `@`, tab or carriage return are prefixed with an
apostrophe in CSV and xlsx so a spreadsheet does not run them as formulas; plain numbers such as `-5`
are left alone. Paths go through `pathlib`; xlsx sheet names are made legal and unique.

## Tests

`pytest` runs hand-worked examples with the arithmetic in the comments: every lot-sizing rule (including
the MINMAX split and the EOQ annualization), safety stock, item and BOM-line scrap, a multi-level BOM with
a shared component at two levels, lead times crossing the horizon start, closed weeks and daily buckets,
effectivity switches, expedite / de-expedite / cancel, negative on hand inside the lead time, rough-cut
load with a holiday, cycle detection with the loop path (and a 3,000-level chain), pegging through two
levels with a fractional share, pegging invariants on 60 random plans, CSV formula guards, xlsx round
trips, HTML escaping, and a scan for em dashes.

## Eval

There is no ground truth for a material plan, so `mrp-lite eval` does two honest checks. Numbers below
are from `mrp-lite eval --instances 300 --seeds 40 --seed 0` (full output in [docs/eval.md](docs/eval.md)).

**(a) Differential check.** 300 random acyclic BOMs (2 to 4 levels, shared components, every lot rule,
item and line scrap, safety stock, lead times 0 to 3, open orders, effectivity windows, holidays, closed
weeks, weekly and daily buckets, 0 to 2 order decimals) are planned by the engine. The planned order list
is then replayed by `naive.py`, an independent per-period simulator that shares no planning code. It
checks that stock never drops below safety stock, every release sits exactly `lead_time` open periods
before its receipt, the release yields the receipt after scrap, and quantities respect the lot rule and
rounding step.

| measure | value |
|---|---|
| random BOM instances | 300 |
| items planned | 2,716 |
| planned orders replayed | 15,428 |
| item-periods checked | 38,694 |
| instances with no past-due release (lead time fully honored) | 62 |
| past-due planned orders (release before the horizon start) | 4,210 |
| violations found | 0 |

Past-due orders are counted, not hidden: when the horizon starts with a shortage inside the lead time,
the stock check only holds if those orders are expedited. To show the checker can fail, plans built
from deliberately wrong inputs are replayed against the true data:

| mutation | instances where the wrong input changed the plan | caught |
|---|---|---|
| ignore safety stock | 241 | 241 (100%) |
| ignore BOM-line scrap | 151 | 142 (94%) |
| ignore item scrap | 240 | 240 (100%) |
| drop last order per item | 267 | 267 (100%) |

The 9 uncaught BOM-line scrap cases are plans that changed but still had enough lot-size slack to stay
above safety stock, so there was nothing to catch.

**(b) Lot-sizing cost.** One item, 52 weekly buckets, zero lead time, no starting stock, setup cost 150,
holding 0.5 per unit per week on end-of-week stock, 40 seeds per demand pattern. FOQ is about four weeks
of mean demand; MINMAX uses min = EOQ / 2, max = 2 x EOQ, multiple 25. WW is the Wagner-Whitin optimum
for the same demand, computed in the eval only as a floor.

| pattern | LFL | FOQ | EOQ | POQ | MINMAX | WW (optimum) |
|---|---|---|---|---|---|---|
| steady (mean 100, sd 15) | 7,800 (+54.5%) | 7,173 (+42.1%) | 6,492 (+28.6%) | 5,195 (+2.9%) | 7,880 (+56.1%) | 5,047 |
| seasonal (100 +/- 70) | 7,792 (+62.0%) | 7,223 (+50.1%) | 6,394 (+32.9%) | 5,202 (+8.1%) | 6,732 (+39.9%) | 4,811 |
| lumpy (35% of weeks, 100 to 400) | 2,741 (+8.0%) | 6,451 (+156.0%) | 3,919 (+52.9%) | 2,795 (+10.7%) | 3,128 (+24.2%) | 2,537 |

Mean total cost (setups + holding), percent above the optimum in brackets. What it says: POQ, which
orders whole periods of demand, gets within 3 to 11% of optimal on all three patterns. EOQ pays for the
leftover fractions it carries between periods in discrete buckets. Lot for lot is fine for lumpy demand
(few orders anyway) and poor for steady demand. A fixed lot sized for average demand is the worst choice
for lumpy demand. These are synthetic patterns with one cost ratio; your costs will move the ranking.

## Limits

- Infinite-capacity MRP. Rough-cut load is reported; nothing is leveled, sequenced or finitely scheduled.
- One site, one stocking location, no transfers, no multi-plant sourcing.
- No forecasting or demand consumption; demand is taken as given per period.
- Open orders are never moved by the plan, only flagged; no firm planned orders or time fences.
- Lead times are whole periods and fixed (no queue, run or quantity-dependent lead time).
- No alternate or phantom BOM items, no co-products, no lot or serial tracking, no costing.
- Scheduled receipts carry no remaining routing work, so they add no capacity load.
- `NEGATIVE_POH` only fires inside the lead time; later shortages are normal planned orders.
- EOQ and POQ assume the same setup and holding cost for every order; the cost eval is single-item.

## Data

Every dataset here is synthetic: the desk lamp kit, clip light kit, parts, quantities, purchase orders
and work centers are invented for the example. No real company or product data is included.

## Related projects

- [stock-forecast](https://github.com/chasebuilds/stock-forecast): inventory demand forecasting and reorder points
- [cycle-count](https://github.com/chasebuilds/cycle-count): inventory cycle counting and count variance
- [bom-cost](https://github.com/chasebuilds/bom-cost): bill of materials cost rollup

## License

MIT, see [LICENSE](LICENSE).
