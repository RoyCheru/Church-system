# Phase 7: Follow-up engine and visitor lifecycle

Status: awaiting owner review · Started 2026-12-08 · Built 2026-12-09

## Goal
Nobody slips through the cracks. Each night the job runner looks at attendance and opens a follow-up when a visitor hasn't come back, a member has missed Sundays, a team member has missed meetings, or a regular visitor is ready to become a member. The right people are told in the app (and every Monday at 08:00 in a digest). They call, text or visit, log what happened, and the follow-up closes; it also closes on its own when the person comes back. Members who stop coming for 8 weeks are marked inactive and become active again the next time they attend. Membership is always confirmed by a person.

## Owner decisions (2026-12-08)
- **R-35 SMS:** the Monday digest is an in-app notification in Phase 7. The SMS digest and the welcome SMS arrive with messaging in Phase 8, using the same rules and the toggles already in settings.
- **R-36 Meetings missed:** every Absent mark counts toward the 3, whatever the reason. The leader sees the reasons on the follow-up and can dismiss it.
- **R-37 Logging:** logging a follow-up closes it by default ("Followed up"), with a "Keep open" option. It also closes when the person returns.
- **R-38 Inactive:** Present or Late at a department meeting counts as attendance for the inactive rule, like a Sunday check-in.

## Rules (thresholds from settings; ADR-044)
All rules look at **completed Sundays** only: Nairobi Sundays with services, before today. A Sunday in progress never counts as missed. Each rule can be switched off in settings.

| Kind | Who | Opens when | Anchor (one follow-up per anchor) | Sent to |
|---|---|---|---|---|
| `visitor_not_returned` | status `visitor` | `visitor_missed_sundays` (2) completed Sundays have passed since their last visit | date of the last visit | alert recipients (ADR-023) |
| `member_absent_sundays` | status `member` | absent `member_absent_sundays` (3) completed Sundays in a row, counting only Sundays after they joined | last Sunday present (or join date) | alert recipients |
| `dept_meetings_missed` | a department member | marked Absent at the last `dept_meetings_missed` (3) taken registers of that department in a row (R-36) | date of their last Present/Late mark there (or join date) | that department's leaders |
| `membership_suggestion` | status `visitor` | present on `membership_after_visits` (4) different Sundays | once per person | alert recipients |

- **Idempotent (AC3):** each follow-up has a `dedupe_key` = kind + member + department + anchor, unique across open and closed follow-ups. Re-running a tick adds nothing. A follow-up that was logged or dismissed is not reopened for the same absence; only a new absence (after the person came back) opens a new one.
- **Auto-close on return:** a new live Sunday check-in closes the person's open `visitor_not_returned` and `member_absent_sundays` follow-ups (`auto_returned`). A Present/Late mark at a meeting closes their open `dept_meetings_missed` for that department. This happens in the same transaction as the check-in or mark, online or synced from the offline queue.
- **Confirming membership** (existing `POST /members/{id}/confirm-membership`) closes the person's open `membership_suggestion` and `visitor_not_returned` follow-ups (`confirmed`). Never automatic.
- **Inactive marking (ADR-045):** a `member` with no Sunday check-in and no Present/Late meeting mark for `inactive_after_weeks` (8) weeks, and who joined at least that long ago, becomes `inactive`. Audited (`member.marked_inactive`, by the system). Their next Sunday check-in or Present/Late meeting mark makes them `member` again (a person who was never a member goes back to `visitor`), audited as `member.reactivated`. Someone marked inactive by hand is reactivated the same way.
- **The run:** a new periodic job `followups.run` (hourly key, ADR-006) runs all rules for today. People removed, anonymised or placeholders are skipped; their open follow-ups close as `dismissed`.

