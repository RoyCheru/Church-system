# Phase 10: Forms

Status: built, awaiting approval · Started 2026-12-09

## Goal
The Secretary builds simple forms (contact update, youth camp registration, feedback) and shares them by link or QR code. People fill them in on their phones without logging in. Answers are matched to members by phone. A contact update changes a member's record only after the Secretary approves it, change by change. Someone not yet in the records can be added as a new member after review. Responses can be exported to Excel.

## Owner decisions
- **R-46 Department interest (2026-12-09):** "Which department would you like to join?" does not add anyone to a department. On approval, that department's leaders are notified ("Mary Akinyi would like to join Worship") and decide themselves.
- **R-47 Approving (2026-12-09):** the review lists each proposed change as "old → new" with a tick box, all ticked. The Secretary unticks any wrong change and approves the rest in one step.
- **R-48 Consent (2026-12-09):** every contact-update form ends with a built-in question, "Can the church send you SMS?" (Yes / No), which can't be removed. On approval, Yes records consent (method `form`) and No opts the person out of SMS (ADR-021).

## Design (ADR-049)
- **Two kinds of form:**
  - `contact_update`: fields can be linked to the member record, and responses are reviewed;
  - `general`: plain answers, still matched by phone so the Secretary can see who answered, and an unmatched person can still be added as a member.
- **Field types:** short text, phone, choice (single), date, number, rating (1–5). Each field has a label, a required flag and a position. The builder reorders with up/down buttons, which are easier than dragging on a phone.
- **Linked fields** (contact update only), each at most once:
  - full name and location (short text);
  - phone (phone; required; used for matching);
  - gender (choice: Male / Female);
  - year of birth (number);
  - date of birth (date);
  - department interest (choice of the current departments).
  New contact-update forms start with name, phone and location linked, plus the consent question.
- **Changing a form:** fields with answers can't be deleted, only removed from the form. Their answers are kept, and they no longer show on the public form.
- **Public form** `/f/{slug}`:
  - no login, mobile first;
  - shows the church name, title, description and fields;
  - refuses answers after the close date or when closed (410);
  - stops bots with a hidden honeypot field and a rate limit per IP (10 a minute, 50 an hour);
  - stores only a salted hash of the IP;
  - shows no member data back, and never says whether a phone matched;
  - the share tab shows the link, a QR code (PNG, made by the API) and a copy button.
- **Matching:** the phone answer is normalised to E.164 and compared with live members.
  - One match: linked.
  - Several (a shared family phone): "choose who", and the Secretary picks one.
  - None: unmatched.
- **Review** (`forms.manage` + `members.edit`, church scope):
  - **Approve:** the ticked changes are applied to the member and audited as `member.updated` (source: form, response id). Consent or opt-out is recorded. Department leaders are notified. The response becomes `approved`. Nothing changes the member before this (AC1).
  - **Reject:** with an optional note; nothing changes.
  - **Add as new member** (unmatched; AC2): from the name, phone, location, gender, year and date of birth answers. The Secretary confirms gender, adult or child, and status (visitor or member), and sees possible duplicates by name. The member is created with source `form` and the consent answer. The response becomes `converted` and is linked to them.
  - General forms: responses are `pending` until marked reviewed. Matched people link to their profile.
- **Excel export:** one row per response with the date, each field (removed fields at the end), the matched member and the review status. Audited.
- **Anonymisation (ADR-014/032):** a removed member's form answers are deleted and their responses unlinked.

## API
- `GET/POST /forms`, `GET/PATCH/DELETE /forms/{id}` (soft delete): title, description, kind, closes_at, is_open, and the fields as one list. Saving the fields replaces them in order; fields with answers can only be removed. Needs `forms.manage`.
- `GET /forms/{id}/qr.png`. Needs `forms.manage`.
- `GET /forms/{id}/responses?status=&match=&page=`: answers, match, proposed changes. `GET /form-responses/{id}`.
- `GET /forms/{id}/responses.xlsx`: audited.
- `POST /form-responses/{id}/approve` `{apply: [field ids], member_id?}`: needs `forms.manage` + `members.edit`.
- `POST /form-responses/{id}/reject` `{note?}`: as above.
- `POST /form-responses/{id}/convert` `{gender?, age_group, status}` → 201 with the member: as above.
- `GET /public/forms/{slug}`: public.
- `POST /public/forms/{slug}/responses`: public, rate-limited, honeypot. 201 `{ok}`.

