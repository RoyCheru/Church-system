"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Loader2, RotateCcw } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { FormError, Notice, SelectInput } from "@/components/church/form";
import { PageHeader } from "@/components/church/page-header";
import { SectionCard } from "@/components/church/section-card";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { RowCard, RowTable, type PatchRow } from "@/components/imports/review-rows";
import { RequireImport, StepBar } from "@/components/imports/shared";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import type { ImportPageView, ImportView, RowPatch } from "@/lib/api/types";
import {
  bottomLine,
  categoryLine,
  currentStep,
  filterRows,
  importButtonLabel,
  pendingPages,
  plural,
  sourceLabel,
  type RowFilter,
} from "@/lib/imports";
import { qk, useImport } from "@/lib/queries";
import { cn } from "@/lib/utils";

const SHOW = 40;

function useImportMutation(id: string, onError: (m: string) => void) {
  const qc = useQueryClient();
  return (path: string, init: { method: string; json?: unknown } = { method: "POST" }) =>
    api<ImportView>(`/api/v1/imports/${id}${path}`, init)
      .then((view) => {
        qc.setQueryData(qk.importBatch(id), view);
        return view;
      })
      .catch((e: unknown) => {
        onError(e instanceof ApiError ? e.message : "Could not save the change.");
        throw e;
      });
}

