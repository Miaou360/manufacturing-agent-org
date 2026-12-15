# Working Playbook — Recurring Inputs to Standard Action

This playbook defines the standard operating response for recurring human inputs in a Brain / Executor / Human governance loop. Both agents read this file alongside [`docs/OPERATING_RULES.md`](OPERATING_RULES.md) at the start of work and immediately after any context reset — checking written rules and prior handoffs **before** asking the human owner routine questions.

---

## 0. Session-Start & Post-Reset Checklist

1. Read `docs/WORKING_PLAYBOOK.md`, `docs/OPERATING_RULES.md`, and `docs/SAFETY.md`.
2. Read the latest open handoff threads, status board, and any active alert files.
3. Before asking the owner *"what is this for?"* or *"where does this go?"*, check: **this playbook -> job documentation -> operating rules -> the last handoff of the same type**. Ask only what is genuinely missing or ambiguous (for example, an illegible handwritten count).

---

## 1. Recurring Human Inputs

### 1.1 Daily Floor Cycle-Count Sheet (scanned PDF or photo)
- **Purpose**: Ground-truth physical audit ingestion into the audit ledger and ML label store. Always ingest; never ask what it is for.
- **Reviewer Agent**:
  1. Pull book values (bin, part, book label count, book quantity) directly from the issued daily count workbook — **never OCR printed columns**. Read only handwritten counted quantities and floor remarks.
  2. Populate the structured result workbook using consistent notation (`Match - field checked.` or `Field: label count A -> B (...)`).
  3. Apply factual-integrity rules: unmarked or checked rows count as matches; any written correction is a difference; when box count matches but piece count differs, record the piece difference explicitly so downstream converters flag it; missing or extra parts are noted without inventing quantities; unprovided fields (cause code, minutes spent, counter ID) remain `NULL`.
  4. Ask the human owner only about illegible entries and record confirmations with date attribution.
- **Executor Agent**:
  - Ingest via the standard collector in a quiet window (outside freeze windows), verify piece-level conversion and ML label sync, and report a one-line summary: hit rate vs. prior day, misses by selection lane, and shadow-model ranking comparison.

### 1.2 Handoff Review Request
- Read every new handoff turn -> verify quantitative claims against actual files, ledgers, or verbatim logs (never rely on summaries alone) -> brief the human owner concisely on what finished, what carries risk, and what needs a decision -> issue one consolidated next-step brief.

### 1.3 Mail Delivery Incident ("Not Received / Sent Twice / Warning Received")
- Inspect Sent Items, Inbox, and job logs first. For duplicate-mail reports, compare server `Message-ID`s in Inbox vs. Sent Items before assuming an application retry loop. Follow [`docs/OPERATING_RULES.md §2`](OPERATING_RULES.md#2-mail-delivery-safety-online-gate--deferred-sent-items-audit): **never touch Outbox items**, never auto-resend, and resend only on explicit human instruction (once per supplier).

### 1.4 ERP / WMS Screenshot ("This Number Is Wrong")
- Treat as a deterministic logic bug report: inspect the job's time window and filters, reproduce against the saved snapshot, explain the root cause in plain language, prepare a regression-tested fix in an isolated worktree, and propose a correction notice only if requested.

### 1.5 Explicit Human Decisions & Approvals
- Record every decision verbatim in the handoff thread. Approvals are granted **per item** (never blanket): new external recipient, new ERP posting type, ledger/record deletion, new scheduled task, or public showcase push.

### 1.6 End-of-Day Handover
- Review open handoffs, summarize overnight scheduled jobs, list items awaiting human approval the next morning, and confirm the next check-in time.

---

## 2. Standing Conventions

- **Operational outputs**: External supplier emails, operational reports, and workbooks are written in clear English and always display **part number + part description** side by side.
- **Secrets & credentials**: Agents never modify `.env` files and never automate interactive ERP login or MFA.
- **Terminal-direct file writes**: Agents write code and documentation changes directly to disk via terminal commands and verify every change with `git diff` (no IDE Accept dependency).
- **Factual integrity**: Never fabricate unprovided field values; keep unknown ground-truth fields `NULL` and isolate any proxy estimates in separate derived columns.
- **Bundled posting & bulk exception rule**: Multi-line ERP postings never exceed `10` lines per document (`actions/posting_limits.py`). In nightly bulk consumption, un-interfaced WMS issue scans are subtracted before warehouse-to-consumption moves (`PENDING_INTERFACE` when fully in-flight, no false exception), stock-accuracy transfers have **no quantity cap** (owner decision), while remaining guards (stale pair `> 300 s`, missing/zero WMS read, active GR, open backlog, read-back mismatch) skip anomalous materials into **"Exceptions — not processed"** (`OK_WITH_EXCEPTIONS`) and append physical-check exceptions to the next day's count list under **"Extra — bulk exceptions"** (outside model slots); non-extended materials remain a single quiet count line.
- **Morning truck-plan refresh & upstream planning alert**: Operator-triggered AM Refresh isolates re-downloads from the `06:40` baseline, freezes departed trucks (`<= now + 30 min`), never shifts already-sent quantities later, routes departed-slot portal additions to the earliest unfrozen truck, recomputes additional quantities fresh, and emails `UPDATED` only to changed suppliers. When AM or AM Refresh adds Day-0 additional quantity (`max(0, load - portal_order)`, excluding pre-first-truck shortages), an isolated notifier sends at most 1 English alert/day/slot to upstream planning after supplier dispatches finish.
- **Cycle-count ML Phase 1 guardrails**: Promoting the shadow ML model to the 24-slot model lane runs at `06:50` with D-1 model + `< 06:50` read-only watermark, enforces 4 fail-closed fallbacks to `rule_v1`, records per-bin `selector` (`l1_lgbm` vs. `rule_v1`), splits hit-rate tracking by selector (excluding bulk exceptions), and auto-rolls back after 5 working days if rolling hit rate underperforms the 4-week `rule_v1` baseline.
- **Event-driven refresh, tiered backup & cycle-gap monitoring**: Afternoon portal re-aggregation notices trigger automatic refreshes guarded by a `~2x`-only auto-HOLD decision table; daily `03:10` backups keep `7` local copies plus `2` Sunday-only SHA-256-verified cloud copies; and hourly interface-error runs record explicit `FAILED` extraction metrics monitored by a `> 75 min` cycle-gap guard.
- **Rule evolution**: Whenever the same human request recurs twice, add a concise entry under §1 referencing the governing decision rather than duplicating prose across multiple documents.