## Notifications
- **On open:** after a run, each recipient gets one in-app notification per kind with new follow-ups ("3 visitors haven't come back for 2 Sundays"), linked to the list. Department leaders get theirs per department.
- **Monday digest:** periodic job `followups.digest`, keyed by ISO week and due from Monday 08:00 Nairobi. Each digest recipient with open follow-ups gets one notification summarising them ("Pastor Ruth, 5 visitors haven't come back for 2 or more Sundays."). Runs once per week however many ticks arrive.
- **Recipients (ADR-023):** `church_settings.alert_recipients` per type (`visitor_not_returned`, `member_absent_sundays`, `membership_suggestion`, `digest`) holds a list of user ids; empty or missing means every active church-scope `followups.manage` holder. Ids that no longer hold that permission are ignored. `dept_meetings_missed` always goes to the department's leaders and assistants (`followups.manage` in scope).

## API
1. **Model + migration 0008:** `followups` (kind, member_id, department_id, anchor_date, dedupe_key unique, status open/closed, opened_at, closed_at, closed_reason auto_returned/logged/dismissed/confirmed, closed_by, detail jsonb such as missed count and visits) and `followup_logs` (followup_id, method call/sms/visit/whatsapp, outcome, note, by_user, at). Append-only logs.
2. **`GET /followups?status=open|closed&kind=&department_id=&page=`**: `followups.view`. Church scope sees all; department scope sees follow-ups of its departments and of members in them. Each item: person (name, category, location, phone only with `members.view_contacts`), kind, detail, opened, last log.
3. **`POST /followups/{id}/logs`** `{method, outcome, note, keep_open}`: `followups.manage` over that follow-up. Outcomes: reached, no_answer, will_come, moved_away, other. Closes it as `logged` unless `keep_open`.
4. **`POST /followups/{id}/dismiss`** `{note}`: same permission; closes as `dismissed`.
5. **`GET /visitors?filter=need|attending|followed|all`**: `visitors.manage` or `followups.view` at church scope; a department leader sees visitors invited by their team's members. Visitors = status `visitor`, seen in the last 6 completed Sundays or with an open follow-up. Each: visit count ("2nd visit"), the last 6 Sundays present/absent, first visit, invited by, status line, the open follow-up id, phone only with `members.view_contacts`. Counts per filter for the chips.
   - **Need follow-up:** an open `visitor_not_returned`. **Followed up:** their latest one was logged and they haven't come since. **Attending:** the rest.
6. **`GET /followups/summary`**: counts by kind for the nav badge and dashboard.
7. **Settings:** `PATCH /settings` accepts `rules` (the six numbers, each with limits, plus the on/off switches), `auto_messages` (stored; used in Phase 8) and `alert_recipients`. Audited. `GET /settings/alert-recipients/options` lists eligible users (`settings.manage`).
8. **Dashboard and reports (replaces R-30):** `needs_followup`, `team_followups` and the "need follow-up" visitor counts read open follow-ups instead of the live calculation.
9. **Cron:** `followups.run` and `followups.digest` added to the periodic jobs; `flask followups-run` CLI for a manual run.

