# Open Questions

Each question has an **assumption** we build on until answered, and the **phase** where the answer is needed. Resolved questions move to the bottom with a link to their ADR.

## Open

| # | Question | Working assumption | Needed by |
|---|---|---|---|
| Q-50a | R-50 C says reasons can be added by the "pastor/secretary". There is no Pastor role. | The Bishop and Secretary (church-scope `followups.manage`); a future Pastor role gets it by permission. | Phase 10b |
| Q-50b | Should a backfilled check-in trigger anything (welcome SMS, "returned" notices, membership suggestion)? | It counts as a visit and can close open follow-ups, but sends no SMS and creates no notification by itself. | Phase 10b |
| Q-50c | Should the church and department attendance rates also start from each person's first visit, like the individual %? | No: only the individual % changes (ADR-051); church and department rates stay as in ADR-041. | Phase 10b |
| Q-02 | Which domain will be bought, and who manages DNS? | Netlify proxy mode for demos until then (ADR-005). | Phase 11 (ideally earlier for staging) |
| Q-16 | **For the Bishop:** retention defaults (ADR-024). Also, "finance 7 years": is that a minimum keep (records never deleted, as the brief says) or the point after which named-tithe links to a member are anonymised (amounts kept)? | Minimum keep: finance is never deleted; after 7 years, member links on collections are anonymised. | Phase 11 |

## Resolved

