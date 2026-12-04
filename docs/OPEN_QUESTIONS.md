# Open Questions

Each question has an **assumption** we build on until answered, and the **phase** where the answer is needed. Resolved questions move to the bottom with a link to their ADR.

## Open

| # | Question | Working assumption | Needed by |
|---|---|---|---|
| Q-02 | Which domain will be bought, and who manages DNS? | Netlify proxy mode for demos until then (ADR-005). | Phase 11 (ideally earlier for staging) |
| Q-15 | **For the Bishop:** may members whose consent is still `pending` receive SMS (each with an opt-out line), or only after consent is `given`? | They may receive SMS with the opt-out line; `withdrawn` or `sms_opt_out` are never messaged. | Phase 8 |
| Q-16 | **For the Bishop:** retention defaults (ADR-024). Also, "finance 7 years": is that a minimum keep (records never deleted, as the brief says) or the point after which named-tithe links to a member are anonymised (amounts kept)? | Minimum keep: finance is never deleted; after 7 years, member links on collections are anonymised. | Phase 11 |
| Q-17 | Voiding after the register is closed is limited to "Secretary/Bishop". To keep roles as data, the plan authorises it as `attendance.gate` + `members.edit` at church scope, which is held by exactly those roles by default. OK, or should it be a dedicated permission? | Use the permission combination; no new key. | Phase 4 |
| Q-18 | Taken literally, the holder rule lets a Treasurer (record + verify) give the Treasurer role to someone else, without the Bishop. Is that OK, or should only the Bishop be able to grant finance permissions? | Allowed (literal rule). It is audited and the Bishop is notified each time. Restricting it would need a new rule, e.g. "only Bishop-role holders grant finance". | Phase 9 |
| Q-19 | With the default seeds, nobody holds both `roles.manage` and the finance permissions, so the Bishop *role* can only be given through the server command (`flask create-user --role bishop`). Is that the process you want for a new Bishop? | Yes: a new Bishop is a rare, deliberate event handled by the developer on the server. | Phase 11 |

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
