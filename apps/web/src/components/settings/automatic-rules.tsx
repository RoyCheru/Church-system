"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";

import { FormError, Switch } from "@/components/church/form";
import { SectionCard } from "@/components/church/section-card";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import type { ChurchSettings } from "@/lib/api/types";
import { useAuth } from "@/lib/auth/auth-provider";
import { hasAny } from "@/lib/auth/permissions";
import { qk, useChurchSettings } from "@/lib/queries";

type NumberRule = {
  number: string;
  min: number;
  max: number;
  unit: [string, string];
};

type Rule = {
  title: string;
  /** How the rule reads with its number. */
  describe: (n: number) => string;
  switchKey: string;
  group: "rules" | "auto_messages";
  number?: NumberRule;
  note?: string;
};

const DEFAULTS: Record<string, number> = {
  visitor_missed_sundays: 2,
  membership_after_visits: 4,
  member_absent_sundays: 3,
  inactive_after_weeks: 8,
  dept_meetings_missed: 3,
  backfill_previous_months: 1,
  absent_visitor_weeks: 8,
};

/** Attendance settings without an on/off switch (R-50). */
const ATTENDANCE_NUMBERS: {
  key: string;
  title: string;
  describe: (n: number) => string;
  min: number;
  max: number;
}[] = [
  {
    key: "backfill_previous_months",
    title: "Recording past Sundays",
    describe: (n) =>
      n === 0
        ? "This month only"
        : `This month and the ${n === 1 ? "previous month" : `previous ${n} months`}`,
    min: 0,
    max: 3,
  },
  {
    key: "absent_visitor_weeks",
    title: "Visitors on the Absent list",
    describe: (n) => `Visitors seen in the last ${n} ${n === 1 ? "week" : "weeks"}`,
    min: 1,
    max: 26,
  },
];

const RULES: Rule[] = [
  {
    title: "Visitor follow-up alert",
    describe: (n) =>
      `Notify the pastor when a visitor misses ${n} ${n === 1 ? "Sunday" : "Sundays"}`,
    switchKey: "visitor_followup_on",
    group: "rules",
    number: { number: "visitor_missed_sundays", min: 1, max: 12, unit: ["Sunday", "Sundays"] },
  },
  {
    title: "Suggest membership",
    describe: (n) => `After ${n} visits, add to “Ready to become members”`,
    switchKey: "membership_suggestion_on",
    group: "rules",
    number: { number: "membership_after_visits", min: 2, max: 52, unit: ["visit", "visits"] },
  },
  {
    title: "Member absence alert",
    describe: (n) => `Notify the pastor when a member misses ${n} Sundays in a row`,
    switchKey: "member_absence_on",
    group: "rules",
    number: { number: "member_absent_sundays", min: 1, max: 26, unit: ["Sunday", "Sundays"] },
  },
  {
    title: "Mark members inactive",
    describe: (n) => `After ${n} weeks without attending (Sundays or meetings)`,
    switchKey: "inactive_on",
    group: "rules",
    number: { number: "inactive_after_weeks", min: 2, max: 104, unit: ["week", "weeks"] },
  },
  {
    title: "Team meetings missed",
    describe: (n) => `Tell the leader when someone misses ${n} meetings in a row`,
    switchKey: "dept_meetings_on",
    group: "rules",
    number: { number: "dept_meetings_missed", min: 1, max: 12, unit: ["meeting", "meetings"] },
  },
  {
    title: "Welcome SMS to new visitors",
    describe: () => "Monday after their first visit",
    switchKey: "welcome_visitor_sms",
    group: "auto_messages",
  },
  {
    title: "Birthday SMS",
    describe: () => "On the morning of each member’s birthday",
    switchKey: "birthday_sms",
    group: "auto_messages",
  },
  {
    title: "Children’s birthday SMS",
    describe: () => "To the parent or guardian, on the child’s birthday",
    switchKey: "child_birthday_sms",
    group: "auto_messages",
  },
  {
    title: "“We missed you” SMS",
    describe: () => "Once, when a member is marked absent for follow-up",
    switchKey: "we_missed_you_sms",
    group: "auto_messages",
  },
  {
    title: "Event reminders",
    describe: () => "Sent at the reminder time chosen on each event",
    switchKey: "event_reminders",
    group: "auto_messages",
  },
  {
    title: "Monday summary by SMS",
    describe: () => "The 8:00 am follow-up summary, also by SMS to those who get alerts",
    switchKey: "digest_sms",
    group: "auto_messages",
  },
];

const ALERTS: { key: string; label: string }[] = [
  { key: "visitor_not_returned", label: "Visitors not returned" },
  { key: "member_absent_sundays", label: "Members absent" },
  { key: "membership_suggestion", label: "Ready to become members" },
  { key: "digest", label: "Monday 8:00 am summary" },
];

