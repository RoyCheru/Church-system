"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";

import { FormError, Notice, SelectInput, Switch } from "@/components/church/form";
import { SectionCard } from "@/components/church/section-card";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import { plural } from "@/lib/dashboard/format";
import { ReviewRecipients } from "@/components/messages/review-recipients";
import { SKIP_LABEL, composeUnits, insertAt, kes, when, withLeftOut } from "@/lib/messages/format";
import {
  mk,
  useAudiences,
  useGatewayStatus,
  usePreview,
  useTemplates,
} from "@/lib/messages/queries";
import type { Audience, AudienceChip, Message, SkipReason } from "@/lib/messages/types";
import { cn } from "@/lib/utils";

const VARIABLES = ["{first_name}", "{event}"] as const;

function chipKey(a: Audience): string {
  return a.kind === "department" ? `department:${a.department_id}` : a.kind;
}

function Chip({
  on,
  onClick,
  children,
}: {
  on: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      aria-pressed={on}
      onClick={onClick}
      className={cn(
        "min-h-12 shrink-0 rounded-full border-2 px-5 text-base font-bold",
        on
          ? "border-primary bg-primary text-primary-foreground"
          : "border-border bg-surface text-primary",
      )}
    >
      {children}
    </button>
  );
}

/** Local "YYYY-MM-DDTHH:mm" for <input type="datetime-local">, one hour from now. */
function defaultLater(): string {
  const d = new Date(Date.now() + 60 * 60 * 1000);
  d.setMinutes(0, 0, 0);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function ComposeCard({ onSent }: { onSent?: (m: Message) => void }) {
  const qc = useQueryClient();
  const audiences = useAudiences();
  const templates = useTemplates();
  const phone = useGatewayStatus();
  const [audience, setAudience] = useState<Audience | null>(null);
  const [leftOut, setLeftOut] = useState<Set<string>>(() => new Set());
  const sending = audience ? withLeftOut(audience, leftOut) : null;
  const [templateId, setTemplateId] = useState<string | null>(null);
  const [body, setBody] = useState("");
  const [later, setLater] = useState(false);
  const [at, setAt] = useState(defaultLater);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  const preview = usePreview(sending, body.trim() || "Hello", !!audience);
  const units = composeUnits(body);
  const offline = phone.data ? !phone.data.healthy : false;

  const fixed = audiences.data?.fixed ?? [];
  const depts = audiences.data?.departments ?? [];
  const topDepts = depts.filter((d) => !d.parent_id);
  const current = audience ? chipKey(audience) : null;
  const pick = (c: AudienceChip) => {
    setLeftOut(new Set()); // a new audience starts with everyone ticked
    setAudience(
      c.kind === "department"
        ? { kind: "department", department_id: c.department_id }
        : { kind: c.kind },
    );
  };

  const send = useMutation({
    mutationFn: () =>
      api<Message>("/api/v1/messages", {
        method: "POST",
        json: {
          audience: sending,
          body: body.trim(),
          template_id: templateId,
          schedule_at: later ? new Date(at).toISOString() : null,
        },
      }),
    onSuccess: (m) => {
      void qc.invalidateQueries({ queryKey: mk.all });
      setDone(
        m.status === "scheduled" && m.scheduled_for
          ? `Scheduled for ${when(m.scheduled_for)}.`
          : `Sending to ${plural(m.counts.total, "person", "people")}. The church phone sends one every few seconds.`,
      );
      setBody("");
      setTemplateId(null);
      setLater(false);
      setLeftOut(new Set());
      onSent?.(m);
    },
    onError: (e) => {
      setError(e instanceof ApiError ? e.message : "Could not send. Please try again.");
      void qc.invalidateQueries({ queryKey: mk.status });
    },
  });

  const reach = preview.data?.recipients ?? 0;
  const skipped = Object.entries(preview.data?.skipped ?? {}) as [SkipReason, number][];
  const insert = (token: string) => {
    const el = box.current;
    const [text, caret] = insertAt(body, el ? el.selectionStart : null, token);
    setBody(text);
    requestAnimationFrame(() => {
      el?.focus();
      el?.setSelectionRange(caret, caret);
    });
  };

  return (
    <SectionCard id="new-message" title="New message">
      <form
        aria-label="New message"
        className="flex flex-col gap-5"
        onSubmit={(e) => {
          e.preventDefault();
          setError(null);
          setDone(null);
          if (!audience) return setError("Choose who to send to.");
          if (!body.trim()) return setError("Write the message.");
          if (!later && offline)
            return setError(
              `${phone.data?.message ?? "The church phone is offline."} Schedule the message instead.`,
            );
          if (later && new Date(at).getTime() < Date.now())
            return setError("Choose a time in the future.");
          send.mutate();
        }}
      >
        <div className="flex flex-col gap-2">
          <p className="text-muted-foreground text-base font-bold">Send to</p>
          <div role="group" aria-label="Send to" className="flex flex-wrap gap-2">
            {fixed.map((c) => (
              <Chip key={c.kind} on={current === c.kind} onClick={() => pick(c)}>
                {c.label} {c.count}
              </Chip>
            ))}
            {topDepts.slice(0, 4).map((c) => (
              <Chip
                key={c.department_id}
                on={current === `department:${c.department_id}`}
                onClick={() => pick(c)}
              >
                {c.label} {c.count}
              </Chip>
            ))}
          </div>
          {depts.length > 0 && (
            <SelectInput
              aria-label="Or choose a department"
              value={audience?.kind === "department" ? (audience.department_id ?? "") : ""}
              onChange={(e) => {
                const c = depts.find((d) => d.department_id === e.target.value);
                if (c) pick(c);
              }}
            >
              <option value="">Or choose a department…</option>
              {depts.map((d) => (
                <option key={d.department_id} value={d.department_id}>
                  {d.parent_id ? "— " : ""}
                  {d.label} ({d.count})
                </option>
              ))}
            </SelectInput>
          )}
        </div>

        {(templates.data?.items.length ?? 0) > 0 && (
          <div className="flex flex-col gap-2">
            <p className="text-muted-foreground text-base font-bold">Template</p>
            <div
              role="group"
              aria-label="Template"
              className="-mx-1 flex gap-2 overflow-x-auto px-1 pb-1"
            >
              {templates.data?.items.map((t) => (
                <Chip
                  key={t.id}
                  on={templateId === t.id}
                  onClick={() => {
                    setTemplateId(t.id);
                    setBody(t.body);
                  }}
                >
                  {t.name}
                </Chip>
              ))}
            </div>
          </div>
        )}

        <label className="flex flex-col gap-2">
          <span className="text-muted-foreground text-base font-bold">Message</span>
          <textarea
            ref={box}
            value={body}
            maxLength={1000}
            rows={5}
            onChange={(e) => setBody(e.target.value)}
            placeholder="Hello {first_name}, …"
            className="border-border bg-surface text-foreground focus-visible:border-primary min-h-36 w-full rounded-xl border-2 px-4 py-3 text-lg"
          />
        </label>
        <div className="-mt-3 flex flex-wrap items-center justify-between gap-2 text-base">
          <span className="text-muted-foreground flex items-center gap-1">
            Insert:
            {VARIABLES.map((v) => (
              <button
                key={v}
                type="button"
                onClick={() => insert(v)}
                className="text-primary min-h-12 px-1 font-bold hover:underline"
              >
                {v}
              </button>
            ))}
          </span>
          <span className="text-muted-foreground" aria-live="polite">
            {units.chars} chars · {plural(units.units, "SMS", "SMS")}
          </span>
        </div>
        <p className="text-muted-foreground -mt-3 text-sm">
          &ldquo;Reply STOP to opt out.&rdquo; is added to every message and counted.
          {units.unicode && " Emoji or special letters make each SMS shorter (70 characters)."}
        </p>

        <div className="bg-muted/60 flex flex-col gap-3 rounded-xl p-4">
          <div className="flex items-center justify-between gap-3">
            <span className="flex flex-col">
              <span className="text-foreground text-lg font-bold">Schedule for later</span>
              <span className="text-muted-foreground text-base">
                {later && at ? when(new Date(at).toISOString()) : "Send now"}
              </span>
            </span>
            <Switch checked={later} onChange={setLater} label="Schedule for later" />
          </div>
          {later && (
            <input
              type="datetime-local"
              aria-label="Date and time"
              value={at}
              onChange={(e) => setAt(e.target.value)}
              className="border-border bg-surface text-foreground min-h-12 rounded-xl border-2 px-4 text-base"
            />
          )}
        </div>

        {offline && !later && (
          <Notice tone="warning">
            The church phone is offline, so &ldquo;Send now&rdquo; is not available. Schedule the
            message and it goes out when the phone is back.
          </Notice>
        )}

        <div className="border-border flex flex-col gap-1 border-t pt-4">
          <div className="flex items-center justify-between gap-3 text-lg">
            <span>
              <strong>{audience ? reach : "–"}</strong> recipients
            </span>
            <span>
              Est. cost{" "}
              <strong>
                {preview.data && preview.data.rate_cents > 0
                  ? kes(reach * units.units * preview.data.rate_cents)
                  : "—"}
              </strong>
            </span>
          </div>
          {skipped.length > 0 && (
            <p className="text-muted-foreground text-base">
              Not sent to {skipped.map(([k, n]) => `${n} who ${SKIP_LABEL[k]}`).join(", ")}.
            </p>
          )}
          {audience && (
            <ReviewRecipients audience={audience} leftOut={leftOut} onChange={setLeftOut} />
          )}
        </div>

        <FormError message={error} />
        {done && <Notice tone="success">{done}</Notice>}
        <Button
          type="submit"
          size="lg"
          className="min-h-14 w-full rounded-2xl text-lg font-bold"
          disabled={send.isPending || (!later && offline)}
        >
          {later ? "Schedule" : "Send"} for {audience ? plural(reach, "person", "people") : "…"}
        </Button>
      </form>
    </SectionCard>
  );
}
