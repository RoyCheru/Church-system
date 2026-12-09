# Phase 8: Messaging (SMS) and automatic messages

Status: built, awaiting approval · Started 2026-12-09

## Goal
The office sends SMS to the church or part of it from the Messages screen, now or later, and sees each message delivered or failed. Messages go out from a church Android phone through SMS Gateway for Android (cloud mode), because Africa's Talking needs payment first. Sending is paced and safe to retry: nobody gets the same SMS twice, opted-out people get nothing, and a phone that has gone quiet stops "Send now" with a clear message. The automatic messages from settings (welcome, birthday, event reminders, "we missed you") start sending.

## Owner decisions
- **R-40 Provider (2026-12-09):** SMS Gateway for Android (open source, capcom6/android-sms-gateway), Cloud Server mode, is the provider for now. Africa's Talking stays behind the same interface as a documented stub. Messages come from the church phone's number: no sender ID and no credit balance.
- **R-41 Pacing (2026-12-09):** the phone paces the sending. The server hands messages to the gateway in batches (the first batch at once on "Send now", the rest on each cron tick), and the phone's own "Delay between messages" (3 to 5 s) and hourly limit space them out. Set up in the guide.
- **R-42 Q-15 consent (2026-12-09):** members whose consent is still pending receive SMS, each with the opt-out line. Withdrawn consent and opted-out people are never messaged.

## Design (ADR-046, ADR-047)
1. **Provider interface** `SmsProvider` in `app/providers/sms.py`, chosen by `SMS_PROVIDER`:
   - `android`: SMS Gateway cloud API (`https://api.sms-gate.app/3rdparty/v1`, Basic auth from `ANDROID_SMS_USERNAME` / `ANDROID_SMS_PASSWORD`). `send(id, phone, text)` posts one message per person with **our recipient id as the gateway message id**, so a repeat is refused by the gateway (409) and treated as already handed over. `status(id)` reads the message state. `device()` reads the device list for `lastSeen`.
   - `mock`: for development and tests; records sends, can simulate failures and reports. Refused in production.
   - `africastalking`: a stub that raises "not configured", with notes for later.
2. **One message per person.** Each recipient's text is personalised (`{first_name}`) and ends with the opt-out line. A multi-number gateway message would be paced as one by the phone, so it isn't used.
3. **Pipeline (jobs table, ADR-006):**
   - Creating a message resolves the audience into `message_recipients` (unique per message and person). Those who can't be messaged are recorded as `skipped` with the reason: opted out, consent withdrawn, no phone, or anonymised.
   - A periodic `messages.dispatch` job (every tick) hands queued recipients to the gateway in batches of `SMS_BATCH_PER_TICK` (default 60) and starts scheduled messages that are due. Each recipient is claimed with `FOR UPDATE SKIP LOCKED`, so two ticks never take the same person. A crash halfway leaves the rest queued for the next tick (resumable). "Send now" also hands over the first batch at once.
   - Statuses: `queued` → `submitted` (accepted by the gateway) → `sent` → `delivered`, or `failed` with the reason. A status never goes backwards.
4. **Delivery reports:** the gateway posts `sms:sent`, `sms:delivered` and `sms:failed` to `POST /api/v1/webhooks/sms/android`. The server checks the HMAC-SHA256 signature (`X-Signature` over the body plus `X-Timestamp`, key `ANDROID_SMS_SIGNING_KEY`) and refuses timestamps more than 5 minutes off. `system:ping` updates the phone's last-seen time. `sms:received` with STOP opts the sender out. `flask sms-setup-webhooks` registers these with the gateway (the URL must be HTTPS).
   - **Fallback:** each dispatch also asks the gateway for the state of recipients still `submitted` or `sent` after 30 minutes.
5. **Phone health:** each dispatch reads the device's `lastSeen`. If the phone hasn't checked in for 15 minutes:
   - Messages shows a warning;
   - "Send now" is refused with "The church phone hasn't checked in since 10:05. Check it is on, charging and online, or schedule the message.";
   - holders of `settings.manage` and `messages.send` get one notification each time it goes quiet.
   Scheduling is still allowed, and queued messages simply wait for the phone.
