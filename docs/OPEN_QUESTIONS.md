# Open Questions

Each question has an **assumption** we build on until answered, and the **phase** where the answer is needed. Resolved questions move to the bottom with a link to their ADR.

## Open

| # | Question | Working assumption | Needed by |
|---|---|---|---|
| Q-01 | Which GitHub repo/remote should this push to? | Local git only; CI verified locally until a remote exists. | Phase 0 exit (CI green) |
| Q-02 | Which domain will be bought, and who manages DNS? | Netlify proxy mode for demos until then (ADR-005). | Phase 11 (ideally Phase 1 for staging) |
| Q-03 | There is no "Pastor" role. Who receives "notify pastor/secretary" follow-ups and the Monday digest? | Users holding `followups.manage` at **church scope** (Bishop + Secretary by default). | Phase 7 |
| Q-04 | Must every leader/assistant user be linked to a member record? (Needed for "My attendance".) | Yes — creating a leader login requires a member. | Phase 1–2 |
| Q-05 | Ushers hold `visitors.manage` "quick-add only", but that permission also opens the full Visitors screen (follow-up status, phones). Add a narrower `visitors.quick_add` permission for ushers? | Yes: seed `visitors.quick_add` for ushers; `visitors.manage` stays with Secretary/Bishop. | Phase 4 |
| Q-06 | Consent for members imported from paper/sheets: how is it recorded? | `consent_method = "paper"`, `consent_given_at` = import date, only if the reviewer ticks "consent collected on paper"; otherwise left empty and shown as "consent missing". | Phase 3 |
| Q-07 | Bishop approval of deletion requests needs a permission. Add `members.approve_deletion` (sensitive, seeded to Bishop only)? | Yes, rather than hard-coding the Bishop role name (roles are data). | Phase 2 |
| Q-08 | Secretary's `pastoral_notes.view` is "configurable". Seed it on or off? (Under ADR-011 only a holder can grant it later.) | Seeded **on** at install. | Phase 1 |
| Q-09 | Two-person finance rule needs ≥ 2 people with finance permissions, but only the Bishop has them by default. Add a seeded "Treasurer / Counter" role (`finance.record`, `finance.verify`, `finance.view_totals`)? | Seed a "Finance Counter" role with no users; Bishop grants it. | Phase 9 |
| Q-10 | Data-subject export (a member's own data): who may run it, and does it include giving and pastoral notes? | Bishop only (`members.approve_deletion` holders); includes everything held about the person; audited. | Phase 2 |
| Q-11 | Birthday SMS for children: send to the guardian's phone, or skip? | Skip children; adults with full DOB only. | Phase 8 |
| Q-12 | Africa's Talking: who owns the account, and has an alphanumeric sender ID been applied for? (Approval can take weeks.) What SMS rate should the cost estimate use? | Sandbox until then; rate KES 0.80/unit placeholder in settings. | Phase 8 |
| Q-13 | Gate "undo" after the check-in has synced: allowed? | Allowed while the service is open, by the same usher; audited; row kept with `undone_at`. | Phase 4 |
| Q-14 | Retention for audit logs and SMS history? | Keep indefinitely; revisit in Phase 11. | Phase 11 |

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
