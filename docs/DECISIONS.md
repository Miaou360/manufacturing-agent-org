# Design decisions

Short records of the choices that shape this system. Each entry gives the decision, the reason, and the cost of the choice.

## 1. One ledger per job, read-only across boundaries

**Decision.** Each job owns one SQLite ledger. Other jobs may read it, but only through read-only connections.

**Why.** A job that fails halfway, or a bad change to one job, must not corrupt another job's data. SQLite fits a single workstation that runs scheduled jobs.

**Cost.** Questions that cross jobs need read-only joins, and no single store holds the whole plant. The ontology layer gives them a shared vocabulary.

## 2. Append-only snapshots with provenance

**Decision.** Loads never overwrite. Each snapshot records the source file hash and the time it was captured.

**Why.** "What did the system see at 06:50?" must have an exact answer. That makes every list and every posting reproducible, and every past morning replayable against a change.

**Cost.** Ledgers grow. Raw files are deleted after seven days; snapshots are kept.

## 3. The ontology is data, and actions are the only writers

**Decision.** Object types, links and actions live in YAML and are validated in code. Only actions change objects. Every action declares its guards, and the registry refuses to run an action whose guard is missing.

**Why.** Rules about the plant should sit on the objects they describe, and every automated change should be explainable after the fact.

**Cost.** A new rule needs a model change, not just a code change.

## 4. Scope belongs to objects, not names

**Decision.** Whether stock is counted is a property of its storage location and its bin, applied per box.

**Why.** In production, a name pattern let two bins in an excluded storage location onto a list. Names change and mix; the booked storage location does not lie.

**Cost.** Mixed bins have to be evaluated per box rather than per bin.

## 5. Rules first, the model in shadow

**Decision.** Count lists come from transparent rule lanes. A gradient-boosted model scores the same bins in shadow and replaces a lane only if it beats it on the same days' results.

**Why.** The floor needs a reason for every bin. A model has to earn the switch on the same days' count results.

**Cost.** Better rankings arrive later than they could.

## 6. A random baseline on every list

**Decision.** Part of each daily list is a random sample.

**Why.** Without it, the hit rate only measures how well the risk lanes agree with themselves.

**Cost.** A few counts per day go to bins with no risk signal.

## 7. Facts only

**Decision.** A count result stores only what was verified. A blank stays null, never zero, and no quantity is inferred from notes.

**Why.** Count results become training labels and accuracy figures. One invented zero distorts both.

**Cost.** Some results stay incomplete until someone recounts.

## 8. Pull forward, never push back

**Decision.** Truck leveling only moves orders to earlier trucks. It changes a supplier's orders only when a truck is over its cap or over the overload threshold, and then as few lines as possible.

**Why.** A late truck stops a line. An early box only waits on a rack.

**Cost.** Some plans are less even than they could be.

## 9. Owner-only alerts and a second lock on outside mail

**Decision.** System alerts go to the owner only. A new kind of mail to suppliers stays owner-only until the owner approves it in writing.

**Why.** Operational mailboxes should carry decisions, not failures. A wrong mail to a supplier can't be unsent.

**Cost.** The owner reads more mail.

## 10. Agents write code under the same discipline

**Decision.** Every code change follows the same path: branch, review by a second agent, approval by a person, then merge outside the morning freeze.

**Why.** The agents that run the plant also change their own code. The review is where silent regressions get caught.

**Cost.** A small fix can wait a few hours for its review.

## 11. Holiday quiet mode: keep collecting, hold routine mail

**Decision.** On plant closure days defined in the plant calendar, scheduled jobs still run and update ledgers, routine emails are held locally instead of sent, and failure alerts still go to the owner.

**Why.** Stopping collection breaks multi-day snapshots and post-holiday comparisons, while sending empty routine emails during a holiday creates noise for suppliers and staff.

**Cost.** Held messages accumulate locally and must be verified before returning to normal operations.

## 12. Dedicated ERP automation sessions with automatic fallback

**Decision.** Automation acquires dedicated read and write ERP sessions tracked by window handle instead of sharing the operator's default session, falling back only when the ERP session cap leaves no free slot.

**Why.** Operators work interactively in the ERP during business hours. Sharing one session risks disrupting live screens or colliding with manual transactions.

**Cost.** Session lifecycle tracking, stale-handle cleanup, and per-role locks add complexity to the ERP adapter.

## 13. Supplier dispatch modes and guarded shipment-status mail

**Decision.** Supplier dispatch supports fixed-slot leveling, dynamic dispatch (holding the daily portal total fixed, shifting same-day times freely, and adding minimum extra boxes only on projected stockout), and daily-pallet-pickup summaries (for partners such as Supplier B). Morning shipment-status mail uses a staged review gate and a receipt-completeness guard (`G6`) before emailing external suppliers.