function useSave() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Partial<ChurchSettings>) =>
      api<ChurchSettings>("/api/v1/settings", { method: "PATCH", json: body }),
    onSuccess: (data) => {
      qc.setQueryData(qk.settings, data);
      void qc.invalidateQueries({ queryKey: ["followups"] });
    },
  });
}

function numberOf(s: ChurchSettings, key: string): number {
  const v = s.rules[key];
  return typeof v === "number" ? v : (DEFAULTS[key] ?? 1);
}

function isOn(s: ChurchSettings, rule: Rule): boolean {
  const source = rule.group === "rules" ? s.rules : s.auto_messages;
  return source[rule.switchKey] !== false;
}

function RuleRow({ rule, s, canEdit }: { rule: Rule; s: ChurchSettings; canEdit: boolean }) {
  const id = useId();
  const save = useSave();
  const [editing, setEditing] = useState(false);
  const current = rule.number ? numberOf(s, rule.number.number) : 0;
  const [draft, setDraft] = useState(String(current));
  const on = isOn(s, rule);
  const error =
    save.error instanceof ApiError ? save.error.message : save.error ? "Not saved." : null;

  return (
    <li className="border-border flex flex-col gap-3 border-t py-4 first:border-t-0">
      <div className="flex items-center gap-3">
        <div className="flex min-w-0 flex-1 flex-col">
          <p className="text-foreground text-lg font-bold">{rule.title}</p>
          <p className="text-muted-foreground text-base">{rule.describe(current)}</p>
          {rule.note && <p className="text-muted-foreground text-sm">{rule.note}</p>}
          {rule.number && canEdit && !editing && (
            <button
              type="button"
              onClick={() => {
                setDraft(String(current));
                setEditing(true);
              }}
              className="text-primary min-h-12 self-start text-base font-bold underline-offset-4 hover:underline"
            >
              Change number
            </button>
          )}
        </div>
        <Switch
          checked={on}
          disabled={!canEdit || save.isPending}
          label={rule.title}
          onChange={(value) => save.mutate({ [rule.group]: { [rule.switchKey]: value } })}
        />
      </div>
      {editing && rule.number && (
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            const n = Number(draft);
            save.mutate(
              { rules: { [rule.number!.number]: n } },
              { onSuccess: () => setEditing(false) },
            );
          }}
        >
          <label htmlFor={id} className="flex flex-col gap-1">
            <span className="text-foreground text-base font-bold">
              Number of {rule.number.unit[1]}
            </span>
            <input
              id={id}
              type="number"
              inputMode="numeric"
              min={rule.number.min}
              max={rule.number.max}
              required
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              className="border-border bg-surface text-foreground focus-visible:border-primary min-h-12 w-28 rounded-xl border-2 px-4 text-lg"
            />
          </label>
          <Button type="submit" size="touch" disabled={save.isPending}>
            Save
          </Button>
          <Button type="button" variant="ghost" size="touch" onClick={() => setEditing(false)}>
            Cancel
          </Button>
        </form>
      )}
      <FormError message={error} />
    </li>
  );
}

function Recipients({ s }: { s: ChurchSettings }) {
  const save = useSave();
  const { status } = useAuth();
  const options = useQuery({
    queryKey: ["settings", "alert-recipients"],
    queryFn: () =>
      api<{ items: { id: string; name: string }[] }>("/api/v1/settings/alert-recipients/options"),
    enabled: status === "authenticated",
  });
  const people = options.data?.items ?? [];
  if (people.length < 2) return null;
  return (
    <div className="border-border flex flex-col gap-4 border-t pt-4">
      <div>
        <h3 className="text-foreground text-lg font-bold">Who gets the alerts</h3>
        <p className="text-muted-foreground text-base">
          Leave everyone unticked to send to all who manage follow-up. Team meeting alerts always go
          to that team&rsquo;s leaders.
        </p>
      </div>
      {ALERTS.map((a) => {
        const chosen = new Set(s.alert_recipients?.[a.key] ?? []);
        return (
          <fieldset key={a.key} className="flex flex-col gap-1">
            <legend className="text-foreground mb-1 text-base font-bold">{a.label}</legend>
            {people.map((p) => (
              <label key={p.id} className="flex min-h-12 items-center gap-3 text-base">
                <input
                  type="checkbox"
                  className="size-6"
                  checked={chosen.has(p.id)}
                  disabled={save.isPending}
                  onChange={(e) => {
                    const next = new Set(chosen);
                    if (e.target.checked) next.add(p.id);
                    else next.delete(p.id);
                    save.mutate({ alert_recipients: { [a.key]: [...next] } });
                  }}
                />
                {p.name}
              </label>
            ))}
            {chosen.size === 0 && (
              <p className="text-muted-foreground text-sm">Everyone above gets it.</p>
            )}
          </fieldset>
        );
      })}
    </div>
  );
}

