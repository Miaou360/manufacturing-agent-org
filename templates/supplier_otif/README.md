# 📊 Logistics 04 — Supplier OTIF Scorecard (`LOG-04`)

> 🚧 **BUILDING** — not scheduled. Report template + synthetic sample data only. No live data, no mail.

- **Department**: Logistics (`LOG-04`)
- **Status**: `🚧 BUILDING — not scheduled (template + synthetic sample only)`
- **Planned Cadence**: Weekly (Monday `08:00` local plant time, covering Mon–Sat of the previous week). Not yet registered in [`agents/schedule.yaml`](../../agents/schedule.yaml).
- **Recipients**: Operations owner only (no external supplier emails).

---

## 1. Purpose & Scope

**Order vs. receipt → supplier score → weekly scorecard report.**

Measures weekly supplier On-Time In-Full (OTIF) delivery performance by comparing the last truck plan actually sent to each supplier against warehouse goods receipts, computing a transparent `0–100` score per supplier, and publishing a concise two-tab English scorecard workbook for the operations owner.

- **Clear separation from ERP↔WMS GR matching**: ERP interface errors belong to Inventory `01` (`INV-01`) and ERP↔WMS receipt reconciliation belongs to Logistics `03` (`LOG-03`). Logistics `04` reads them as context only and does not re-run ERP↔WMS matching.

---

## 2. Report Format & Scoring Formula

- **Workbook tabs (exactly two)**:
  1. **`Scorecard`** — Ranked summary table per supplier (`Rank`, `Supplier`, `Score (0–100)`, `Grade`, `vs last week`, `Daily qty accuracy (70)`, `Slot adherence (30)`, `Ordered qty`, `Delivered qty`, `Short qty`, `Over qty`, `Part-days short / total`, `Part-days over / total`, `Worst part (score)`) with concise **"How to read"** notes directly underneath.
  2. **`Detail`** — One row per **date × supplier × part** (`Date`, `Supplier`, `Part #`, `Part name`, `Ordered qty`, `Delivered qty`, `Diff (+over / −short)`, `Score (0–100)`, `Status`: `OK` / `SHORT` / `OVER`).

- **Scoring constants (`make_scorecard_sample.py`)**:
  - **Daily quantity accuracy (`70` pts)**: per part-day, weighted deviation `= 2 × short + 1 × over`; `accuracy = max(0, 1 − Σdev / Σordered)`.
  - **Truck-slot adherence (`30` pts)**: same formula per planned truck slot, counting only quantity received within `slot ±2h` (daily-pickup suppliers use the daily accuracy figure).
  - **Excluded from supplier penalty**: truck arrival / no-show (outside supplier control), post-send schedule changes by the plant, plant holidays / quiet days, and trucks cancelled by the plant.
  - **Detail row score**: `max(0, 100 × (1 − (2 × short + over) / ordered))`.
  - **Grades**: `A ≥ 90` · `B 80–89` · `C 70–79` · `D < 70`.

---

## 3. Synthetic Template Files

- [`make_scorecard_sample.py`](make_scorecard_sample.py) — Standalone workbook generator using 100% synthetic data (`Two-Facility Plant`, `Supplier A–D`, `P00100–P00135`).
- [`Supplier_Scorecard_TEMPLATE_SAMPLE_W48.xlsx`](Supplier_Scorecard_TEMPLATE_SAMPLE_W48.xlsx) — Generated sample workbook (`SAMPLE DATA` title preserved).

```bash
python templates/supplier_otif/make_scorecard_sample.py
```
