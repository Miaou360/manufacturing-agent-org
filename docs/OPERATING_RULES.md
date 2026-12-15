# Operating Rules — Production Plant Agent Governance

This document summarizes the standing operating rules used in production to balance **continuous plant supply**, **safe mail and ERP side effects**, and **strict change control**. Agents read this document alongside [`docs/WORKING_PLAYBOOK.md`](WORKING_PLAYBOOK.md) at session start and after any context reset.

---

## 1. Supplier Truck Plan Always-Send Rule

When a supplier portal export shows unexpected variance, **silently holding a morning truck plan is worse than sending with an operator warning** because trucks stop rolling.

- **Morning run (AM)**:
  - Empty or unreadable exports retry every **5 minutes** for up to **30 minutes**.
  - If an export downloads cleanly but day-total cross-check exceeds the configured mismatch threshold (e.g., `> 15%`), retry **once after 5 minutes**. If the mismatch persists, **send the supplier truck plans immediately** (without alarming notes to suppliers) and send an owner-only `[WARNING]` email + alert file.
  - If the export is still empty or unreadable at the 30-minute cutoff, resend the prior day's authoritative sent plan labeled as a morning carryover update, record today's sent plan of record, and alert the owner.
- **Afternoon run (PM) & Refresh**:
  - Retry every **5 minutes** for up to **30 minutes** on empty/unreadable downloads or cross-check mismatches.
  - **Late supplementary-file fallback**: If the two core order exports download cleanly but the supplementary plan/requirement export is still not interfaced at the cutoff, **proceed and send** using that morning's plan/requirement file for item classification and pack/box sizes, cross-check day totals against the morning file's matching date column, and send an owner-only `[WARNING]` noting the missing afternoon plan export.
  - If a cross-check mismatch or demand-anomaly flag persists at the cutoff, **send the plan anyway** with a calm, plain-English one-line note under the greeting (`"Note: This plan may be updated later today if the schedule changes; please load as shown."` — never include internal metrics or error jargon) and send an owner-only `[WARNING]`.
  - Fail closed (`FAILED` + owner `[ALERT]`, zero supplier mails) **only** if the required core afternoon order exports remain empty or unreadable after the cutoff (preserving the morning plan).
- **Target-supplier anomaly scope**: Consistency and demand-anomaly checks are scoped to the configured target suppliers; variance in non-target supplier materials is recorded as informational only and never triggers rejection, retries, holds, or owner warnings.
- **Manual Morning Refresh (`AM Refresh`)**: When upstream planning re-runs morning stock/urgent calculations after `06:40`, an operator-triggered AM Refresh re-downloads today's core exports into an isolated staging directory (leaving the `06:40` baseline untouched), freezes departed trucks (`<= now + 30 min`) at already-sent quantities, never moves unfrozen already-sent quantities to a later truck, routes departed-slot portal additions to the earliest unfrozen truck, recomputes additional quantities fresh (`max(0, need - new_portal_order)`), falls back to previously sent plans if leveling post-checks fail, and sends `UPDATED` only to suppliers whose remaining trucks changed (or a normal first AM plan to previously unsent suppliers that gained today orders).
- **Upstream planning-team morning additional alert**: On morning and AM Refresh runs, when any target-supplier part requires Day-0 additional quantity computed strictly from `max(0, load - portal_order)` (never a stale displayed column, and excluding unfixable pre-first-truck shortages), an isolated notifier sends at most **1 English alert per day per slot** to the configured upstream planning recipients (CC owner; owner-only fallback if unconfigured) showing portal start stock vs. morning ERP stock, today requirement, portal order, and added quantity. Strictly isolated after supplier dispatches so it can never block a truck plan.
- **Event-driven afternoon refresh & validation decision matrix**: A read-only watcher inside the existing 10-minute audit tick detects portal re-aggregation completion notices and triggers afternoon refreshes automatically (within configured hours, daily cap, and cooldown; zero new scheduled tasks). Auto-mode dispatches `HOLD` **only** on a `~2x` doubled-quantity signature (`>= 80%` doubled parts, taking priority over recovery); other variances proceed as `AUTO_SEND_WITH_WARNING` (manual runs always send with `[WARNING]`). Warn-only / sanity-failed runs are never promoted as baselines; weekend/Monday runs compare against same-weekday or morning baselines; `0`-quantity first sends on refresh are skipped; lookahead verification scopes strictly to dispatched suppliers; and every decision logs `decision_reason`, `baseline_source`, and `baseline_mode`.
- **Per-run supplier idempotency**: At most **one email per canonical supplier per run**, even when multiple vendor codes map to the same physical supplier.

---

## 2. Mail Delivery Safety, Online Gate & Deferred Sent-Items Audit

