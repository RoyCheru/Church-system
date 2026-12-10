# Data Model

Version 0.2 · 2026-12-05. Refined from brief §5 plus owner answers. Tables are created in the phase that first needs them (column **Ph**).

## Conventions
- PK `id uuid` everywhere (client-generated for offline-created rows, ADR-007).
- `created_at`, `updated_at timestamptz` (UTC) on every table unless noted; `deleted_at` on soft-deletable tables (members, departments, meetings, events, households, forms).
- **Never hard-deleted:** `service_attendance`, `meeting_attendance`, `collections`, `audit_logs`.
- Money `bigint` cents (KES). Phones `text` E.164. Enums as Postgres `text` + `CHECK` (easy to extend via migration).
- Computed, never stored: member **category** (ADR-009), **visit_count**, attendance %, "present that Sunday" (ADR-013).

## ERD

```mermaid
erDiagram
  church_settings ||--o{ services : "service_times"
  users }o--o| members : "is (optional)"
  users ||--o{ user_roles : has
  roles ||--o{ user_roles : grants
  roles ||--o{ role_permissions : has
  permissions ||--o{ role_permissions : in
  user_roles ||--o{ user_role_departments : "scoped to"
  departments ||--o{ user_role_departments : ""
  users ||--o{ auth_sessions : has

  households ||--o{ household_members : ""
  members ||--o| household_members : ""
  members ||--o{ members : "invited_by / guardian"
  departments ||--o{ departments : "parent_id"
  departments ||--o{ department_members : ""
  members ||--o{ department_members : ""
  departments ||--o{ department_leaders : ""
  members ||--o{ department_leaders : ""
  members ||--o{ pastoral_notes : ""

  services ||--o{ service_attendance : ""
  members ||--o{ service_attendance : ""
  departments ||--o{ meeting_schedules : ""
  meeting_schedules ||--o{ meetings : generates
  meetings ||--o{ meeting_attendance : ""
  members ||--o{ meeting_attendance : ""

  members ||--o{ followups : ""
  followups ||--o{ followup_logs : ""

  services ||--o{ collections : ""
  members ||--o{ collections : "named tithe"

  import_batches ||--o{ import_rows : ""
  import_batches ||--o{ import_pages : ""
  import_rows }o--o| members : "resulting"

  message_templates ||--o{ messages : ""
  messages ||--o{ message_recipients : ""
  members ||--o{ message_recipients : ""

  events }o--o| departments : ""
  forms ||--o{ form_fields : ""
  forms ||--o{ form_responses : ""
  form_responses ||--o{ form_answers : ""
  form_responses }o--o| members : matched

  users ||--o{ notifications : ""
  users ||--o{ audit_logs : actor
  members ||--o{ deletion_requests : ""
```

## Tables

