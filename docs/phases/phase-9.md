# Phase 9: Finance

Status: built, awaiting approval · Started 2026-12-09

## Goal
Every collection is recorded by one person and confirmed by a second, named person before it counts. The Bishop sees monthly totals by type with the trend. A member's giving shows on their profile, with a yearly statement PDF, only for those allowed, and every look at it is logged. Finance records are never deleted, every change is audited, and the Super Admin and department leaders can't reach any of it.

## Owner decisions
- **R-43 Verifier (2026-12-09):** the counter names the verifier when recording. Only that person can confirm or reject it, and only they are notified. While it is pending, the counter can name someone else (e.g. the verifier is away).
- **R-44 Corrections (2026-12-09):** the counter can edit a pending entry, and the edit still needs verifying. A verified entry is locked: to correct it, the Bishop rejects it with a reason and a corrected entry is recorded. Nothing is ever deleted.
- **R-45 Treasurer (2026-12-09):** the Treasurer role keeps `finance.record` and `finance.verify` only. They see the record form and the entries, with amounts, but not the monthly totals. Member names on named tithes need `finance.view_individual`, except for the counter and verifier of that entry.

## Rules (ADR-048)
- **Statuses:** `pending_verification` → `verified`, or `rejected` with a reason. Only verified entries count in totals; pending ones show as "awaiting verification".
- **Two people (PRD AC1):**
  - the verifier must hold `finance.verify` at church scope, be active, and not be the counter;
  - this is checked when recording, when changing the verifier and when verifying;
  - a database CHECK enforces `counted_by <> verified_by`.
- **Who does what:**
  - record: `finance.record`;
  - verify or reject a pending entry: the named verifier;
  - edit a pending entry: the counter;
  - reject a verified entry: holders of `finance.verify` + `finance.view_totals` at church scope (the Bishop), not the counter, with a reason.
- **Notifications:**
  - the named verifier when an entry is recorded or handed to them;
  - the counter when it is rejected.
- **Audit:** create, edit (before/after), verify, reject, and every read of an individual's giving (PRD AC3).
- **M-Pesa:** the reference is required for M-Pesa and unique across collections (stops the same transaction being entered twice). Cash has none.
- **No access by default:** every finance endpoint needs a `finance.*` permission at church scope. The Super Admin and department leaders get 403 (PRD AC2). Finance entries in the general audit log are hidden from anyone without `finance.view_totals`.

## API
- `GET /finance/summary?month=YYYY-MM`: verified total, by type, change vs the previous month, the last 6 months, and the pending total. Needs `finance.view_totals`.
- `GET /collections?month=&status=&page=`: the entries. Needs `finance.record`, `finance.verify` or `finance.view_totals`. Member names follow R-45. Each item says what the caller can do (`can.verify`, `can.edit`, `can.reject`).
- `GET /collections/{id}`.
- `POST /collections`: `{date, service_id?, type, amount_cents, method, mpesa_ref?, member_id?, verifier_id, note?}` → 201. Needs `finance.record`.
- `PATCH /collections/{id}`: the counter, while pending.
- `POST /collections/{id}/verify`: the named verifier.
- `POST /collections/{id}/reject` `{reason}`: see the rules above.
- `GET /finance/options?date=`:
  - verifiers (other `finance.verify` holders);
  - the services on that date;
  - types.
  Needs `finance.record`.
- `GET /finance/members?q=`: names and ids only, for the named-tithe search (the Treasurer has no `members.view`). Needs `finance.record`.
- `GET /members/{id}/giving?year=`: totals by month, by type, and the year's gifts. Needs `finance.view_individual`. Audited each time.
- `GET /members/{id}/giving/statement.pdf?year=`: verified gifts for the year. Needs `finance.view_individual`. Audited.
- `GET /finance/audit?page=`: create, edit, verify and reject entries. Needs `finance.view_totals`.
- The dashboard finance card becomes real (R-31): the verified month total and its change.
- The member export includes giving only when the exporter has `finance.view_individual` (ADR-019).