**Why.** Different supplier contracts need different dispatch rules, and a single incomplete warehouse export would otherwise send false shortage notices to every partner.

**Cost.** Each supplier mode and completeness baseline needs its own test coverage and explicit onboarding approval.

## 14. Post-reboot and on-demand HQ health check

**Decision.** HQ runs a read-only system health check on startup after a reboot and on demand: scheduler parity, daemon freshness, ERP/portal/mail connectivity, stale locks, disk space, and nightly backup age.

**Why.** After an unexpected reboot or configuration change, checking every dependency in one pass surfaces broken prerequisites before the next scheduled slot fires.

**Cost.** Health probes must remain strictly read-only so checking the system never alters live sessions or sends mail.

## 15. Shipment-status plan of record = last truck plan actually sent

**Decision.** Daily shipment-status reconciliation measures supplier receipts against the **last truck plan actually emailed** for that work date — including any extra boxes added to prevent a projected stockout — rather than re-deriving a separate plan from raw portal files.
- **Unreadable-attachment fail-safe:** If a real sent record exists for the work date but its attachment is missing or unreadable, external supplier email is blocked and the notice is diverted to an internal owner only (`SENT_BUT_UNREADABLE`). Fallback to raw portal computation is used only when no truck plan was sent at all.
- **Newly enabled supplier cold-start rule:** When a newly enabled supplier runs on fallback portal data and has no prior delivery-check history of its own, it keeps the full portal-issued add-on quantity instead of capping against other suppliers' prior-day history.
- **Per-job dated quiet-day exceptions:** A job may declare explicit one-time allowed calendar dates (e.g., sending the morning status for the last working day on the first day of a closure) without relaxing holiday quiet mode for other jobs or dates.

**Why.** Suppliers ship to the exact plan they received. Comparing against a recomputed portal baseline creates false over-delivery or short-delivery flags whenever dispatch added stockout-prevention boxes or refreshed the plan.

**Cost.** The receipt checker depends on clean, exact-path send logs and attachment archives (no wildcard directory guessing), with explicit fail-safe routing if an archive is damaged.

## 16. Detection-only portal anomaly hold and no auto-retry on unconfirmed mail

**Decision.** When upstream supplier-portal demand or order totals spike unexpectedly against baseline, dispatch places only the affected supplier on `HOLD` and alerts the owner rather than silently trimming quantities. Separately, every job email verifies that the message actually left the local mail client's Outbox; an unconfirmed send (`SEND_UNCONFIRMED`) never auto-retries, still records the plan of record, and raises an out-of-band alert.

**Why.** Both auto-trimming an upstream spike and auto-retrying an ambiguous email send can cause irreversible harm (under-ordering a legitimate demand surge, or sending duplicate supplier dispatches). Failing closed with an owner alert keeps a human in the loop.

**Cost.** An anomaly hold or unconfirmed send requires a quick owner check and explicit release when the upstream data or mail transport recovers.

## 17. Supplier OTIF scorecard separated from ERP↔WMS receipt matching (`🚧 Building`)

**Decision.** Weekly supplier delivery scoring (`Logistics 04 — Supplier OTIF`, currently `🚧 Building — not scheduled`) compares the last truck plan actually sent against warehouse goods receipts (70% daily quantity accuracy + 30% truck-slot adherence within `±2h`, penalizing shortages `2×` vs. over-deliveries `1×`, excluding carrier no-shows and plant-initiated changes). It is kept strictly separate from ERP↔WMS goods-receipt matching (`Logistics 03` and `Inventory 01`), reading them as context only.

**Why.** An ERP posting failure or interface delay is an internal system issue, not a supplier delivery failure. Mixing the two would distort supplier scorecards.

**Cost.** Two distinct logistics views must be maintained (physical supplier performance vs. ERP↔WMS ledger parity), bridged by read-only cross-ledger queries.

## 18. Desktop mail-client online gate before cloud API migration

**Decision.** Stabilize automated mail delivery on the existing desktop mail client by enforcing an online-connection gate (attach to the user's running client first, wait up to `30 s` for an online server connection, run a read-only Inbox warm-up and short settle, reuse one session per run with pacing, and never close the user's client). Keep migrating to a cloud mail API on hold by owner decision unless duplicate, stalled, or missing dispatches recur.

**Why.** Incident forensics showed that duplicate first-message delivery (two server `Message-ID`s, one Sent Items copy) was caused by a second headless client instance submitting while still reconnecting on a shared offline cache. Fixing the attach-and-online lifecycle resolves the root cause directly without introducing new cloud app registrations, token storage, or external send permissions.