## Web
- **`/forms`**, as the mockup:
  - the list with responses, "closes 31 Dec" and Open / Closed, plus pending reviews;
  - **+ New form** (choose: contact update or general);
  - the editor with tabs:
    - **Builder:** fields with Required / Optional, up and down, edit and remove, the "Add a field" chips, and the "Linked to member records" note;
    - **Responses:** the list with Matched / Choose who / Not found and Pending / Approved / Rejected / Added, and a review panel ("old → new" ticks, Approve / Reject / Add as new member), plus Excel export;
    - **Share:** the link, copy, QR (download) and the close date or Close now.
- **`/f/[slug]`:** the public form outside the app shell, large inputs, a success screen and a closed screen.
- **Member profile:** form responses linked to them, under History.

## Data (migration 0012)
- `forms`: title, description, kind, public_slug (unique), closes_at, closed_at, created_by, timestamps, deleted_at.
- `form_fields`: form_id, label, type, options jsonb, required, position, maps_to (unique per form when set), removed_at, system (the consent question).
- `form_responses`: form_id, submitted_at, phone (normalised), matched_member_id, match_status (matched / several / none), review_status (pending / approved / rejected / converted / reviewed), reviewed_by, reviewed_at, review_note, applied jsonb (what was applied), ip_hash.
- `form_answers`: response_id, field_id, value (text). Unique (response, field).

## Tests
- **pytest:**
  - **AC1:** a submitted contact update changes nothing; after approval only the ticked changes apply, audited; reject changes nothing.
  - **AC2:** an unmatched response becomes a new member (source form, consent recorded).
  - Matching (one, several, none, local phone formats).
  - The public form: closed (410), required fields, wrong types, honeypot (accepted but dropped), the rate limit, no member data leaked.
  - The builder: linked fields only once each; the consent question can't be removed; fields with answers can only be removed.
  - Department interest notifies leaders, not adds. Consent Yes / No on approval.
  - Excel contents; the QR is a PNG; anonymisation clears answers.
  - The permission matrix: only `forms.manage`; review also needs `members.edit`.
- **Vitest:** field validation and the change list.
- **Playwright:**
  - the Secretary builds a form and opens its public link;
  - a visitor fills it in on a phone;
  - the Secretary approves part of a contact update;
  - an unmatched response becomes a member;
  - the usher can't open Forms.

## Exit criteria
A contact update applies only after approval (test). An unmatched response can become a new member (test).

## Decisions to record
ADR-049 (forms, matching and review); R-46 to R-48; ADR-021 note (consent via the form).

## Outcome (2026-12-09)
Built as planned, with these notes:
- **Close date:** stored as a Nairobi date (`closes_on`); the form takes answers until the end of that day. "Close now" sets `closed_at`. Reopening clears a close date already past.
- **General forms** may link name and phone too, so answers are matched and a newcomer can be added. Review there is simply "Mark reviewed".
- **The builder** opens a question's editor when you tap it (move, remove, edit), which keeps the list as compact as the mockup. There is no drag and drop: up and down are easier on a phone.
- **The public answer** always gets the same "thank you", whether or not the phone is known.
- **Shared phones:** when several members share a phone (a family), the Secretary picks who answered before the changes show.

Tests:
- pytest `test_forms.py` (22), covering:
  - AC1: nothing changes on submit; only ticked changes apply; audited; reject changes nothing;
  - AC2: the new member gets source form and consent; the duplicate-name warning;
  - matching one, several or none;
  - the builder rules; the public form's checks, honeypot, close date and rate limit;
  - department interest notifies, adds nobody; consent Yes and No;
  - Excel, QR, anonymisation, delete;
  - only forms managers; reviewing also needs `members.edit`.
- The permission matrix has 13 new forms routes.
- Vitest `lib/forms/format.test.ts`.
- Playwright `e2e/forms.spec.ts` on desktop and Pixel 7: the Secretary makes a contact form; a visitor answers on the public link and is added as a member; their later update is approved change by change; the usher is kept out.