## Web
10. **`/visitors`** as the mockup: "9 visitors in the last 6 Sundays", the alert banner (latest digest), filter chips with counts, cards with initials, "First visit 1 Nov · Invited by John Mwangi", the visit-count chip, the 6-Sunday bar strip, the status line in orange when follow-up is needed, and Call / SMS (the phone's dialler and messages app; in-app SMS is Phase 8) / Log follow-up. The rule note at the bottom links to settings.
11. **`/followups`** (the "Follow-up" nav item): open follow-ups grouped as Visitors (links to `/visitors`), Members absent, Team meetings, and Ready to become members (with "Confirm membership" for holders of `members.approve_membership`). A Closed tab shows recent ones with their last log.
12. **Log follow-up sheet:** method chips (Call, SMS, Visit, WhatsApp), outcome chips, a note, "Keep open" switch. Works on a 390 px phone.
13. **Settings → Automatic rules** as the mockup: a switch per rule with its number editable in a sheet (visitor alert, suggest membership, member absence, mark inactive, department meetings, plus the welcome and birthday SMS switches marked "Starts with messaging"). Alert recipients picker per type.
14. **Dashboard:** the follow-up cards link to the lists; member profile shows the open follow-up and its log.

## Seed
The demo seed runs the rules once after seeding history, so the dev app has follow-ups to try.

## Tests
- **pytest (frozen time, seeded history):**
  - **AC1:** a fixed history produces exactly the expected follow-ups of each kind, and nothing for people who came back, joined recently, or are placeholders or removed;
  - **AC2:** changing each threshold (and switching a rule off) in settings changes the outcome;
  - **AC3:** running the tick twice, and again next day, adds no duplicates; a logged follow-up isn't reopened for the same absence; a new absence after a return opens a new one;
  - auto-close on check-in (online and via sync), on meeting mark, and on membership confirmation;
  - inactive marking and reactivation by check-in and by meeting mark; meetings keep a member active (R-38);
  - notifications: one per recipient per kind; the Monday digest once per week, not before 08:00; alert recipient settings honoured;
  - visitors filters and counts; scoping (leader sees only their team's follow-ups and visitors, usher 403);
  - log, keep open, dismiss permissions; the permission matrix for every new route.
- **Vitest:** visit ordinals ("2nd visit"), status lines, the bar strip.
- **Playwright** (desktop and Pixel 7): the Secretary opens Visitors, filters, logs a follow-up and sees it under "Followed up"; edits a threshold in settings.

## Decisions to record
- **ADR-044** Follow-ups: episodes keyed by an anchor date, a unique dedupe key, auto-close on return.
- **ADR-045** Automatic inactive status and reactivation.
- R-35 to R-38 in OPEN_QUESTIONS.

## Exit criteria (brief)
With seeded attendance history, running the cron produces exactly the expected follow-ups (frozen-time tests); thresholds change behaviour when edited in settings.

## Outcome (2026-12-09)
All of the plan is built. `make check` is green (337 API tests, 96 web tests). Migrations 0001 to 0008 run from an empty database, and 0008 downgrades cleanly. The new browser tests (Visitors, logging, follow-up list, settings, usher) and the Phase 6 dashboard tests pass on desktop and Pixel 7.

**Exit criteria**
- **AC1:** a fixed history (members, visitors, a choir with practice registers, a placeholder and a removed person) produces exactly five follow-ups, one of each kind plus a second visitor, with the expected counts and anchors (`test_ac1_seeded_history_gives_exactly_the_expected_followups`).
- **AC2:** changing each threshold changes the set; each switch turns its rule off; a change made through `PATCH /settings` takes effect on the next run.
- **AC3:** two ticks in the same hour, and another run the next day, add nothing. A logged follow-up is not reopened; a new absence after a return opens a new one.

**Deviations and notes**
- **Visibility comes from scope, not an assignee column.** The church scope sees every follow-up. A department scope sees its departments' follow-ups, its people's, and those of visitors its people invited. Alerts go to the recipients from ADR-023, and the team-meeting alerts go to that team's leaders.
- **Rules run after each Sunday ends.** A Sunday counts only once it is over, so nobody is flagged during a service. The hourly run also closes follow-ups when attendance is corrected later.
- **Order of rules:** the follow-up rules run before the inactive rule, so a member who stops coming gets an absence follow-up first, and it stays open while they are inactive.
- **Navigation:** "Follow-up" opens the follow-up list; Visitors is reached from there, from the dashboard's New visitors card and from the alerts.
- **Call and SMS** open the phone's dialler and messages app. Sending SMS from the app comes in Phase 8.
- **Dev data:** the seed opened 4 follow-ups on the dev database. The browser test logs a call with "Keep open" each time it runs, so the data stays usable.
- **Q-24 → R-39 (2026-12-09):** the Bishop changes the automatic rules too. A new permission `settings.rules` (Bishop by default, migration 0009 for existing databases) covers the rules, the automatic-message switches and alert recipients only. Church profile, service times, SMS sender and import limits stay with `settings.manage`.