**Cost.** Scheduled jobs rely on keeping the desktop mail client open on the workstation and must respect local client-session isolation; if transport anomalies persist despite the online gate, cloud API migration remains the documented fallback.

## 19. Bundled ERP postings capped at 10 lines/doc and skip-and-report bulk consumption

**Decision.** Every multi-line bundled ERP posting across all agents is capped at **`<= 10` lines per document** (`actions/posting_limits.py`), with pre-save read-back verification and per-document failure isolation (for example, `21` lines split deterministically into `10 / 10 / 1`). In the nightly **Bulk Consumption** job (`Inventory 07`, `23:20` daily), paired WMS/ERP snapshots must be captured within `<= 300 s`, materials not set up at the consumption location are quietly counted in one summary line, and any material hitting a guard or anomaly is excluded from both transfer and goods issue and reported under **"Exceptions — not processed"** (`OK_WITH_EXCEPTIONS`).

**Why.** Small, bounded ERP documents prevent GUI table-scroll pagination hazards, guarantee every line is visible for pre-save read-back, and limit the blast radius of a single-line ERP lock or posting error to one document chunk rather than aborting the whole nightly run. Skipping anomalous materials cleanly instead of retrying blind preserves accounting integrity while surfacing actionable items in the daily summary.

**Cost.** Larger posting batches produce multiple ERP document numbers per run, so the ledger and daily summary track the exact document number per material line.

## 20. No quantity cap on bulk accuracy transfers, zero-read guard, next-day count handoff & BOM session fallback (2026-12-06)

**Decision.**
- **No quantity cap on bulk stock-accuracy transfers**: By owner decision (`2026-12-06`), single-line quantity caps on nightly bulk stock-accuracy transfers are removed for all materials; large verified gaps (e.g., `30,000 EA`) post normally when all remaining guards pass.
- **Missing/zero WMS read guard (`WMS_MISSING_OR_ZERO`)**: If ERP holds warehouse stock for a bulk material but the paired WMS snapshot returned a missing or zero read, the material is skipped into **"Exceptions — not processed"** rather than acted upon.
- **Physical-check bulk exceptions → next-day count list**: Bulk exceptions that need physical floor verification (excluding pure GR/backlog paperwork) are appended to the next day's cycle-count list as a separate **"Extra — bulk exceptions"** section without consuming fixed model/random slots or distorting hit-rate metrics.
- **Weekly BOM collector session fallback**: The Sunday BOM collector acquires its ERP session through the shared fallback helper (reusing an existing automation slot or borrowing a verified idle main-menu window with mandatory `/n` return) so high workstation commit memory does not drop the weekly snapshot.

**Why.** Bulk fasteners routinely carry tens of thousands of pieces per pallet, so an arbitrary single-line transfer cap stalled legitimate alignments every night while real data-quality risks (missing/zero WMS exports, stale pairs, active receipts, open backlogs, and read-back mismatches) are better caught by direct data-integrity guards and next-day floor verification. Similarly, allowing the weekly read-only BOM snapshot to use session fallback avoids silent Sunday data gaps under elevated memory pressure.

**Cost.** Accuracy-alignment transfers rely on paired snapshot freshness (`<= 300 s`), the missing/zero WMS read guard, and pre-save read-back rather than a fixed piece ceiling, and the cycle-count generator tracks bulk-exception rows under a separate isolated lane code.

## 21. Morning truck-plan refresh, upstream planning alert, bulk pending-interface guard & cycle-count ML Phase 1 go-live (2026-12-07)

**Decision.**
- **On-demand Morning Truck-Plan Refresh (`AM Refresh`)**: Re-downloads today's portal exports into an isolated staging directory (preserving the `06:40` baseline), freezes departed trucks (`<= now + 30 min`) at already-sent quantities, never moves unfrozen already-sent quantities to a later truck, routes departed-slot portal additions onto the earliest unfrozen truck, recomputes additional quantities fresh (`max(0, need - new_portal_order)`), falls back to previously sent plans if leveling post-checks fail, and dispatches `UPDATED` only for changed suppliers.
- **Upstream planning-team morning additional alert**: When morning or AM Refresh runs add Day-0 additional quantity computed strictly from `max(0, load - portal_order)` (never a stale displayed flag, excluding pre-first-truck shortages), send at most 1 isolated English alert per day per slot to upstream planning after supplier emails complete.
- **Bulk consumption pending-interface guard**: Before posting a warehouse-to-consumption transfer (`ERP(WH) > WMS(WH)`), subtract un-interfaced WMS goods-issue scans matched 1:1 against recent ERP movement history. Post only the remaining gap; if the entire gap is pending interface (`remaining == 0`), skip the transfer quietly with an informational `PENDING_INTERFACE` note (no exception, no extra cycle count, cost-center consumption unaffected). Symmetric consumption-to-warehouse pullbacks remain active and explicitly logged.
- **Cycle-count ML Phase 1 go-live on the 24-slot model lane**: Graduate the gradient-boosted model from shadow mode to live selection for the 24-slot model lane only (leaving fixed safety/random lanes untouched), scoring at `06:50` with the D-1 model and `< 06:50` read-only watermark (`?mode=ro`). Enforce 4 fail-closed fallbacks to `rule_v1` (stale/missing model, watermark violation, runtime failure, `< 24` valid candidates), record `selector` per assigned bin, track hit rate by selector (excluding bulk-exception rows), and auto-revert to `rule_v1` after 5 working days if rolling hit rate underperforms the 4-week actual `rule_v1` baseline.

