"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";

import { Field, FormError, TextInput } from "@/components/church/form";
import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";
import { SectionCard } from "@/components/church/section-card";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-provider";
import { hasAny } from "@/lib/auth/permissions";
import { composeUnits } from "@/lib/messages/format";
import { mk, useTemplates } from "@/lib/messages/queries";
import type { Template } from "@/lib/messages/types";

const AUTO_LABEL: Record<Template["kind"], string | null> = {
  custom: null,
  welcome: "Used for the automatic welcome SMS",
  birthday: "Used for the automatic birthday SMS",
  child_birthday: "Used for the child birthday SMS (to the parent)",
  event_reminder: "Used for event reminders",
  we_missed_you: "Used for the automatic “we missed you” SMS",
};

function TemplateForm({ initial, onDone }: { initial?: Template; onDone: () => void }) {
  const qc = useQueryClient();
  const [name, setName] = useState(initial?.name ?? "");
  const [body, setBody] = useState(initial?.body ?? "");
  const save = useMutation({
    mutationFn: () =>
      initial
        ? api(`/api/v1/message-templates/${initial.id}`, { method: "PATCH", json: { name, body } })
        : api("/api/v1/message-templates", { method: "POST", json: { name, body } }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: mk.templates });
      onDone();
    },
  });
  const remove = useMutation({
    mutationFn: () => api(`/api/v1/message-templates/${initial?.id}`, { method: "DELETE" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: mk.templates });
      onDone();
    },
  });
  const err = save.error instanceof ApiError ? save.error : null;
  const u = composeUnits(body);
  return (
    <form
      aria-label={initial ? `Edit ${initial.name}` : "New template"}
      className="border-border bg-muted/40 flex flex-col gap-4 rounded-xl border-2 p-4"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <Field label="Name" error={err?.fields.name}>
        {(p) => (
          <TextInput {...p} value={name} maxLength={80} onChange={(e) => setName(e.target.value)} />
        )}
      </Field>
      <label className="flex flex-col gap-2">
        <span className="text-foreground text-base font-bold">Message</span>
        <textarea
          value={body}
          maxLength={1000}
          rows={4}
          onChange={(e) => setBody(e.target.value)}
          className="border-border bg-surface text-foreground focus-visible:border-primary min-h-28 w-full rounded-xl border-2 px-4 py-3 text-base"
        />
        <span className="text-muted-foreground text-sm">
          {"{first_name}"}, {"{church}"}, {"{event}"}, {"{date}"}, {"{time}"} and {"{child_name}"}{" "}
          are filled in. {u.chars} chars · {u.units} SMS with the opt-out line.
        </span>
      </label>
      <FormError message={err?.message ?? (remove.error ? "Could not delete." : null)} />
      <div className="flex flex-wrap gap-2">
        <Button
          type="submit"
          size="lg"
          className="min-h-12 px-5 text-base font-bold"
          disabled={save.isPending}
        >
          Save
        </Button>
        <Button
          type="button"
          variant="ghost"
          size="lg"
          className="min-h-12 px-5 text-base"
          onClick={onDone}
        >
          Cancel
        </Button>
        {initial && initial.kind === "custom" && (
          <Button
            type="button"
            variant="ghost"
            size="lg"
            className="text-error ml-auto min-h-12 px-5 text-base"
            disabled={remove.isPending}
            onClick={() => {
              if (window.confirm(`Delete the template “${initial.name}”?`)) remove.mutate();
            }}
          >
            Delete
          </Button>
        )}
      </div>
    </form>
  );
}

export default function TemplatesPage() {
  const { me } = useAuth();
  const canManage = hasAny(me, ["messages.templates.manage"]);
  const templates = useTemplates(canManage);
  const [editing, setEditing] = useState<string | null>(null);

  return (
    <RequireNav nav="messages">
      <PageHeader title="Message templates" backHref="/messages" />
      {!canManage ? (
        <FormError message="You can't change templates." />
      ) : (
        <SectionCard
          title="Templates"
          subtitle="Ready-made messages to start from."
          action={
            editing !== "new" ? (
              <Button
                size="lg"
                className="min-h-12 gap-2 px-4 text-base font-bold"
                onClick={() => setEditing("new")}
              >
                <Plus className="size-5" aria-hidden="true" /> New
              </Button>
            ) : undefined
          }
        >
          {editing === "new" && <TemplateForm onDone={() => setEditing(null)} />}
          {!templates.data && <SectionCardSkeleton rows={3} />}
          <ul className="divide-border flex flex-col divide-y" aria-label="Templates">
            {templates.data?.items.map((t) =>
              editing === t.id ? (
                <li key={t.id} className="py-3">
                  <TemplateForm initial={t} onDone={() => setEditing(null)} />
                </li>
              ) : (
                <li key={t.id} className="flex items-start justify-between gap-3 py-3">
                  <span className="flex min-w-0 flex-col gap-1">
                    <span className="text-foreground text-lg font-bold">{t.name}</span>
                    <span className="text-foreground text-base">{t.body}</span>
                    {AUTO_LABEL[t.kind] && (
                      <span className="text-muted-foreground text-sm">{AUTO_LABEL[t.kind]}</span>
                    )}
                  </span>
                  <Button
                    variant="outline"
                    size="lg"
                    className="min-h-12 shrink-0 px-4 text-base font-bold"
                    onClick={() => setEditing(t.id)}
                  >
                    Edit
                  </Button>
                </li>
              ),
            )}
          </ul>
        </SectionCard>
      )}
    </RequireNav>
  );
}
