# Phase 10c: Review recipients (R-51)

Status: in progress · Started 2026-12-10

## Goal
Before an SMS goes out, the sender can see who is in the audience and leave people out of this one message.

## Owner answers (2026-12-10)
- Remove people **before sending** (also before scheduling), on the compose screen.
- Leaving someone out applies to **this message only**.
- Build now, as Phase 10c; Phase 10b approval is separate.

## Already fixed (dd47fa0)
A message's People list never loaded: the recipients endpoint failed with a 500 for any message with people on it.

## API (ADR-054)
- **Audience** gains `excluded_ids` (up to 2000).
- **`POST /messages/audience-people`** `{audience}` → `{items: [{id, full_name, phone, skip_reason}]}`: everyone in the audience, sorted by name, with why they can't get SMS. `messages.send` at church scope.
- **`POST /messages/preview`:** left-out people are not counted in recipients or cost; they appear under `skipped.left_out`.
- **`POST /messages`:** left-out people get a `skipped` row with `skip_reason = left_out`. Refused if nobody reachable is left. The audit entry records `left_out`.
- **Recipients list:** `skip_reason = left_out` shows as "Left out by <sender>".

## Web
- **Compose:** under the count, "Review recipients (N)" opens a list:
  - search by name;
  - a tick beside each person who can get SMS (people without a phone, opted out or consent withdrawn are shown greyed, with the reason);
  - "Tick all" / "Untick all";
  - the count, cost and the Send button update.
- Changing the audience clears the left-out list.
- **Message screen:** the People list shows "Left out" for those people, with a "Not sent" filter covering them.

## Tests
- **pytest:**
  - the audience list;
  - preview counts with exclusions;
  - send skips left-out people (no SMS to the mock phone);
  - everyone left out → 422;
  - an id not in the audience is ignored;
  - permission rows for the new endpoint.
- **Vitest:** the left-out helpers.
- **Playwright (desktop + mobile):** review the list, untick one person, send, and see "Left out" on the message's People list.

## Exit criteria
- People unticked before sending get no SMS and show as "Left out".
- The count and cost on the compose screen match what is sent.
- `make check` is green, and the docs and CHANGELOG are updated.