### Settings & platform
| Table | Ph | Columns / notes |
|---|---|---|
| `church_settings` | 1 | Singleton (`id = 1`, CHECK). name, branch, logo_url, location, timezone (`Africa/Nairobi`), sms_sender_id (kept for Africa's Talking, unused, R-40), sms_rate_cents (bundle rate, default 0), sms_phone_number, `service_times jsonb` ([{weekday, time, title}]), `rules jsonb` (thresholds — see PRD §6), `auto_messages jsonb` (toggles incl. child_birthday_sms), `alert_recipients jsonb` (ADR-023), `retention jsonb` (ADR-024), import limits, `go_live_date` (ADR-052; absence rules count Sundays from here, or earlier ones with backfilled data). |
| `audit_logs` | 1 | actor_id → users (nullable for system/cron), action, entity, entity_id, before jsonb, after jsonb, ip, request_id, at. Index (entity, entity_id), (actor_id, at). Append-only. |
| `notifications` | 1 | user_id, kind, title, body, link, read_at. Index (user_id, read_at). |
| `jobs` | 4 | kind, `dedupe_key UNIQUE`, run_at, status (pending/running/done/failed), attempts (max 3, backoff), last_error, payload jsonb, locked_at, finished_at. Claimed with `FOR UPDATE SKIP LOCKED`; running jobs older than 10 minutes are retried. Index (status, run_at). |

### Identity & permissions
| Table | Ph | Columns / notes |
|---|---|---|
| `users` | 1 | member_id → members (**unique**; required for every user except super admin, ADR-020), email (unique, nullable, stored lower-case), phone (unique, nullable, E.164), CHECK one of email/phone present, password_hash (argon2id), is_active, last_login_at, must_change_password. |
| `auth_sessions` | 1 | user_id, token_hash (SHA-256, unique), family_id, expires_at, rotated_at, revoked_at, user_agent, ip. Rotation + reuse detection (ADR-005, ADR-027). |
| `roles` | 1 | name (unique), description, is_system (seeded; cannot be deleted, can be edited), system_key (unique: bishop, secretary, department_leader, assistant_department_leader, gate_usher, treasurer, super_admin). |
| `permissions` | 1 | **key (PK)**, e.g. `members.view`; group (for the role editor), description, is_sensitive (`finance.*`, `pastoral_notes.*`, `members.approve_deletion`). Synced from code by `flask sync-permissions`, which also keeps `finance.grant` / `pastoral_notes.grant` on the Bishop role only (ADR-030). |
| `role_permissions` | 1 | role_id, permission_key. PK (role_id, permission_key). |
| `user_roles` | 1 | user_id, role_id, scope (church/departments), granted_by, `derived_from_leadership bool`, department_leader_id (unique, ON DELETE CASCADE — removing the leader removes the derived scope) (ADR-010). |
| `user_role_departments` | 1 | user_role_id, department_id. Scope includes descendants. |
| `bishop_handovers` | 2 | from_user_id, to_user_id, status (pending/confirmed/completed/rejected/cancelled), note, decided_by, decided_at, previous_role_id, completed_at. At most one open (pending/confirmed) handover (unique partial index). ADR-031. |

### People
| Table | Ph | Columns / notes |
|---|---|---|
| `members` | 1 | *(table in Phase 1, ADR-028; endpoints in Phase 2)* full_name, `name_normalised` (lower, unaccented, collapsed spaces — for dedupe/search), phone (nullable), location, gender (male/female), age_group (adult/child), birth_year, date_of_birth, status (visitor/member/inactive), first_visit_date, invited_by_member_id, became_member_at, membership_approved_by (users), guardian_member_id (children), consent_status (pending/given/withdrawn), consent_given_at, consent_method (form/verbal/paper/app), consent_recorded_by (ADR-021), `sms_opt_out bool`, source (manual/sheet/image/form/gate/seed/meeting), import_batch_id, created_by, is_placeholder (unused since ADR-032), anonymised_at, timestamps, deleted_at. Indexes: name_normalised (btree + trigram GIN, `pg_trgm`), phone, (status). Dedupe key: name_normalised + phone. |
| `households` | 2 | name, timestamps, deleted_at. Soft delete removes its `household_members` rows. |
| `household_members` | 2 | household_id, member_id (unique — one household per member), relationship (parent/child/spouse/other; model attribute `relation`). *(Replaces brief's `members.household_id` so the relationship label has a home.)* |
| `departments` | 1 | name, parent_id (tree), description, active, timestamps, deleted_at. Unique (parent_id, name) with NULLS NOT DISTINCT. Table in Phase 1 (ADR-028); endpoints in Phase 2. |
| `department_members` | 2 | member_id, department_id, role_in_department, joined_at, left_at. Unique active membership (member_id, department_id) where left_at is null. Leaving sets `left_at` (history kept). |
| `department_leaders` | 1 | department_id, member_id, kind (leader/assistant); unique (department_id, member_id). **Source of truth** for leader scope (ADR-010). The user is found through `users.member_id` (ADR-028). |
| `pastoral_notes` | 2 | member_id, body, author_id, timestamps. Gated by `pastoral_notes.*`; reads audited; only the author edits; deleted on anonymisation. |
| `deletion_requests` | 2 | member_id, requested_by, reason (cleared on completion), status (pending/rejected/completed), decided_by (holder of `members.approve_deletion`), decided_at, decision_note. One pending request per member (partial unique index). Approval anonymises the member **in place** (ADR-032). |

### Sunday services
| Table | Ph | Columns / notes |
|---|---|---|
| `services` | 4 | date (Nairobi local), start_time, title, status (open/closed), created_by, closed_by, closed_at, is_adhoc. Unique (date, start_time). |
| `service_absence_reasons` | 10b | id, service_id, member_id, reason (sick/travel/work/family/no_reason/other), note (required for other), recorded_by, recorded_at. **Unique (service_id, member_id)**: a later reason replaces it, audited (ADR-053). Index (member_id). |
| `service_attendance` | 4 | id (client UUID), service_id, member_id, checked_in_at, checked_in_by, method (gate/early_arrival_by_leader/backfill, ADR-052), synced_at, voided_at, voided_by, void_reason (ADR-022; never deleted). **Unique (service_id, member_id) where voided_at is null**. Index (member_id, checked_in_at). |

### Department meetings
| Table | Ph | Columns / notes |
|---|---|---|
| `meeting_schedules` | 5 | department_id, title, type, weekday (0 = Monday), time (Nairobi), venue, active, created_by, deleted_at. |
| `meetings` | 5 | department_id, schedule_id, title, type (practice/fellowship/meeting/prayer/other), starts_at, venue, status (open/locked; stamped by a job, the lock itself is computed, ADR-038), created_by, locked_at, timestamps, deleted_at. Unique (schedule_id, starts_at); a retired meeting is detached from its schedule. Index (department_id, starts_at). |
| `meeting_guests` | 10a | id (client UUID), meeting_id, full_name, note, added_by, added_at (phone time, clamped), removed_at + removed_by (both or neither), converted_member_id, timestamps. Outside guests (R-49, ADR-050): never members, never counted, never deleted. Index (meeting_id). |
| `meeting_attendance` | 5 | id (client UUID), meeting_id, member_id, status (present/late/absent), absence_reason (sick/travel/work/family/no_reason/other), note, is_guest, marked_by, marked_at, synced_at (never deleted, ADR-022). **Unique (meeting_id, member_id)**: upserted, the later `marked_at` wins (ADR-039). CHECK absence_reason present exactly when absent; CHECK a note when the reason is `other`. Index (member_id). |

### Follow-up
| Table | Ph | Columns / notes |
|---|---|---|
| `followups` | 7 ✅ | kind (visitor_not_returned/member_absent_sundays/dept_meetings_missed/membership_suggestion), member_id, department_id (meetings only), anchor_date (last seen), **dedupe_key unique** (kind:member:department:anchor, open or closed: ADR-044), status (open/closed), detail jsonb (missed, last_seen, visits, reasons), opened_at, closed_at, closed_reason (auto_returned/logged/dismissed/confirmed), closed_by, notified_at. Who sees it comes from scope, not an assignee column. |
| `followup_logs` | 7 ✅ | followup_id, method (call/sms/visit/whatsapp), outcome (reached/no_answer/will_come/moved_away/other), note, by_user, at. Append-only; notes cleared on anonymisation. |

### Finance
| Table | Ph | Columns / notes |
|---|---|---|
| `collections` | 9 | date (Nairobi), service_id, type (tithe/offering/thanksgiving/building_fund/special_seed), amount_cents (> 0), method (cash/mpesa), mpesa_ref (required for M-Pesa, none for cash; unique when present), member_id (named gifts), note, counted_by, verified_by (the **named** verifier, R-43), verified_at, status (pending_verification/verified/rejected), reject_reason, rejected_by, rejected_at, timestamps. **CHECK counted_by ≠ verified_by**; CHECKs tie verified_at/rejected fields to the status. Indexes (date), (member_id), (status). Never deleted; every change audited (ADR-048). |

### Imports
| Table | Ph | Columns / notes |
|---|---|---|
| `import_batches` | 3 | source (sheet/image), status (reading/review/completed/undone/failed/cancelled), filename, uploaded_by, `options jsonb` (status, department_id), `grid jsonb` + header_row + `mapping jsonb` (sheets; grid cleared at commit), `notes jsonb`, `counts jsonb`, committed_at/by, undone_at/by, timestamps. Undo window = committed_at + 24 h (ADR-033). |
| `import_pages` | 3 | batch_id, page_no (unique per batch), status (pending/done/failed), error, original_key / image_key (≤ 1600 px) / thumb_key (≤ 480 px) in private storage, sha256, headings, attempts (≤ 3), read_at, model, input/output tokens. Per-day limit counts `read_at` in the Nairobi day. |
| `import_rows` | 3 | batch_id, page_id, row_no, `raw jsonb` (cleared at commit), full_name, phone_raw, phone (E.164), location, gender + gender_raw, age_group, birth_year, section_heading, notes, confidence + field_confidence, `guessed text[]` + confirmed, duplicate_member_id / duplicate_row_no, decision (import/skip/merge), resulting_member_id, merged_fields (with previous values, for undo). Personal fields cleared when the member is anonymised (ADR-032). |

`members.import_batch_id` → `import_batches` (SET NULL).

### Messaging
| Table | Ph | Columns / notes |
|---|---|---|
| `message_templates` | 8 | name, body (variables `{first_name}`, `{church}`, `{event}`, `{date}`, `{time}`, `{child_name}`), kind (custom / welcome / birthday / child_birthday / event_reminder / we_missed_you: the text automatic messages use), created_by, timestamps, deleted_at. |
| `messages` | 8 | channel (sms), title, audience jsonb, body, template_id, status (scheduled/sending/done/cancelled), scheduled_for, started_at, finished_at, source (manual / `auto:kind`), `auto_key UNIQUE` (each automatic message once), event_id, resend_of, rate_cents, created_by, timestamps. Index (status, scheduled_for). |
| `message_recipients` | 8 | **id = the gateway message id** (ADR-047), message_id, member_id, phone and text (blanked on anonymisation), units, cost_cents, status (queued/submitted/sent/delivered/failed/skipped/cancelled; forward only), skip_reason, failure_reason, attempts, submitted/sent/delivered/failed_at, updated_at. `UNIQUE (message_id, member_id)`. Never deleted. `skip_reason` adds `left_out` (unticked by the sender, ADR-054). |
| `sms_gateway_state` | 8 | Singleton: provider, device id/name, phone_number, last_seen_at, checked_at, last_error, stale, alerted_at (one "phone quiet" alert per outage). |

### Events & forms
| Table | Ph | Columns / notes |
|---|---|---|
| `events` | 6 | title, department_id (null = whole church, RESTRICT), starts_at, ends_at (CHECK after start), venue, description, reminder_status (none/scheduled/sent), reminder_scheduled_for (CHECK set unless none), reminder_requested_by, reminder_sent_at, created_by, timestamps, deleted_at. Indexes (starts_at), (department_id). reminder_message_id (Phase 8). |
| `forms` | 10 | title, description, kind (general/contact_update), public_slug (unique), closes_on (Nairobi date; open until the end of it), closed_at (Close now), created_by, timestamps, deleted_at. |
| `form_fields` | 10 | form_id, label, type (short_text/phone/choice/date/number/rating), options jsonb, required, position, maps_to (full_name/phone/location/gender/birth_year/date_of_birth/department/consent), system (the consent question), removed_at (answered questions are removed, not deleted). Partial unique index (form_id, maps_to) on live linked questions. |
| `form_responses` | 10 | form_id, submitted_at, phone (E.164), matched_member_id, match_status (matched/several/none), review_status (pending/approved/rejected/converted/reviewed), reviewed_by, reviewed_at, review_note, applied jsonb (what approval changed), ip_hash (salted). Indexes (form_id, submitted_at), (matched_member_id), (phone). Anonymisation unlinks and clears them (ADR-032). |
| `form_answers` | 10 | response_id (cascade), field_id, value (text). Unique (response_id, field_id). Deleted when the member is anonymised. |

## Rules expressed in the database
| Rule | Enforcement |
|---|---|
| One check-in per member per service | partial unique index on `service_attendance` where not voided |
| One mark per member per meeting | unique index on `meeting_attendance` |
| Counter ≠ verifier | CHECK on `collections` + service check |
| No duplicate sends | `UNIQUE (message_id, member_id)`; the recipient id is the gateway message id, which the gateway refuses twice (ADR-047) |
| No duplicate follow-ups | unique `followups.dedupe_key` per absence (ADR-044) |
| Idempotent jobs | unique `jobs.dedupe_key` |

## Query helpers (shared, tested)
- `sunday_presence` — view: (member_id, sunday_date) distinct over non-voided `service_attendance` joined to `services` (ADR-013).
- `member_category(gender, age_group)` — SQL CASE used in filters and reports (ADR-009).
- `department_subtree(department_id)` — recursive CTE used by scoping.