function NumberSetting({
  item,
  s,
  canEdit,
}: {
  item: (typeof ATTENDANCE_NUMBERS)[number];
  s: ChurchSettings;
  canEdit: boolean;
}) {
  const id = useId();
  const save = useSave();
  const current = numberOf(s, item.key);
  const [draft, setDraft] = useState<string | null>(null);
  return (
    <li className="border-border flex flex-col gap-2 border-t py-4 first:border-t-0">
      <p className="text-foreground text-lg font-bold">{item.title}</p>
      <p className="text-muted-foreground text-base">{item.describe(current)}</p>
      {canEdit &&
        (draft === null ? (
          <button
            type="button"
            onClick={() => setDraft(String(current))}
            className="text-primary min-h-12 self-start text-base font-bold underline-offset-4 hover:underline"
          >
            Change
          </button>
        ) : (
          <form
            className="flex flex-wrap items-end gap-3"
            onSubmit={(e) => {
              e.preventDefault();
              save.mutate(
                { rules: { [item.key]: Number(draft) } },
                { onSuccess: () => setDraft(null) },
              );
            }}
          >
            <label htmlFor={id} className="flex flex-col gap-1">
              <span className="text-foreground text-base font-bold">{item.title}</span>
              <input
                id={id}
                type="number"
                inputMode="numeric"
                min={item.min}
                max={item.max}
                required
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                className="border-border bg-surface text-foreground focus-visible:border-primary min-h-12 w-28 rounded-xl border-2 px-4 text-lg"
              />
            </label>
            <Button type="submit" size="touch" disabled={save.isPending}>
              Save
            </Button>
            <Button type="button" variant="ghost" size="touch" onClick={() => setDraft(null)}>
              Cancel
            </Button>
          </form>
        ))}
      <FormError
        message={
          save.error instanceof ApiError ? save.error.message : save.error ? "Not saved." : null
        }
      />
    </li>
  );
}

function GoLive({ s, canEdit }: { s: ChurchSettings; canEdit: boolean }) {
  const id = useId();
  const save = useSave();
  const [draft, setDraft] = useState(s.go_live_date ?? "");
  return (
    <li className="border-border flex flex-col gap-2 border-t py-4 first:border-t-0">
      <p className="text-foreground text-lg font-bold">Go-live date</p>
      <p className="text-muted-foreground text-base">
        {s.go_live_date
          ? `Absence alerts count Sundays from ${s.go_live_date}, and earlier Sundays only if their attendance was filled in.`
          : "Not set: every Sunday with a service counts for absence alerts."}
      </p>
      {canEdit && (
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate({ go_live_date: draft || null });
          }}
        >
          <label htmlFor={id} className="flex flex-col gap-1">
            <span className="text-foreground text-base font-bold">First Sunday on the app</span>
            <input
              id={id}
              type="date"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              className="border-border bg-surface text-foreground focus-visible:border-primary min-h-12 rounded-xl border-2 px-4 text-lg"
            />
          </label>
          <Button type="submit" size="touch" disabled={save.isPending}>
            Save date
          </Button>
          {s.go_live_date && (
            <Button
              type="button"
              variant="ghost"
              size="touch"
              disabled={save.isPending}
              onClick={() => {
                setDraft("");
                save.mutate({ go_live_date: null });
              }}
            >
              Clear
            </Button>
          )}
        </form>
      )}
      <FormError
        message={
          save.error instanceof ApiError ? save.error.message : save.error ? "Not saved." : null
        }
      />
    </li>
  );
}

/** Settings → Automatic rules (PRD 5.12, mockup "Settings, users & roles"). */
export function AutomaticRulesCard() {
  const { me } = useAuth();
  const settings = useChurchSettings();
  const canEdit = hasAny(me, ["settings.manage", "settings.rules"]); // R-39
  const s = settings.data;
  if (!s) return null;
  return (
    <SectionCard id="rules" title="Automatic rules">
      <ul>
        {RULES.map((r) => (
          <RuleRow key={r.switchKey} rule={r} s={s} canEdit={canEdit} />
        ))}
      </ul>
      <div className="border-border border-t pt-4">
        <h3 className="text-foreground text-lg font-bold">Attendance</h3>
        <ul aria-label="Attendance settings">
          <GoLive s={s} canEdit={canEdit} />
          {ATTENDANCE_NUMBERS.map((item) => (
            <NumberSetting key={item.key} item={item} s={s} canEdit={canEdit} />
          ))}
        </ul>
      </div>
      {canEdit && <Recipients s={s} />}
    </SectionCard>
  );
}