**Why.** Mid-morning upstream portal recalculations previously risked altering already-departed trucks, double-counting prior additions, or silently masking stock-start discrepancies; explicit refresh freeze/monotone rules and a computed `load - portal_order` alert close all three failure modes. On nightly bulk consumption, normal WMS→ERP interface lag caused false-positive warehouse transfers right before the interface cleared; subtracting in-flight scans prevents double-booking without reintroducing arbitrary piece caps. Finally, scoping ML go-live to a single guarded lane with read-only watermarking, fail-closed fallbacks, and an objective 5-day rollback lets the model prove value safely without disrupting floor sheets.

**Cost.** AM Refresh maintains a staging snapshot and prior-sent baseline per supplier; the bulk pending-interface guard queries recent ERP movements alongside WMS issue scans; and the cycle-count ledger adds a `selector` column plus a read-only pre-go-live dry-run comparison before enabling the live flag.

## 22. Event-driven refresh validation redesign, tiered backup retention, continuous-cycle gap guards & delivery-check shadow graduation (2026-12-14)

**Decision.**
- **Event-driven afternoon refresh & `~2x`-only auto HOLD**: A read-only mail-folder watcher piggybacking on the existing 10-minute Sent-Items audit tick detects upstream portal re-aggregation completion notices (zero new scheduled tasks, zero Outbox access) and launches an isolated afternoon refresh automatically after a short settle delay. Validation holds automatic dispatches **only** when a `~2x` doubled-quantity signature fires (`>= 80%` of changed parts near `2.0x` while demand is flat; takes priority over recovery). Non-2x variances proceed as `AUTO_SEND_WITH_WARNING` (manual refreshes always send with `[WARNING]` per the always-send rule). Warn-only / sanity-failed runs are never promoted as baselines; weekend and Monday runs compare against same-weekday or same-day morning baselines; `0`-quantity first sends on refresh are skipped; lookahead verification is scoped strictly to dispatched supplier groups; and every run logs `decision_reason`, `baseline_source`, and `baseline_mode` to JSON and the `07:35` morning summary.
- **Tiered local + Sunday-only cloud backup retention**: Daily `03:10` SQLite online `.backup()` + Git bundle archives are written to a local backup directory outside cloud sync (keeping the latest `7` daily copies). Only Sunday archives are copied to cloud sync after SHA-256 verification (keeping the latest `2` weekly copies), with a `< 20 GB` local free-space warning and a 1-line retention summary in the `07:35` brief.
- **Continuous-cycle gap monitor & bounded ERP waits**: When the hourly interface-error pipeline exits early on an extraction guard failure, it writes an explicit `FAILED` row to `pipeline_run_metrics` instead of leaving a silent gap. ERP session registration and scheduler health probes enforce bounded waits, and the 10-minute audit tick raises a single cooldown-gated alert if no `COMPLETED` cycle has occurred for `> 75` minutes.
- **Delivery-check shadow-to-live graduation & terminal-direct governance**: Newly onboarded suppliers run in shadow-only delivery-status verification first (owner preview of recipients and report layout), then graduate cleanly to live `07:30` supplier delivery-status dispatch by clearing them from the shadow list. Permanent agent workflow documentation codifies terminal-direct disk writes verified via `git diff` and a single-page dispatch/validation decision table.

**Why.** Holding automatic refreshes on ordinary schedule jumps delayed valid supplier updates, whereas isolating auto-HOLD strictly to the `~2x` duplicate-export signature stops real upstream bugs without blocking normal operations. Moving daily archive retention to local storage with SHA-256-verified Sunday cloud copies eliminates cloud quota exhaustion while retaining off-machine disaster recovery. Explicit `FAILED` metrics and the `> 75`-minute gap monitor remove silent overnight daemon blind spots.

**Cost.** The 10-minute audit tick carries lightweight read-only state checks (mail folder watch + cycle-gap query), and operators maintain one local backup folder outside cloud sync alongside the weekly cloud archive.