## Web
- **`/finance`**, as the mockup:
  - "Bishop only" becomes a lock badge naming the access;
  - the month card with total, the bar by type, and "▲ 6% vs October", plus month back and forward (`view_totals`);
  - **Record a collection**: date, service, type chips, amount, Cash / M-Pesa (+ reference), member search for named tithes, counted by (you), verified by (choose), and "Save & send for verification" (`record`);
  - **Waiting for you to verify**: Confirm, or Reject with a reason;
  - the entries by Sunday with Verified / Awaiting 2nd counter / Rejected badges. The counter can edit while pending;
  - an "Audit log →" link (`view_totals`).
- **Member profile Giving tab:** this year by month and by type, recent gifts, "Download statement (PDF)", and the year picker.
- **Dashboard:** the finance card shows the verified month total.
- **Notifications** link to the entry.

## Data (migration 0011)
`collections`:
- id, date, service_id;
- type (tithe/offering/thanksgiving/building_fund/special_seed), amount_cents > 0;
- method (cash/mpesa), mpesa_ref (unique when present; required for M-Pesa);
- member_id, note;
- counted_by, verified_by (the named verifier), verified_at;
- status, reject_reason, rejected_by, rejected_at;
- timestamps.

Constraints:
- `CHECK counted_by <> verified_by`;
- the statuses match their timestamps;
- indexes on (date) and (member_id).

Collections are never deleted. An anonymised member's collections stay linked to their anonymised row (ADR-032).

## Tests
- **pytest:**
  - **AC1:** the same person can't be both (API 422 and the DB CHECK). Only the named verifier can verify.
  - **AC2:** the Super Admin, leaders, Secretary and usher get 403 on every finance endpoint, including giving and the statement.
  - **AC3:** each giving read and statement download writes an audit entry.
  - Totals only count verified entries, by Nairobi month; the trend.
  - Edits stay pending and are audited; verified entries are locked; rejection; duplicate M-Pesa references.
  - The names rule (R-45); finance entries hidden in the general audit log.
  - The statement PDF contains the gifts; the dashboard card; the export rule.
  - The permission matrix.
- **Vitest:** amount parsing and formatting, type labels, trend text.
- **Playwright:** the Bishop records and the Treasurer verifies; the Treasurer sees no totals; the Super Admin gets the restricted page; the Giving tab.

## Exit criteria
Tests prove: the same person can't count and verify; the Super Admin and department leaders get 403 on all finance endpoints by default; every individual-giving view is logged.

## Decisions to record
ADR-048 (collections verification and access); R-43 to R-45.

## Outcome (2026-12-09)
Built as planned, with these notes:
- **M-Pesa references** must look like a real code (8–12 letters and digits). They are stored in capitals and are unique, so the same transaction can't be entered twice.
- **Future dates** are refused. The service is optional (e.g. a mid-week thanksgiving) but must be on the same date.
- **Envelope tithes** without a name count in the totals but not on any statement. The statement says so.
- **Rejected entries** stay visible (struck through) and never count.
- **On the screen,** rejecting a verified entry sits behind "Something wrong? Reject and re-record", so it isn't pressed by accident.
- **Already in place:** the Bishop's notification on finance permission changes was built in Phase 1 (ADR-030) and is covered by `test_grants.py`.

Tests:
- pytest `test_finance.py` (19), covering:
  - AC1 in the API and the database;
  - AC2 for the Super Admin, both leader roles, the Secretary, the usher and a department-scoped Treasurer, on all 12 endpoints;
  - AC3 for the giving read and the statement;
  - totals, edits, locking, rejection, M-Pesa, the names rule, the export, and hiding finance from the audit log.
- The permission matrix and the dashboard tests are updated.
- Vitest: `lib/finance/format.test.ts`.
- Playwright: `e2e/finance.spec.ts` on desktop and Pixel 7 (the Bishop records, the Treasurer confirms, the Super Admin is kept out).