Local desktop mail clients (such as Outlook COM) can lock queued messages if automation inspects items inside the Outbox folder, or **double-submit the first message** (producing two distinct server `Message-ID`s with only one Sent Items copy) if automation spawns a second headless client instance sharing the same offline cache while still reconnecting.

- **Desktop client online gate**:
  - **Attach first**: Attach to the user's already-running desktop mail client first; launch a new instance only if none is reachable.
  - **Wait for online mode**: Never submit a message before the client reports an online server connection — wait up to **30 seconds**, perform a lightweight read-only Inbox warm-up (zero Outbox access), and allow a short pre-send settle window (e.g., `3 s`).
  - **Single session with pacing**: Reuse **one client session per run** with short pacing between messages (e.g., `1 s`), and **never close or quit the user's running desktop client**.
  - **Always-send fallback**: If the client still does not report online after `30 seconds`, send anyway (preserving the always-send rule) and emit an owner-only warning.
- **Zero Outbox item access**: Automation must **never** iterate or open individual items inside `Outbox` (`Outbox.Items.Item(i)` is forbidden). Only read-only `Outbox.Items.Count` is allowed.
- **No pre-send extended property reads** and **no inline post-send polling** that touches the Outbox.
- **Deferred Sent-Items-only audit**:
  - Every mail-sending path records its dispatched subject and timestamp into a local audit queue inside a non-throwing wrapper (`try/except`) so an audit logging failure can **never** fail or block an email send.
  - A lightweight scheduled auditor runs every **10 minutes** during operating hours, reads **Sent Items only**, confirms delivery, and raises an owner alert only if a queued mail is still absent after 10 minutes.
- **No automatic resend**: Unconfirmed emails are never auto-resent; resends happen only on explicit human instruction, at most once per recipient.

---

## 3. Authoritative Sent Plan of Record

Receipt-matching and next-morning supplier status reports must judge deliveries against **the exact plan last sent to the supplier**, not a freshly recomputed portal snapshot that may have shifted overnight.