/** Reads pending pages one request at a time (ADR-034) and shows progress. */
function usePageReader(view: ImportView | undefined, call: ReturnType<typeof useImportMutation>) {
  const running = useRef(false);
  const [current, setCurrent] = useState<number | null>(null);
  const [stopped, setStopped] = useState<string | null>(null);
  const pending = view ? pendingPages(view.pages) : [];
  const shouldRun = view?.batch.status === "reading" && pending.length > 0 && !stopped;

  useEffect(() => {
    if (!shouldRun || running.current) return;
    running.current = true;
    void (async () => {
      for (const n of pending) {
        setCurrent(n);
        try {
          await call(`/pages/${n}/read`);
        } catch (e) {
          setStopped(e instanceof ApiError ? e.message : "Reading stopped.");
          break;
        }
      }
      setCurrent(null);
      running.current = false;
    })();
    // pending is derived from view; re-running is guarded by `running`.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shouldRun]);

  return { current, stopped, total: view?.pages.length ?? 0 };
}

function SummaryTiles({ view }: { view: ImportView }) {
  const s = view.summary;
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-6">
      <div className="bg-primary text-primary-foreground col-span-2 flex flex-col rounded-2xl p-4">
        <span className="text-4xl font-bold">{s.rows}</span>
        <span className="text-lg">people found</span>
        <span className="text-accent text-base font-bold lg:hidden">{categoryLine(s)}</span>
      </div>
      {(
        [
          ["men", s.men],
          ["women", s.women],
          ["children", s.children],
        ] as const
      ).map(([label, n]) => (
        <div
          key={label}
          className="border-border bg-surface hidden flex-col rounded-2xl border p-4 lg:flex"
        >
          <span className="text-primary text-4xl font-bold">{n}</span>
          <span className="text-muted-foreground text-lg">{label}</span>
        </div>
      ))}
      <div
        className={cn(
          "flex flex-col rounded-2xl border-2 p-4",
          s.need_review > 0
            ? "border-warning/40 bg-warning-soft text-warning"
            : "border-success/40 bg-success-soft text-success",
        )}
      >
        <span className="text-4xl font-bold">{s.need_review}</span>
        <span className="text-lg">need review</span>
      </div>
      {s.duplicates > 0 && (
        <div className="border-error/40 bg-error-soft text-error flex flex-col rounded-2xl border-2 p-4 lg:col-span-6">
          <span className="text-4xl font-bold">{s.duplicates}</span>
          <span className="text-lg">{s.duplicates === 1 ? "duplicate" : "duplicates"}</span>
        </div>
      )}
    </div>
  );
}

function PagesPanel({
  pages,
  editable,
  onRetry,
  retrying,
}: {
  pages: ImportPageView[];
  editable: boolean;
  onRetry: (n: number) => void;
  retrying: boolean;
}) {
  return (
    <SectionCard title="Original pages" id="pages">
      <ul className="flex gap-3 overflow-x-auto 2xl:grid 2xl:grid-cols-1">
        {pages.map((p) => (
          <li key={p.page_no} className="flex w-24 shrink-0 flex-col gap-1 2xl:w-auto">
            <a
              href={p.image_url}
              target="_blank"
              rel="noreferrer"
              className={cn(
                "block overflow-hidden rounded-xl border-2",
                p.status === "failed" ? "border-error" : "border-border hover:border-accent",
              )}
            >
              {/* eslint-disable-next-line @next/next/no-img-element -- short-lived signed URL */}
              <img
                src={p.thumb_url}
                alt={`Page ${p.page_no} photo`}
                className="aspect-[3/4] w-full object-cover"
              />
            </a>
            <span className="text-sm font-bold">
              Page {p.page_no}
              <span className="hidden 2xl:inline">
                {p.headings.length > 0 && ` · ${p.headings.join(" / ")}`}
              </span>
            </span>
            {p.status === "pending" && (
              <span className="text-muted-foreground text-sm">Waiting to be read</span>
            )}
            {p.status === "failed" && (
              <>
                <span className="text-error text-sm font-bold">{p.error}</span>
                {editable && p.can_retry && (
                  <Button
                    variant="outline"
                    size="touch"
                    disabled={retrying}
                    onClick={() => onRetry(p.page_no)}
                  >
                    <RotateCcw className="size-4" aria-hidden="true" /> Try again
                  </Button>
                )}
              </>
            )}
          </li>
        ))}
      </ul>
      <p className="text-muted-foreground hidden text-sm 2xl:block">
        Open a page to compare it with the rows.
      </p>
    </SectionCard>
  );
}

function MappingPanel({
  view,
  onApply,
  busy,
}: {
  view: ImportView;
  onApply: (columns: Record<string, string>) => void;
  busy: boolean;
}) {
  const mapping = view.mapping;
  const [cols, setCols] = useState<Record<string, string>>(() =>
    Object.fromEntries((mapping?.columns ?? []).map((c) => [String(c.index), c.field])),
  );
  const [open, setOpen] = useState(view.rows.length === 0);
  if (!mapping) return null;
  const changed = mapping.columns.some((c) => cols[String(c.index)] !== c.field);
  return (
    <SectionCard
      title="Columns"
      subtitle={open ? undefined : "We matched your columns. Check them if names look wrong."}
      action={
        <Button
          variant="outline"
          size="touch"
          onClick={() => setOpen((o) => !o)}
          aria-expanded={open}
        >
          {open ? "Hide" : "Check columns"}
        </Button>
      }
    >
      {open && (
        <div className="flex flex-col gap-3">
          {view.rows.length === 0 && (
            <Notice tone="warning">
              We couldn&apos;t find a name column. Choose which column holds the names.
            </Notice>
          )}
          <ul className="grid gap-3 md:grid-cols-2">
            {mapping.columns.map((c) => (
              <li
                key={c.index}
                className="border-border flex flex-col gap-1.5 rounded-xl border p-3"
              >
                <label htmlFor={`col-${c.index}`} className="text-base font-bold">
                  {c.header || `Column ${c.index + 1}`}
                </label>
                <span className="text-muted-foreground truncate text-sm">
                  {c.samples.length ? c.samples.join(" · ") : "(empty)"}
                </span>
                <SelectInput
                  id={`col-${c.index}`}
                  value={cols[String(c.index)]}
                  onChange={(e) =>
                    setCols((all) => ({ ...all, [String(c.index)]: e.target.value }))
                  }
                >
                  <option value="ignore">Don&apos;t import</option>
                  {mapping.fields.map((f) => (
                    <option key={f.key} value={f.key}>
                      {f.label}
                    </option>
                  ))}
                </SelectInput>
              </li>
            ))}
          </ul>
          {changed && (
            <div className="flex flex-col gap-2">
              <p className="text-muted-foreground text-base">
                Applying the columns reads the file again; changes made to rows are lost.
              </p>
              <Button
                size="touch"
                className="self-start"
                disabled={busy}
                onClick={() => onApply(cols)}
              >
                Apply columns
              </Button>
            </div>
          )}
        </div>
      )}
    </SectionCard>
  );
}

function Done({ view, onUndo, busy }: { view: ImportView; onUndo: () => void; busy: boolean }) {
  const b = view.batch;
  const [confirm, setConfirm] = useState(false);
  if (b.status === "undone") {
    const u = view.undo;
    return (
      <Notice tone="neutral">
        This import was undone.
        {u && ` Removed ${plural(u.removed, "person", "people")}.`}
        {u &&
          u.kept.length > 0 &&
          ` Kept ${u.kept.map((k) => k.full_name).join(", ")} because they were changed after the import.`}
      </Notice>
    );
  }
  if (b.status === "cancelled") return <Notice tone="neutral">This import was discarded.</Notice>;
  const c = b.counts;
  return (
    <div className="border-success/40 bg-success-soft flex flex-col gap-3 rounded-2xl border-2 p-4">
      <p className="text-success text-xl font-bold">
        {plural(c.created ?? 0, "person", "people")} added
        {c.merged ? `, ${c.merged} updated` : ""}.
      </p>
      <div className="flex flex-wrap gap-2">
        <Link
          href="/members"
          className="bg-primary text-primary-foreground flex min-h-12 items-center rounded-xl px-5 text-base font-bold"
        >
          Go to Members
        </Link>
        {b.can_undo && !confirm && (
          <Button variant="outline" size="touch" onClick={() => setConfirm(true)}>
            Undo this import
          </Button>
        )}
        {confirm && (
          <Button variant="danger" size="touch" disabled={busy} onClick={onUndo}>
            Yes, remove the people it added
          </Button>
        )}
      </div>
      <p className="text-muted-foreground text-sm">
        Undo is possible for 24 hours. Anyone changed since the import is kept.
      </p>
    </div>
  );
}

export default function ImportReviewPage() {
  const { id } = useParams<{ id: string }>();
  const query = useImport(id);
  const view = query.data;
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<RowFilter>("all");
  const [showAll, setShowAll] = useState(false);
  const [busy, setBusy] = useState(false);
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  const qc = useQueryClient();
  const call = useImportMutation(id, setError);
  const reader = usePageReader(view, call);

  const run = (path: string, init?: { method: string; json?: unknown }) => {
    setError(null);
    setBusy(true);
    return call(path, init)
      .catch(() => undefined)
      .finally(() => {
        setBusy(false);
        void qc.invalidateQueries({ queryKey: qk.imports });
      });
  };
  const patchRow = useMutation({
    mutationFn: ({ rowId, patch }: { rowId: string; patch: RowPatch }) =>
      call(`/rows/${rowId}`, { method: "PATCH", json: patch }),
  });
  const onPatch: PatchRow = (row, patch) => {
    setError(null);
    patchRow.mutate({ rowId: row.id, patch });
  };

  if (query.isLoading) {
    return (
      <RequireImport>
        <SectionCardSkeleton rows={6} />
      </RequireImport>
    );
  }
  if (query.error || !view) {
    return (
      <RequireImport>
        <p role="alert" className="text-lg font-bold">
          {query.error instanceof ApiError && query.error.status === 404
            ? "This import was not found."
            : "Could not load this import."}
        </p>
      </RequireImport>
    );
  }

  const b = view.batch;
  const s = view.summary;
  const editable = b.status === "reading" || b.status === "review";
  const rows = filterRows(view.rows, filter);
  const shown = showAll ? rows : rows.slice(0, SHOW);
  const chips: [RowFilter, string][] = [
    ["all", `All ${s.rows}`],
    ["review", `Needs review ${s.need_review}`],
    ["duplicates", `Duplicates ${s.duplicates}`],
  ];

  return (
    <RequireImport>
      <PageHeader
        title="Review import"
        subtitle={`${sourceLabel(b)}${b.uploaded_by ? ` · uploaded by ${b.uploaded_by}` : ""}`}
        backHref="/members/import"
      />
      <div className={cn("flex flex-col gap-5", editable && "pb-36 lg:pb-28")}>
        <StepBar current={currentStep(b)} />
        {!editable && <Done view={view} onUndo={() => void run("/undo")} busy={busy} />}

        {reader.current !== null && (
          <div
            role="status"
            className="bg-primary-soft text-primary flex items-center gap-3 rounded-2xl p-4 text-lg font-bold"
          >
            <Loader2 className="size-6 animate-spin" aria-hidden="true" />
            Reading page {reader.current} of {reader.total}…
          </div>
        )}
        {reader.stopped && <Notice tone="warning">{reader.stopped}</Notice>}
        {s.pages_failed > 0 && editable && (
          <Notice tone="warning">
            {plural(s.pages_failed, "page")} could not be read. Try again, or type those names in by
            hand later. Rows already read can still be imported.
          </Notice>
        )}
        {b.notes.map((n) => (
          <Notice key={n}>{n}</Notice>
        ))}
        {b.options.department && (
          <p className="text-muted-foreground text-base">
            Everyone will also be added to <strong>{b.options.department.name}</strong>
            {b.options.status === "visitor" ? " as visitors." : "."}
          </p>
        )}

        <div className={cn("grid gap-5", view.pages.length > 0 && "2xl:grid-cols-[14rem_1fr]")}>
          {view.pages.length > 0 && (
            <PagesPanel
              pages={view.pages}
              editable={editable}
              retrying={busy || reader.current !== null}
              onRetry={(n) => void run(`/pages/${n}/read`)}
            />
          )}
          <div className="flex min-w-0 flex-col gap-5">
            <SummaryTiles view={view} />
            {editable && view.mapping && (
              <MappingPanel
                key={JSON.stringify(view.mapping.columns.map((c) => c.field))}
                view={view}
                busy={busy}
                onApply={(columns) =>
                  void run("/mapping", {
                    method: "PUT",
                    json: { columns, header_row: view.mapping?.header_row },
                  })
                }
              />
            )}

            <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Show rows">
              {chips.map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  aria-pressed={filter === key}
                  onClick={() => {
                    setFilter(key);
                    setShowAll(false);
                  }}
                  className={cn(
                    "min-h-12 rounded-full border-2 px-5 text-base font-bold",
                    filter === key
                      ? "bg-primary text-primary-foreground border-primary"
                      : "border-border bg-surface text-primary",
                  )}
                >
                  {label}
                </button>
              ))}
              {editable && s.duplicates > 0 && s.duplicates_skipped < s.duplicates && (
                <Button
                  variant="ghost"
                  size="touch"
                  disabled={busy}
                  onClick={() => void run("/skip-duplicates")}
                >
                  Skip duplicates
                </Button>
              )}
              {editable && (
                <span className="text-muted-foreground ml-auto hidden text-sm lg:inline">
                  Click any cell to edit
                </span>
              )}
            </div>

            {rows.length === 0 ? (
              <p className="text-muted-foreground text-base">
                {filter === "all" ? "No people found yet." : "Nothing here."}
              </p>
            ) : (
              <>
                <ul aria-label="Imported rows" className="flex flex-col gap-3 lg:hidden">
                  {shown.map((r) => (
                    <RowCard key={r.id} row={r} editable={editable} onPatch={onPatch} />
                  ))}
                </ul>
                <div className="border-border bg-surface hidden overflow-hidden rounded-2xl border lg:block">
                  <RowTable rows={shown} editable={editable} onPatch={onPatch} />
                </div>
                {rows.length > shown.length && (
                  <p className="text-muted-foreground text-base">
                    Showing {shown.length} of {rows.length} ·{" "}
                    <button
                      type="button"
                      className="text-primary min-h-12 font-bold underline"
                      onClick={() => setShowAll(true)}
                    >
                      Show all
                    </button>
                  </p>
                )}
              </>
            )}
            {editable && (
              <div className="flex flex-col gap-2">
                {confirmDiscard ? (
                  <div className="flex flex-wrap gap-2">
                    <Button
                      variant="danger"
                      size="touch"
                      disabled={busy}
                      onClick={() => void run("/cancel")}
                    >
                      Yes, discard it
                    </Button>
                    <Button variant="outline" size="touch" onClick={() => setConfirmDiscard(false)}>
                      Keep reviewing
                    </Button>
                  </div>
                ) : (
                  <Button
                    variant="ghost"
                    size="touch"
                    className="text-error self-start"
                    onClick={() => setConfirmDiscard(true)}
                  >
                    Discard this import
                  </Button>
                )}
              </div>
            )}
          </div>
        </div>
      </div>

      {editable && (
        <div className="border-border bg-surface fixed inset-x-0 bottom-16 z-20 border-t px-4 py-3 shadow-[0_-4px_12px_rgba(0,0,0,0.06)] lg:bottom-0 lg:left-64">
          <div className="mx-auto flex max-w-5xl flex-col gap-2 lg:flex-row lg:items-center lg:justify-between">
            <p className="text-center text-base lg:text-left">
              {bottomLine(s).map((part, i) => (
                <span
                  key={part}
                  className={cn(i === 0 && s.need_review > 0 && "text-warning font-bold")}
                >
                  {i > 0 && " · "}
                  {part}
                </span>
              ))}
            </p>
            <div className="flex gap-2">
              {s.need_review > 0 && (
                <Button
                  variant="outline"
                  size="touch"
                  className="hidden lg:flex"
                  onClick={() => setFilter("review")}
                >
                  Fix flagged rows
                </Button>
              )}
              <Button
                size="touch"
                className="min-h-14 flex-1 text-lg lg:flex-none"
                disabled={!s.can_commit || busy || patchRow.isPending}
                onClick={() => void run("/commit")}
              >
                {importButtonLabel(s)}
              </Button>
            </div>
            <FormError message={error} />
          </div>
        </div>
      )}
      {!editable && <FormError message={error} />}
    </RequireImport>
  );
}
