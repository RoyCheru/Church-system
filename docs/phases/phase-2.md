# Phase 2: Members, households, departments

Status: awaiting owner review · Started 2026-12-05 · Built 2026-12-05

## Goal
The Secretary can manage every member, household and department. Department leaders see only the members of their own departments, including sub-teams. The member profile's *Details* tab matches the v2 mockup. Pastoral notes, consent, data export and delete-on-request work, with every rule enforced on the server.

Part A also delivers the owner's answers to Q-18 and Q-19, which change Phase 1 rules.

## Part A: Grant rules and Bishop handover (Q-18, Q-19)

### A1. Grant permissions (ADR-030)
- Two new sensitive permissions, held by the Bishop only:
  - `finance.grant`
  - `pastoral_notes.grant`
- Adding or removing a `finance.*` permission (on a role, or by assigning or removing a role that contains one) needs `finance.grant` at church scope. The same rule applies to `pastoral_notes.*` with `pastoral_notes.grant`. Holding `finance.record` or `finance.verify` no longer lets anyone grant them.
- `members.approve_deletion` keeps the Phase 1 rule (only a holder can grant it), because the owner gave it no grant key.
- **The grant keys are reserved.** They can't be toggled in the role editor. `sync-permissions` keeps them on the Bishop role and removes them from every other role, so "Bishop only" holds even on an existing database.
- Self-grant stays blocked for everyone.

### A2. Bishop handover (ADR-031)
**In-app handover**
- New table `bishop_handovers`.
- Status flow: `pending` → `confirmed` → `completed`. A handover can also end as `rejected` or `cancelled`.
- Only one handover can be open at a time.
- Steps:
  1. The current Bishop starts a handover to a chosen member. The member must already have an active login, and can't be the Bishop.
  2. Super Admins are notified.
  3. A Super Admin confirms or rejects it. That Super Admin must not be the outgoing or incoming Bishop.
  4. Confirming moves the Bishop role in one transaction.
  5. The new Bishop then chooses the previous Bishop's new role: any church-wide role except Bishop and Super Admin, or "no role". That step completes the handover.
- The Bishop can cancel a handover while it is still pending.
- Every step is audited and notifies the people involved.

**Emergency path**
- Command: `flask emergency-bishop --to <user> --reference <letter ref> --by <super admin>`.
- It prompts for the Super Admin's password.
- The reference is stored on the audit entry.
- It removes the Bishop role from the current holder(s) and notifies every user with church-wide scope.

**Invariant: there is always at least one active Bishop**
- The server blocks:
  - removing the Bishop role from the last active holder;
  - deactivating the last active Bishop;
  - giving out or removing the Bishop role through `/users/{id}/roles`. Only the handover or the CLI can do that.
- `create-user --role bishop` refuses to run when an active Bishop already exists.

## Part B: Members, households, departments

### API
1. **Migration `0003_people`:**
   - New tables: `households`, `household_members`, `department_members`, `pastoral_notes`, `deletion_requests`, `bishop_handovers`.
   - `pg_trgm` with a trigram index on `members.name_normalised`.
2. **Scoping helpers** (`app/people/scope.py`):
   - `visible_members(user, perm)`. Church scope sees everyone. Department scope sees members with an active membership in, or a leadership of, a department in scope (the scope already includes sub-teams).
   - `member_in_scope(user, perm, member)`.
   - Contacts (`phone`) are returned only with `members.view_contacts` for that member.
   - Members outside your scope return **404**, so their existence isn't revealed.
3. **Members:**
   - Endpoints:
     - `GET /members`: search by name, location, or phone (phone search only with contacts permission), filters, pagination. Returns `counts` for the header: people, men, women, children.
     - `POST /members`
     - `GET /members/{id}`: Details payload with departments, household, guardian/children, invited-by and invited, plus `can_*` flags.
     - `PATCH /members/{id}`
     - `DELETE /members/{id}`: soft delete. Blocked for an active login or a leader.
     - `GET /members/duplicates`
     - `POST /members/{id}/confirm-membership`
     - `POST /members/{id}/consent`
   - Category stays computed (ADR-009).
   - Saving a possible duplicate (same normalised name, or same phone) returns 409 `duplicate_member` unless `confirm_duplicate: true` is sent.
   - Changing a visitor to `member` needs `members.approve_membership`.
   - Department changes in the member form are checked per department.
4. **Pastoral notes:**
   - `GET /members/{id}/pastoral-notes` needs `pastoral_notes.view`. Every read is audited.
   - `POST /members/{id}/pastoral-notes` needs `pastoral_notes.edit`.
   - `PATCH /members/{id}/pastoral-notes/{note}` needs `pastoral_notes.edit`, and only the author can edit.
   - All of these are scoped to the member.
5. **Data access:** `GET /members/{id}/export` needs `members.export_data`. It returns a JSON file of everything held about the person, is audited, and includes pastoral notes only if the exporter can read them. **The whole-church Excel export (`/exports/all-data.xlsx`) is planned for Phase 11.**
6. **Deletion on request** (ADR-014, ADR-032):
   - `POST /members/{id}/deletion-requests` (`members.edit`) creates the request, allowing one pending request per member, and notifies the approvers.
   - `GET /deletion-requests`
   - `POST /deletion-requests/{id}/approve` or `/reject` (`members.approve_deletion`).
   - Approving anonymises the member in one transaction.
   - Audit entries for members never contain personal values; they list field names only.
