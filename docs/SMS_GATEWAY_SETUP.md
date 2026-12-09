# Setting up the church SMS phone

The app sends SMS through an Android phone running **SMS Gateway for Android** (open source,
<https://sms-gate.app>, ADR-046). Messages go out from that phone's SIM, so they show its number
and use its SMS bundle. The server hands messages to the gateway's cloud service; the phone collects
them and sends them one by one, at the pace you set on the phone (R-41).

Allow about an hour for the first setup, plus a test send.

## 1. What you need

- **A dedicated Android phone** (Android 5 or later). Don't use someone's personal phone: it must
  stay on, at church or in the office, all the time.
- **A dedicated SIM** (Safaricom or Airtel) used only for church SMS.
  - Buy an **SMS bundle** big enough for a month: e.g. 4 Sundays × 400 people, plus birthdays and
    reminders.
  - Note the price per SMS; you enter it in Settings for the cost estimates.
  - Turn off any "premium SMS" or promotions on the line.
- **A charger** that stays plugged in, and **Wi-Fi**. Mobile data works as a backup, but Wi-Fi is
  more reliable.

## 2. Install the app on the phone

1. Install **SMS Gateway for Android** from Google Play (search "SMS Gateway for Android",
   publisher capcom6), or download the APK from <https://github.com/capcom6/android-sms-gateway/releases>.
2. Open it and grant the SMS and notification permissions it asks for.
3. Turn on **Cloud server**. The app shows a **username** and **password**: these are for the
   server, not for people.
4. Under **Settings → Webhooks**, copy the **Signing Key**.
5. Turn on **Start at boot** if your version has it.

## 3. Keep the phone awake

Android puts apps to sleep to save battery, which stops SMS going out. On the phone:

- **Settings → Apps → SMS Gateway → Battery → Unrestricted** (or "Don't optimise").
- On Tecno, Infinix, Itel, Xiaomi, Oppo and Samsung phones, also:
  - allow **Autostart**;
  - **lock the app** in the recent-apps screen (swipe down on it, or tap the padlock);
  - turn off **"Put unused apps to sleep"** (Samsung: Settings → Battery → Background usage limits).
- Turn off **automatic updates** that restart the phone in the middle of the day.
- Keep it **plugged in** and on **Wi-Fi** with "Keep Wi-Fi on during sleep" set to Always.
- <https://dontkillmyapp.com> has steps for each phone brand.

## 4. Pace the sending (important)

Carriers block SIMs that send too fast. In the app's **Settings → Messages**:

- **Delay between messages:** minimum **3 s**, maximum **5 s**.
- **Limits:** start with **100 per hour**. Raise it only after testing (step 7).
- **SIM:** choose the church SIM if the phone has two.
- **Working hours:** the app's default is 09:00–19:00, and messages wait outside those hours.
  Widen it (e.g. 07:00–21:00) if you send early Sunday reminders.

At 3–5 s per SMS the phone sends about 12–20 a minute, so 400 people take roughly 20–35 minutes.
The Messages screen shows progress ("120 of 412 sent").

## 5. Connect the server

In the API's `.env` (on the server, never in git):

```
SMS_PROVIDER=android
ANDROID_SMS_USERNAME=<username from step 2>
ANDROID_SMS_PASSWORD=<password from step 2>
ANDROID_SMS_SIGNING_KEY=<signing key from step 2>
SMS_WEBHOOK_URL=https://<api-domain>/api/v1/webhooks/sms/android
```

Restart the API, then run once:

```
cd apps/api
uv run flask sms-status           # shows the phone, its number and when it last checked in
uv run flask sms-setup-webhooks   # tells the gateway where to send delivery reports
```

The webhook URL must be **HTTPS** and reachable from the internet. The reports are signed with the
key; anything unsigned is refused.

Then, in the app, open **Settings → Edit** and fill in:
- **Church phone number:** the SIM's number, shown as "Sending via church phone".
- **Cost per SMS:** your bundle price, used for the estimates. Leave 0 if you don't know it.

## 6. Check it works

- **Messages** should show "Sending via church phone … ● Online".
- Send a message to a **custom audience of 2–3 staff** first. Each one should move to Sent and then
  Delivered within a few minutes.

## 7. Test bulk-send limits on the actual phone

Before the first big send (e.g. "Everyone" on a Saturday):

1. Send to a department of 30–50 people on a weekday and watch the phone. Check:
   - it keeps sending with the screen off;
   - nothing shows as **Failed** with `RESULT_ERROR_LIMIT_EXCEEDED`;
   - the carrier doesn't send a warning SMS.
2. If that went well, try 100 in an hour. Some lines allow only 30–200 SMS an hour. If you see
   limit errors, lower the hourly limit on the phone, or spread big sends with "Schedule for later".
3. Keep messages to **1 SMS** (the counter shows it). Long messages split into parts. Messages of 9
   or more parts are refused by many phones.

## When something goes wrong

- **"The church phone hasn't checked in"** (shown after 15 minutes of silence; admins also get a
  notification): check the phone is on, charging, online and the app is running. "Send now" is
  blocked until it is back. Scheduled messages wait and go out when it returns.
- **Failed numbers:** open the message, choose **Failed**, and use **Resend to failed numbers**.
  The reason the phone gave is shown next to each number.
- **Nobody gets the same SMS twice:** if the server is interrupted mid-send, it carries on where it
  stopped. The gateway refuses any message it has already been given (ADR-047).
- **Someone replies STOP:** they are opted out automatically and never messaged again. Ask them in
  person before switching it back on their profile.

## Later: Africa's Talking

When the church pays for Africa's Talking (R-40), set `SMS_PROVIDER=africastalking` and implement
`app/providers/sms.py: AfricasTalking`:
- `send` with their bulk SMS API (`username`, API key, a registered **sender ID**);
- `status` from their delivery-report callback;
- `device` returns an always-healthy device.

The pipeline, opt-outs, pacing and screens stay the same; the cost estimate then uses their per-SMS
rate.
