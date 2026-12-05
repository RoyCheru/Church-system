"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Camera, ChevronRight, FileSpreadsheet } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { FormError, Notice } from "@/components/church/form";
import { PageHeader } from "@/components/church/page-header";
import { SectionCard } from "@/components/church/section-card";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { ImportStatusBadge, RequireImport } from "@/components/imports/shared";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import type { ImportBatchInfo, ImportView } from "@/lib/api/types";
import { plural, sourceLabel } from "@/lib/imports";
import { formatDate } from "@/lib/members";
import { qk, useImportHistory } from "@/lib/queries";

function time(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-KE", {
    hour: "numeric",
    minute: "2-digit",
    timeZone: "Africa/Nairobi",
  });
}

function countsLine(b: ImportBatchInfo): string {
  const c = b.counts;
  if (b.status === "undone")
    return `Undone · ${plural(c.removed ?? 0, "person", "people")} removed${c.kept ? `, ${c.kept} kept` : ""}`;
  if (b.status !== "completed") return sourceLabel(b);
  const parts = [`${plural(c.created ?? 0, "person", "people")} added`];
  if (c.merged) parts.push(`${c.merged} updated`);
  if (c.skipped) parts.push(`${c.skipped} skipped`);
  return parts.join(" · ");
}

function HistoryRow({ b }: { b: ImportBatchInfo }) {
  const qc = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const undo = useMutation({
    mutationFn: () => api<ImportView>(`/api/v1/imports/${b.id}/undo`, { method: "POST" }),
    onSuccess: (view) => {
      setConfirming(false);
      const u = view.undo;
      setMessage(
        u && u.kept.length > 0
          ? `Removed ${u.removed}. Kept ${u.kept.map((k) => k.full_name).join(", ")} because they were changed after the import.`
          : `Removed ${plural(u?.removed ?? 0, "person", "people")}.`,
      );
      void qc.invalidateQueries({ queryKey: qk.imports });
      void qc.invalidateQueries({ queryKey: qk.members });
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "Could not undo."),
  });
  const open = b.status === "reading" || b.status === "review";
  const Icon = b.source === "image" ? Camera : FileSpreadsheet;
  return (
    <li className="border-border flex flex-col gap-2 border-t py-3 first:border-t-0">
      <div className="flex items-start gap-3">
        <span
          aria-hidden="true"
          className="bg-primary-soft text-primary flex size-12 shrink-0 items-center justify-center rounded-xl"
        >
          <Icon className="size-6" />
        </span>
        <Link
          href={`/members/import/${b.id}`}
          className="flex min-w-0 flex-1 flex-col gap-0.5 hover:underline"
        >
          <span className="flex flex-wrap items-center gap-2 text-lg font-bold">
            {b.source === "image" ? "Paper register" : (b.filename ?? "Spreadsheet")}
            <ImportStatusBadge status={b.status} />
          </span>
          <span className="text-muted-foreground text-base">{countsLine(b)}</span>
          <span className="text-muted-foreground text-sm">
            {formatDate(b.created_at)} · {b.uploaded_by ?? "Someone"}
          </span>
        </Link>
        {open && (
          <Link
            href={`/members/import/${b.id}`}
            className="bg-primary text-primary-foreground flex min-h-12 items-center rounded-xl px-4 text-base font-bold"
          >
            Review
          </Link>
        )}
      </div>
      {b.can_undo && !confirming && (
        <Button
          variant="outline"
          size="touch"
          className="self-start"
          onClick={() => setConfirming(true)}
        >
          Undo this import
          {b.undo_until && <span className="font-normal"> (until {time(b.undo_until)})</span>}
        </Button>
      )}
      {confirming && (
        <div className="flex flex-col gap-2">
          <Notice tone="warning">
            This removes the people this import added. Anyone changed since then is kept.
          </Notice>
          <div className="flex flex-wrap gap-2">
            <Button
              variant="danger"
              size="touch"
              disabled={undo.isPending}
              onClick={() => undo.mutate()}
            >
              Yes, undo the import
            </Button>
            <Button variant="outline" size="touch" onClick={() => setConfirming(false)}>
              Cancel
            </Button>
          </div>
        </div>
      )}
      {message && <Notice tone="success">{message}</Notice>}
      <FormError message={error} />
    </li>
  );
}

function Choice({
  href,
  icon: Icon,
  title,
  text,
}: {
  href: string;
  icon: typeof Camera;
  title: string;
  text: string;
}) {
  return (
    <Link
      href={href}
      className="border-border bg-surface hover:border-primary flex min-h-24 items-center gap-4 rounded-2xl border-2 p-4 shadow-sm"
    >
      <span
        aria-hidden="true"
        className="bg-accent text-accent-foreground flex size-14 shrink-0 items-center justify-center rounded-2xl"
      >
        <Icon className="size-7" />
      </span>
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="text-xl font-bold">{title}</span>
        <span className="text-muted-foreground text-base">{text}</span>
      </span>
      <ChevronRight className="text-muted-foreground size-6 shrink-0" aria-hidden="true" />
    </Link>
  );
}

export default function ImportHubPage() {
  const history = useImportHistory();
  return (
    <RequireImport>
      <PageHeader
        title="Import members"
        subtitle="Bring in people from paper registers or spreadsheets. Nothing is saved until you review it."
        backHref="/members"
      />
      <div className="flex flex-col gap-5">
        <div className="grid gap-3 md:grid-cols-2">
          <Choice
            href="/members/import/photo"
            icon={Camera}
            title="Scan paper register"
            text="Take photos of the pages. We read the names for you to check."
          />
          <Choice
            href="/members/import/sheet"
            icon={FileSpreadsheet}
            title="Import Excel / CSV"
            text="Upload a list. We match the columns for you to check."
          />
        </div>
        {history.isLoading ? (
          <SectionCardSkeleton rows={3} />
        ) : (
          <SectionCard title="Past imports" id="import-history">
            {history.data && history.data.items.length > 0 ? (
              <ul aria-label="Past imports">
                {history.data.items.map((b) => (
                  <HistoryRow key={b.id} b={b} />
                ))}
              </ul>
            ) : (
              <p className="text-muted-foreground text-base">No imports yet.</p>
            )}
            <p className="text-muted-foreground text-sm">
              An import can be undone for 24 hours after it is saved.
            </p>
          </SectionCard>
        )}
      </div>
    </RequireImport>
  );
}