7. **Households** (`households.manage`, church scope): list, create, rename, and soft delete. Add or remove members with a relationship (parent, child, spouse, other). A member belongs to at most one household.
8. **Departments:**
   - `GET /departments`: a tree, scoped. A sub-team leader sees only their sub-team. A parent leader sees the roll-up and every sub-team.
   - `GET /departments/{id}`
   - Create, rename, move, and soft delete (`departments.manage`, checked against the parent's scope). Moves can't create cycles. Delete is blocked while live sub-teams exist; deleting removes leaders and ends memberships.
   - `GET/POST/DELETE /departments/{id}/members`
   - `GET/POST/DELETE /departments/{id}/leaders`: uses the Phase 1 leadership service, so derived scope changes in the same transaction.
9. **Seed:** department memberships for every demo member, two households, one pastoral note and one invited visitor, so every screen has data.

### Web
10. **Members list** (v2 mockup):
    - Header: "N people · men · women · children".
    - Search box.
    - Chips: All, Men, Women, Children, Visitors, Inactive.
    - Department and location filters.
    - Member cards: avatar, category badge, phone and location, departments.
    - "Load more" pagination, a loading skeleton and an empty state.
    - An add button (FAB) with *Add member*. *Scan paper register* and *Import Excel / CSV* are shown as "Coming in Phase 3".
11. **Add/edit member form:**
    - Fields: Full name, Phone, Location, Gender, Adult/Child, year or date of birth, Status, Departments, Guardian (children), Invited by.
    - The category badge updates live.
    - A duplicate warning with "Save anyway".
12. **Member profile** (v2 mockup):
    - Header: avatar, badges, "Member since".
    - Quick actions: Call / SMS / WhatsApp (device links).
    - Tabs: Details, Attendance (Phase 6) and Giving (Phase 9, visible only with `finance.view_individual`).
    - Details tab cards:
      - Contact & personal.
      - Departments.
      - Family & connections, with household management.
      - Pastoral notes (gated), with add and edit.
      - Data & privacy: consent, export, request deletion, and approve/reject for the Bishop.
    - A "Confirm as member" action for visitors.
13. **Departments:**
    - The tree page (v2 mockup) shows expandable sub-teams, "+ Add sub-team" and a header "+".
    - A department detail page lists leaders, members and sub-teams, with add/remove and edit/delete actions.
    - Attendance bars and "Register" buttons arrive in Phases 5–6.
14. **Settings:**
    - Bishop handover card: start, see status, cancel. The Super Admin confirms or rejects, and the new Bishop places the previous Bishop.
    - Deletion requests card for approvers.
    - The role editor shows the reserved grant keys as locked.
15. **Shared `MemberPicker`:** a search-as-you-type selector used for leaders, department members, households, guardian and invited-by.

### Tests
16. **pytest:**
    - Exit criterion, tested from both sides: a leader lists and views only their departments' members, including sub-teams, and gets 404 on any other member. A sub-team leader can't see the parent department.
    - Secretary manages everything. The usher gets 403.
    - Contacts are hidden without `members.view_contacts`.
    - Search, filters and counts.
    - Duplicate detection.
    - Confirming membership.
    - Consent.
    - Pastoral notes: gating, read audit, author-only edits.
    - Export: audited; notes only for those who can read them.
    - Deletion: anonymisation clears the right fields and keeps history rows. Approver rules.
    - Households.
    - Departments: tree scoping, cycles, delete rules, leaders updating derived scope.
    - Q-18 grant rules.
    - Handover: every state, the two-person rule, the invariant, and the emergency CLI.
    - The permission matrix is extended to the new endpoints.
17. **Vitest:** category, member form helpers (duplicate payload, age fields), and department tree helpers.
18. **Playwright:**
    - The leader sees only Praise & Worship members.
    - The Secretary adds a member and sees the duplicate warning.
    - The profile renders.
    - The Departments tree.
    - Handover: Bishop starts, Super Admin confirms, new Bishop places the old one.

## Migrations
- `0003_people`: the tables above, `pg_trgm`, and their indexes and constraints. Tested `upgrade` → `downgrade base` → `upgrade` on an empty database.

## Risks
- Anonymising "in place" (ADR-032) differs from ADR-014's single placeholder row. The reason is recorded there. The owner should confirm.
- Leaders can't add people to their own department, because `departments.manage` is Secretary-only by default. That follows the brief; it can be given to leaders in the role editor.
- Attendance percentages in the mockups depend on Phases 4–6. They are left out until then rather than faked.

## Exit criteria
- A leader can list and view only the members of their departments (pytest + Playwright).
- The Secretary can manage all members, households and departments.
- The profile Details tab matches the design.
- Q-18 and Q-19 rules are enforced and tested.

## Outcome
- All tasks above are done.
- **Deviations:**
  - The Bishop handover is covered by pytest (every state, the two-person rule, the invariant, the CLI). It has **not** been tried in the browser, and it is not in Playwright: a browser run would change who the demo Bishop is for every later test.
  - The list and tree leave out attendance percentages and "Register" buttons until the attendance phases.
  - Leaders appear on the profile's Departments card even when they have no membership row.
- **New decisions:** ADR-030 (grant keys), ADR-031 (Bishop handover), ADR-032 (anonymise in place).
- **New open question:** Q-20 (confirm in-place anonymisation).
- **Checks:**
  - API: ruff, mypy strict, 141 pytest tests.
  - Web: ESLint, Prettier, tsc, 45 Vitest tests, production build.
  - Browser: 36 Playwright tests (desktop + Pixel 7).
  - Migration 0003 tested up/down/up.
