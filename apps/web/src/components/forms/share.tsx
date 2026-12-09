"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Download, ExternalLink } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { Field, FormError, Notice, TextInput } from "@/components/church/form";
import { Button, buttonVariants } from "@/components/ui/button";
import { ApiError, api, apiFile, saveFile } from "@/lib/api/client";
import { formKeys } from "@/lib/forms/queries";
import type { FormDetail } from "@/lib/forms/types";
import { cn } from "@/lib/utils";

function useQr(form: FormDetail) {
  const file = useQuery({
    queryKey: ["forms", "qr", form.id, form.public_url],
    queryFn: () => apiFile(`/api/v1/forms/${form.id}/qr.png`, `form-${form.slug}.png`),
    staleTime: Infinity,
  });
  const url = useMemo(() => (file.data ? URL.createObjectURL(file.data) : null), [file.data]);
  useEffect(
    () => () => {
      if (url) URL.revokeObjectURL(url);
    },
    [url],
  );
  return { file: file.data, url };
}

/** Share tab: the public link, QR code, close date and Close now. */
export function Share({ form, onDeleted }: { form: FormDetail; onDeleted: () => void }) {
  const qc = useQueryClient();
  const qr = useQr(form);
  const [copied, setCopied] = useState(false);
  const [title, setTitle] = useState(form.title);
  const [description, setDescription] = useState(form.description ?? "");
  const [closes, setCloses] = useState(form.closes_on ?? "");
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const patch = useMutation({
    mutationFn: (json: Record<string, unknown>) =>
      api<FormDetail>(`/api/v1/forms/${form.id}`, { method: "PATCH", json }),
    onSuccess: (d) => {
      qc.setQueryData(formKeys.one(form.id), d);
      void qc.invalidateQueries({ queryKey: formKeys.list });
      setCloses(d.closes_on ?? "");
      setSaved(true);
    },
    onError: (e) =>
      setError(e instanceof ApiError ? e.message : "Could not save. Please try again."),
  });
  const remove = useMutation({
    mutationFn: () => api(`/api/v1/forms/${form.id}`, { method: "DELETE" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: formKeys.list });
      onDeleted();
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "Could not delete it."),
  });

  return (
    <div className="flex flex-col gap-5">
      {!form.open && (
        <Notice tone="warning">
          This form is closed: the link shows “closed” and takes no answers.
        </Notice>
      )}
      <div className="flex flex-col gap-2">
        <p className="text-foreground text-base font-bold">Public link (no login needed)</p>
        <p
          className="border-border bg-background rounded-xl border-2 px-4 py-3 text-base break-all"
          data-testid="public-link"
        >
          {form.public_url}
        </p>
        <div className="flex flex-wrap gap-2">
          <Button
            size="lg"
            className="min-h-12 px-5 text-base font-bold"
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(form.public_url);
                setCopied(true);
              } catch {
                setError("Could not copy. Press and hold the link to copy it.");
              }
            }}
          >
            <Copy className="size-5" aria-hidden="true" />
            {copied ? "Copied" : "Copy link"}
          </Button>
          <a
            href={`/f/${form.slug}`}
            target="_blank"
            rel="noreferrer"
            className={cn(
              buttonVariants({ variant: "outline", size: "lg" }),
              "min-h-12 px-5 text-base font-bold",
            )}
          >
            <ExternalLink className="size-5" aria-hidden="true" />
            Open form
          </a>
        </div>
      </div>

      <div className="flex flex-col items-center gap-3">
        {qr.url ? (
          // eslint-disable-next-line @next/next/no-img-element -- a blob URL from the API
          <img
            src={qr.url}
            alt={`QR code for ${form.title}`}
            className="border-border size-56 rounded-2xl border bg-white p-2"
          />
        ) : (
          <div className="bg-muted size-56 animate-pulse rounded-2xl" aria-hidden="true" />
        )}
        <Button
          variant="outline"
          size="lg"
          className="min-h-12 px-5 text-base font-bold"
          disabled={!qr.file}
          onClick={() => qr.file && saveFile(qr.file)}
        >
          <Download className="size-5" aria-hidden="true" />
          Download QR code
        </Button>
        <p className="text-muted-foreground text-center text-base">
          Print it on the notice board or show it on the screen on Sunday.
        </p>
      </div>

      <form
        className="border-border flex flex-col gap-4 border-t pt-5"
        aria-label="Form settings"
        onSubmit={(e) => {
          e.preventDefault();
          setError(null);
          setSaved(false);
          patch.mutate({
            title: title.trim(),
            description: description.trim() || null,
            closes_on: closes || null,
          });
        }}
      >
        <Field label="Title">
          {(p) => (
            <TextInput
              {...p}
              value={title}
              maxLength={120}
              onChange={(e) => setTitle(e.target.value)}
            />
          )}
        </Field>
        <Field label="Short note at the top (optional)">
          {(p) => (
            <TextInput
              {...p}
              value={description}
              maxLength={1000}
              onChange={(e) => setDescription(e.target.value)}
            />
          )}
        </Field>
        <Field label="Close date (optional)" hint="Answers are taken until the end of this day.">
          {(p) => (
            <TextInput
              {...p}
              type="date"
              value={closes}
              onChange={(e) => setCloses(e.target.value)}
            />
          )}
        </Field>
        <FormError message={error} />
        {saved && <Notice tone="success">Saved.</Notice>}
        <div className="flex flex-wrap gap-2">
          <Button
            type="submit"
            size="lg"
            className="min-h-12 px-5 text-base font-bold"
            disabled={patch.isPending}
          >
            Save
          </Button>
          <Button
            type="button"
            variant="outline"
            size="lg"
            className="min-h-12 px-5 text-base font-bold"
            disabled={patch.isPending}
            onClick={() => {
              setError(null);
              setSaved(false);
              patch.mutate({ open: !form.open });
            }}
          >
            {form.open ? "Close now" : "Reopen"}
          </Button>
        </div>
      </form>

      <div className="border-border flex flex-col gap-2 border-t pt-5">
        {confirmDelete ? (
          <>
            <p className="text-foreground text-base">
              Delete “{form.title}”? The link stops working. Answers already given are kept for the
              records.
            </p>
            <div className="flex gap-2">
              <Button
                variant="destructive"
                size="lg"
                className="min-h-12 px-5 text-base font-bold"
                disabled={remove.isPending}
                onClick={() => remove.mutate()}
              >
                Delete form
              </Button>
              <Button
                variant="ghost"
                size="lg"
                className="min-h-12 px-5 text-base"
                onClick={() => setConfirmDelete(false)}
              >
                Cancel
              </Button>
            </div>
          </>
        ) : (
          <button
            type="button"
            onClick={() => setConfirmDelete(true)}
            className="text-error min-h-12 self-start text-base font-bold underline underline-offset-4"
          >
            Delete this form
          </button>
        )}
      </div>
    </div>
  );
}