6. **Cost:** the estimate is SMS units × the per-SMS cost in settings (bundle rate, default 0). Units follow GSM-7 (160, or 153 per part) or Unicode (70, or 67 per part).
7. **Opt-out line** (ADR-021): " Reply STOP to opt out." is added to every SMS and counted in the units.

## Audiences
- **Everyone:** members (status `member`).
- **Men / Women:** adult members by gender.
- **A department:** its members and sub-teams.
- **Absentees:** members with an open "absent Sundays" follow-up.
- **Visitors:** status `visitor`.
- **Custom:** members picked by name.
- Children have no phone of their own and are skipped, except for the child birthday message, which goes to the guardian (ADR-025).
- Chips show counts. The preview shows recipients, skipped (with reasons), characters, SMS units and the estimated cost.

## Automatic messages (toggles in Settings → Automatic rules)
A daily job, `messages.auto`, runs after 08:00 Nairobi. Each automatic message has a key, so it is created only once:
- **Welcome:** visitors whose first visit was the previous Sunday get one message on the Monday (`welcome_visitor_sms`).
- **Birthday:** adults with a full date of birth whose birthday is today (`birthday_sms`).
- **Child birthday:** sent to the guardian (`child_birthday_sms`, off by default, ADR-025).
- **Event reminders:** events whose scheduled reminder time has passed (R-32). The event's reminder becomes `sent` and links to the message (`event_reminders`).
- **"We missed you":** sent once per absence follow-up (`we_missed_you_sms`, off by default).
- **Templates:** default templates are seeded for each kind and can be edited.

## API
- `GET/POST /message-templates`, `PATCH/DELETE /message-templates/{id}`: `messages.templates.manage` (any `messages.send` holder can read them).
- `GET /messages/audiences`: chips with counts; departments.
- `POST /messages/preview` `{audience, body}`: recipients, skipped by reason, characters, units, cost and a sample text.
- `POST /messages` `{audience, body, template_id?, title?, schedule_at?}`: 409 when the phone is offline and there is no `schedule_at`; audited.
- `GET /messages` (history with totals and progress), `GET /messages/{id}`, `GET /messages/{id}/recipients?status=`.
- `POST /messages/{id}/resend-failed`: a new message to the failed recipients.
- `POST /messages/{id}/cancel`: a scheduled message, or the not-yet-handed-over part of one being sent.
- `GET /messaging/status`: provider, phone number, last seen, healthy (replaces "balance").
- `POST /webhooks/sms/android`: signature only, no login.
- Permissions: `messages.send` (Bishop and Secretary by default) for all but templates.

## Web
- **`/messages`** as the mockup, with these changes:
  - the header shows "Sending via church phone (0712 …)" and its health instead of credits;
  - SMS only (WhatsApp comes later, so no tab);
  - the audience chips with counts;
  - the template chips;
  - the message box with Insert {first_name} / {event}, and the characters and SMS units;
  - Schedule for later (date and time);
  - the recipient count and estimated cost;
  - "Send to 412 people" or "Schedule for 412 people".
  - Recent messages have the stacked status bar, "120 of 412 sent" while sending, delivered / pending / failed counts, and "View failed numbers & resend →".
- **`/messages/[id]`:** recipients by status, failure reasons, Resend failed, Cancel.
- **Templates:** add, edit and delete from Messages (with `messages.templates.manage`).
- **Settings:**
  - "SMS sender name" is replaced by "Sending via church phone";
  - a Messaging card with the per-SMS cost;
  - the welcome, birthday, child birthday, "we missed you" and event reminder switches move from "starts with messaging" to live.
- **Events:** a sent reminder links to its message.