| # | Question | Answer | Record |
|---|---|---|---|
| R-01 | Git setup | `git init` locally; remote to follow (Q-01). | — |
| R-02 | Neon or Supabase | Supabase for Postgres + Storage. | ADR-004 |
| R-03 | Cross-site cookies | Shared domain, host-only path-limited refresh cookie, in-memory access token, CSRF header + Origin, proxy mode until domain, fallback. | ADR-005 |
| R-04 | Multiple services per Sunday | Present that Sunday = any service; church totals count unique people; per-service shown separately. | ADR-013 |
| R-05 | Self-granting sensitive permissions | Never; only holders can grant; audited + Bishop notified; Bishop seeded; CLI recovery. | ADR-011 |
| R-06 | Gate usher data | 403 on `/members`; gate search returns 7 fields; offline cache same fields. | ADR-012 |
| R-07 | Leader source of truth | `department_leaders`; scope derived in same transaction. | ADR-010 |
| R-08 | Delete-on-request | Anonymise with Bishop approval; keep attendance/finance on "Removed member" placeholder. | ADR-014 |
| R-09 | AI eval set | 10–15 synthetic registers (git) + 2–3 consented real photos (private storage only). | ADR-017 |
| R-10 | v1 vs v2 mockups | v2 wins; v0 theme wins for style; Department Register header shows the meeting. | ADR-015 |
| R-11 | Q-01 GitHub remote | `git@github.com:RoyCheru/Church-system.git` (private). | — |
| R-12 | Q-04 Users linked to members | Required for all users except super admin. | ADR-020 |
| R-13 | Q-08 Secretary pastoral notes | Off at install; Bishop may grant. | ADR-019 |
| R-14 | Q-05 Usher quick-add | `visitors.quick_add` for Gate Usher. | ADR-019 |
| R-15 | Q-07 Deletion approval | `members.approve_deletion`, Bishop only, sensitive. | ADR-019 |
| R-16 | Q-09 Finance counters | "Treasurer / Finance Counter" role (record + verify), no users; Bishop is also eligible. | ADR-019 |
| R-17 | Q-03 "Pastor" | Church-scope `followups.manage` holders; recipients configurable per alert type. | ADR-023 |
| R-18 | Q-06 Consent for imports | `consent_status = pending`; captured via form or verbally; opt-out line on all SMS; dashboard pending count. Final messaging rule → Q-15. | ADR-021 |
| R-19 | Q-10 Data export | `members.export_data` (Bishop, Secretary), audited; also for data-access requests. | ADR-019 |
| R-20 | Q-11 Child birthday SMS | To the guardian's phone, addressed to the parent; needs guardian + full DOB; toggle default off. | ADR-025 |
| R-21 | Q-12 Africa's Talking | Owner creates the account and sender ID; sandbox + mock until then; sender ID from settings. | — |
| R-22 | Q-13 Undo check-in | Void, never delete; open: original usher or `attendance.gate`; closed: Secretary/Bishop + reason, audited. | ADR-022 |
| R-23 | Q-14 Retention | Configurable defaults; to confirm with the Bishop (Q-16). | ADR-024 |
| R-24 | Q-18 Who grants finance | Bishop only, via `finance.grant`; same for `pastoral_notes.grant`; self-grant blocked. | ADR-030 |
| R-25 | Q-19 New Bishop | In-app handover confirmed by a Super Admin; emergency CLI with a letter reference; always at least one active Bishop. | ADR-031 |
| R-26 | Q-20 Anonymise in place | Approved: the member row itself becomes "Removed member". | ADR-032 |
| R-27 | Q-17 Voiding after close | Accepted with Phase 4: `attendance.gate` + `members.edit` at church scope (Secretary, Bishop by default), reason required; no new key. | ADR-022 |
| R-28 | Q-21 Sub-teams on a register | Accepted with Phase 5: a department's register lists the department and all its sub-teams, plus anyone already marked. | ADR-038 |
| R-29 | Q-22 Guest search for meetings | Accepted with Phase 5: church-wide search by name showing name, category, location and status only (no phone); new people are added at the gate or on the Members page. | ADR-040 |
| R-30 | Needs follow-up before Phase 7 | Decided 2026-12-08: a live list from attendance (members absent N Sundays in a row, visitors not returned for N Sundays) using the settings; Phase 7 replaces it with `followups`. | Phase 6 plan |
| R-31 | Finance card before Phase 9 | Decided 2026-12-08: shown empty to `finance.view_totals` holders until collections exist. | Phase 6 plan |
| R-32 | Event reminders before Phase 8 | Decided 2026-12-08: recorded as scheduled with audience and time; Phase 8 sends them. | Phase 6 plan |
| R-33 | Who adds events | Decided 2026-12-08: Secretary and Bishop church-wide; department leaders and assistants for their own departments (`events.manage`, scoped). | ADR-043 |
| R-34 | Q-23 Attendance rate counts members only | Accepted with Phase 6: members present ÷ members, averaged over the month's Sundays; visitors count in headcounts, not the rate. | ADR-041 |
| R-35 | Digest and welcome SMS before Phase 8 | Decided 2026-12-08: Monday digest in-app now; SMS digest and welcome SMS with messaging in Phase 8. | Phase 7 plan |
| R-36 | Meetings missed: which absences count | Decided 2026-12-08: every Absent mark, whatever the reason; the leader can dismiss. | Phase 7 plan |
| R-37 | What logging a follow-up does | Decided 2026-12-08: closes it ("Followed up") unless "Keep open"; it also closes when the person returns. | ADR-044 |
| R-38 | Meetings and the inactive rule | Decided 2026-12-08: Present/Late at a department meeting counts as attendance, like a Sunday. | ADR-045 |
| R-39 | Q-24 Who changes the automatic rules | Decided 2026-12-09: the Bishop too. New permission `settings.rules` (Bishop by default; migration 0009 adds it to existing Bishop roles) covers rules, automatic-message switches and alert recipients only; the rest of settings stays `settings.manage`. | ADR-023 |
| R-40 | SMS provider | Decided 2026-12-09: SMS Gateway for Android (cloud mode) for now; Africa's Talking deferred (needs payment), kept as a stub behind the same interface. Messages come from the church phone's number. | ADR-046 |
| R-41 | Pacing bulk SMS | Decided 2026-12-09: the phone paces (delay 3-5 s, hourly limit); the server hands over in batches per cron tick, resumable and idempotent. | ADR-047 |
| R-42 | Q-15 SMS to members with pending consent | Decided 2026-12-09: yes, every SMS with the opt-out line; withdrawn or opted-out never. | ADR-021 |
| R-43 | Who verifies a collection | Decided 2026-12-09: the counter names the verifier; only they confirm or reject and are notified; the counter may re-assign while pending. | ADR-048 |
| R-44 | Correcting collections | Decided 2026-12-09: the counter edits while pending (still needs verifying); verified is locked; the Bishop rejects with a reason and a corrected entry is recorded. Never deleted. | ADR-048 |
| R-45 | What the Treasurer sees | Decided 2026-12-09: record form and entries with amounts, no monthly totals; named-tithe names only with `finance.view_individual` (or as that entry's counter/verifier). | ADR-048 |
| R-46 | Department interest on forms | Decided 2026-12-09: approval doesn't add anyone; the department's leaders are notified and decide. | ADR-049 |
| R-47 | Approving contact updates | Decided 2026-12-09: per change (old → new), all ticked by default; untick and approve the rest. | ADR-049 |
| R-48 | SMS consent on contact forms | Decided 2026-12-09: a built-in, non-removable Yes/No question; Yes records consent (method form), No opts out, on approval. | ADR-021, ADR-049 |
| R-49 | Outside guests at meetings (amends R-29) | Decided 2026-12-10: a register can record someone who is not in the records and needn't be (e.g. a visiting bishop): **name + optional note**, no phone. **Shown, not counted**: "14 of 17 present · 2 outside guests"; the department's percentage is unchanged. Kept **out of Members**, birthday SMS and follow-ups; someone with permission can later turn one into a visitor. Built in Phase 10a with a clear "nobody found" message in guest search. | ADR-040, ADR-050 |
| R-51 | Review recipients (owner, 2026-12-10) | Before sending, review the audience and untick people; this message only; build now as Phase 10c. | ADR-054 |
| R-50 | Attendance refinements (owner, 2026-12-10) | **A** individual % "X of Y Sundays (Z%)", month by default, from first visit/join date, 6-month trend. **B** backfill (`attendance.backfill`, Bishop + Secretary, current + previous month; per member and per Sunday; paper-register photo pre-fill; `method = backfill`; `go_live_date` limits absence rules). **C** "Absent last Sunday" card and Absent tab, filters, reasons in `service_absence_reasons`, leaders scoped. Built in Phase 10b. | ADR-051, ADR-052, ADR-053 |