- **Pre-ingest merge**: Before attributing next-morning early receipts (e.g., `00:00–07:30` receipts belonging to the previous workday's open balance), merge authoritative sent plan quantities into the per-part open-quantity cap so legitimate overnight deliveries are never dropped or misreported as `NOT_DELIVERED`.
- **Fail-safe on corrupted plan record**: If a sent record exists for the workday but its archived attachment cannot be parsed, block external supplier dispatch and divert an alert to the owner only.
- **Shadow-to-live supplier graduation**: Newly onboarded suppliers first run in shadow mode for next-morning delivery status (owner preview of recipient counts, domains, and rendered workbook) before graduating to live external delivery-status dispatch.

---

## 4. ERP Session Cap & Strict Idle User-Window Borrow

Desktop ERP GUIs enforce a low concurrent session limit per user. Automation must protect active human work while avoiding unnecessary job stalls when idle main-menu windows occupy the session cap.

- **Session cap**: Keep concurrent live sessions below the ERP hard limit (e.g., soft cap `4` under a hard limit of `6`).
- **Idle window borrow (fail closed)**: Only when live sessions reach the cap and no automation session is free, automation may temporarily borrow **one** user session **only if all five guards pass**:
  1. The window is on the **main menu only** (never an active posting, order, or query transaction).
  2. No modal dialog is open and the session is not busy.
  3. The status bar has no warning, error, or unsaved-data text.
  4. The window is **not** the active desktop foreground window.
  5. Verified keyboard/mouse idle time is at least **120 seconds** (unknown idle state refuses borrow).
- **Mandatory clean return**: In a `finally` block, always navigate the borrowed window back to the main menu (`/n`). **Never close the user's window, never log off, and never register a borrowed window as a permanent automation session.** If returning to the main menu fails, emit a high-priority alert file. Log every borrow to an append-only audit JSONL and surface 24-hour borrow counts in the morning ops summary.

---

- **Continuous-cycle gap monitor & bounded waits**: Early ERP extraction guard exits record an explicit `FAILED` row in `pipeline_run_metrics`; ERP session registration and scheduler health probes use bounded timeouts; and the 10-minute audit tick alerts (with cooldown) whenever no `COMPLETED` hourly cycle occurs for `> 75` minutes.

## 5. Month-Start Posting Date Discipline

At month-end / month-start boundaries, ERP interface error and backlog clearing transfers must respect accounting period alignment.

- **Error-date basis**: Determine the posting/document date from the underlying error snapshot's error date:
  - **Prior-month error**: Post with document date and posting date equal to the **last calendar day of the prior month**.
  - **Current-month error**: Post with **today's date**.
  - **Mixed-month material**: Split transfer quantities by error date into separate documents (prior-month share on prior month-end; current-month share on today's date). If per-error attribution is ambiguous, never guess — post only the current-month share and list the prior-month remainder for human review.
  - **Roundtrip transfers**: All legs of a roundtrip must use the exact same date pair.
  - **Older than prior month (`>= 2` months)**: Never auto-post; list for human review.
- **Closed accounting period**: If the ERP rejects a prior-month-end posting because the period is closed, **never silently fall back to today's date** — skip the item, write an alert, and notify the owner once per run.
- **Bundled ERP postings capped at 10 lines per document**: Every multi-line bundled ERP posting (stock transfers, backlog batches, and bulk goods issues) uses shared `actions/posting_limits.py` (`MAX_LINES_PER_BUNDLED_DOC = 10`). Larger sets split stably by material ID into separate documents (e.g., `21` lines → `10 / 10 / 1`), verify read-back before saving each document, isolate failures per document so remaining chunks still post, and record the exact ERP document number per material.
- **Bulk consumption — pending-interface guard, no transfer quantity cap, anomaly skip-and-report & next-day count handoff**: Nightly bulk consumption requires a freshly paired WMS/ERP stock snapshot (`<= 300 s` skew). Before posting a warehouse-to-consumption transfer (`ERP(WH) > WMS(WH)`), the pending-interface guard subtracts un-interfaced WMS goods-issue scans matched 1:1 against recent ERP movement history: only the remaining gap posts, and if the entire gap is pending interface (`remaining == 0`), **no transfer** posts and `PENDING_INTERFACE` is logged informatively (not an exception, does not block cost-center consumption, and does not create an extra cycle count; symmetric consumption-to-warehouse pullbacks remain active and explicitly logged). By owner decision, there is **no quantity cap on stock-accuracy transfers** into the consumption location (large verified gaps post normally). Remaining guards exclude any anomalous material — missing/zero WMS read for a material holding ERP stock (`WMS_MISSING_OR_ZERO`), stale pair (`> 300 s`), active goods receipt in flight, open backlog reservation/error, non-own stock only, invalid quantity, unmapped location, read-back mismatch, or chunk save failure — from both the accuracy-alignment transfer and the cost-center goods issue, listing it under **"Exceptions — not processed"** with its reason code (`status = OK_WITH_EXCEPTIONS`, subject appends `(N exceptions)`). Physical-check-type bulk exceptions (excluding pure GR/backlog paperwork) are appended to the next day's cycle-count list as a separate **"Extra — bulk exceptions"** section (isolated from model/random slots and model hit-rate metrics). Materials not extended at the consumption location are quietly summarized as a single count line rather than an exception.
- **Cycle-count ML Phase 1 go-live & rollback discipline**: When promoting a trained gradient-boosted model from shadow mode to the 24-slot model lane (`Lane M`), scoring runs at `06:50` using the fresh prior-day model (`<= 24 h`) and strictly read-only (`?mode=ro`) features filtered to `< D 06:50` (zero future leakage). Four fail-closed guards revert that day's list to `rule_v1` (missing/stale model, watermark violation, runtime/feature failure, or fewer than 24 valid candidates). Every assigned bin records its `selector` (`l1_lgbm` vs. `rule_v1`), hit rates are reported separately by selector (excluding bulk-exception rows), and a 5-working-day automatic rollback reverts to `rule_v1` if rolling hit rate falls below the 4-week actual `rule_v1` baseline. Floor count sheets remain unchanged; selector tags appear in the owner-only summary mail.

---

## 6. Operational Freeze Windows

Never merge to `main`, restart daemons, push public releases, or run heavy test/database scans during:

- **Morning operational window** (`06:20–07:35` local plant time): daily truck plans, cycle-count publishing, reconciliation, delivery status, and morning ops summary.
- **Hourly continuous pipeline window** (`hh:00–hh:08`): hourly ERP interface-error resolution cycle.
- **Afternoon truck-plan window** (`13:10–14:10` local plant time): afternoon supplier plan retry loop and afternoon pulling-plan capture.
- **Late-evening bulk consumption window** (`23:20–23:45` local plant time): daily bulk accuracy transfer and cost-center goods-issue posting.
- **Pre-job buffer**: 30 minutes before any scheduled job sharing the modified module, database, or browser profile.

---

## 7. Repository Governance, Backup & Test Isolation

- **Private operations vs. public showcase & tiered backups**: Operational code and data remain strictly local with tiered `03:10` integrity-verified backups (`7` daily local archives outside cloud sync + Sunday-only SHA-256-verified cloud copy keeping latest `2`, `< 20 GB` free-space warning). The public showcase contains only generalized architecture, synthetic plant fixtures, and documentation — every release passes automated privacy scans, unit tests, and human-approved review outside freeze windows.
- **Worktree test isolation**: Automated test suites run exclusively inside isolated git worktrees with explicit test-mode environment flags so tests can never touch live operational ledgers, ERP sessions, or mail clients.