## Data (migration 0010)
- `message_templates`
- `messages`: title, audience, body, template, `scheduled_for`, status (scheduled/sending/done/cancelled), source (manual or auto kind), `auto_key` unique, `event_id`, `resend_of`, `created_by`, times
- `message_recipients`: id = gateway message id, member, phone, text, units, cost, status, reasons, times, attempts; unique (message, member)
- `sms_gateway_state`: singleton; device, phone number, last seen, last checked, last error, alerted
- `church_settings.sms_phone_number`
- `events.message_id`
- Phones and texts are blanked when a member is anonymised.

## Tests
- **pytest (mock provider, frozen time):**
  - **AC2:** handing over after a crash mid-batch and re-running ticks calls the provider once per recipient. A gateway 409 counts as handed over. Two concurrent dispatches don't overlap.
  - **AC3:** opted-out, withdrawn and no-phone people are skipped and never sent. STOP by SMS opts out.
  - **AC1 (adapted):** signed webhook posts move recipients to sent, delivered and failed with the reason. A bad signature or an old timestamp gets 401. A status never goes backwards. Polling closes recipients stuck in sent.
  - Health: "Send now" is refused when the phone is stale; scheduling is allowed; a notification is sent once.
  - Audiences and counts; units and cost (GSM-7 and Unicode, the opt-out line counted); scheduling; cancel; resend failed.
  - Automatic messages: once each, respecting the toggles, child birthday to the guardian, event reminders marked sent.
  - The Android provider against a fake HTTP server: request shape, auth, 409, 503 retry.
  - The permission matrix for every new route.
- **Vitest:** units, characters, cost and variable insertion.
- **Playwright** (desktop and Pixel 7): compose to a department with the mock provider, see the message in Recent with progress; schedule one and cancel it; usher and leader can't open Messages.

## Docs
- `docs/SMS_GATEWAY_SETUP.md`:
  - a dedicated SIM with an SMS bundle;
  - installing the app and turning on Cloud Server;
  - the credentials and signing key into `.env`;
  - turning off battery optimisation;
  - keeping the phone charging and on Wi-Fi;
  - the delay between messages (3 to 5 s) and the hourly limit;
  - running `flask sms-setup-webhooks`;
  - testing bulk-send limits on the actual phone before a big send.
- The Africa's Talking notes for later.
- `.env.example`, API, DATA_MODEL, CHANGELOG.

## Decisions to record
- **ADR-046:** SMS through SMS Gateway for Android behind `SmsProvider`.
- **ADR-047:** the sending pipeline: one message per person, recipient id as the idempotency key, phone pacing, health gate.
- ADR-021 updated for R-42.
- R-40 to R-42.

## Exit criteria (adapted to R-40)
Sending to a test audience shows delivered and failed statuses from (signed) gateway webhooks. Retried cron ticks never send twice (test). Opted-out members are never messaged (test). A real send through the church phone is a manual check, following the setup guide.

## Outcome (2026-12-09)
Built as planned, with these notes:
- **Sending is church-wide:** every messaging route needs `messages.send` at church scope (Bishop, Secretary). A department-scoped holder gets 403. Leaders messaging their own team is not in the brief (parked in IDEAS).
- **R-35 done:** the Monday follow-up summary also goes by SMS (switch "Monday summary by SMS", on by default).
- **Mock provider in development:** hand-overs succeed instantly and show as pending. The tick's poll marks them delivered after 30 minutes. Numbers ending 999 fail, for trying "Resend to failed numbers".
- **Status endpoint** asks the gateway when its last check is over 2 minutes old, so the badge is right without waiting for a tick.
- **Not built (by design):** WhatsApp (later phase), sender ID and credit balance (R-40), leader-scoped sending.

Tests:
- pytest: `test_messaging.py` (AC1–AC3, health, schedule, cancel, resend, audiences, cost, templates, permissions), `test_messaging_auto.py` (automatic messages, Android adapter with fake HTTP, signatures), the digest SMS in `test_followups.py`, and the permission matrix.
- Vitest: `lib/messages/format.test.ts`.
- Playwright: `e2e/messages.spec.ts`.

Manual check (needs the phone): follow docs/SMS_GATEWAY_SETUP.md, send to 2–3 staff, and watch Sent → Delivered.
