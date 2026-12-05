"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Camera, ImagePlus, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { FormError, Notice } from "@/components/church/form";
import { PageHeader } from "@/components/church/page-header";
import { SectionCard } from "@/components/church/section-card";
import {
  ImportOptions,
  RequireImport,
  StepBar,
  appendOptions,
  defaultOptions,
} from "@/components/imports/shared";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import type { ImportView } from "@/lib/api/types";
import { useAuth } from "@/lib/auth/auth-provider";
import { canImportMembers } from "@/lib/imports";
import { qk, useChurchSettings } from "@/lib/queries";

const ACCEPT = "image/jpeg,image/png,image/webp";

function Thumb({ file, n, onRemove }: { file: File; n: number; onRemove: () => void }) {
  const url = useMemo(() => URL.createObjectURL(file), [file]);
  useEffect(() => () => URL.revokeObjectURL(url), [url]);
  return (
    <li className="border-border bg-surface relative flex flex-col overflow-hidden rounded-xl border-2">
      {/* eslint-disable-next-line @next/next/no-img-element -- local preview (blob URL) */}
      <img src={url} alt={`Page ${n}`} className="aspect-[3/4] w-full object-cover" />
      <span className="px-2 py-1 text-sm font-bold">Page {n}</span>
      <button
        type="button"
        aria-label={`Remove page ${n}`}
        onClick={onRemove}
        className="bg-surface/90 absolute top-1 right-1 flex size-12 items-center justify-center rounded-full"
      >
        <X className="size-5" aria-hidden="true" />
      </button>
    </li>
  );
}

export default function PhotoImportPage() {
  const { me } = useAuth();
  const router = useRouter();
  const qc = useQueryClient();
  const settings = useChurchSettings();
  const maxPages = Number(settings.data?.import_limits?.max_pages_per_batch ?? 10);
  const [files, setFiles] = useState<File[]>([]);
  const [options, setOptions] = useState(() => defaultOptions(canImportMembers(me)));
  const [error, setError] = useState<string | null>(null);

  const add = (list: FileList | null) => {
    setError(null);
    if (list) setFiles((f) => [...f, ...Array.from(list)]);
  };

  const upload = useMutation({
    mutationFn: () => {
      const form = new FormData();
      files.forEach((f) => form.append("files", f));
      appendOptions(form, options);
      return api<ImportView>("/api/v1/imports/photo", { method: "POST", form });
    },
    onSuccess: (view) => {
      qc.setQueryData(qk.importBatch(view.batch.id), view);
      void qc.invalidateQueries({ queryKey: qk.imports });
      router.push(`/members/import/${view.batch.id}`);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "Could not upload the photos."),
  });

  const tooMany = files.length > maxPages;

  return (
    <RequireImport>
      <PageHeader
        title="Scan paper register"
        subtitle="One photo per page, flat and in good light. You check every name before anything is saved."
        backHref="/members/import"
      />
      <div className="flex max-w-2xl flex-col gap-5">
        <StepBar current="upload" />
        <SectionCard title="Photos of the pages">
          <div className="grid grid-cols-2 gap-2">
            <label
              htmlFor="photo-camera"
              className="bg-primary text-primary-foreground flex min-h-16 cursor-pointer items-center justify-center gap-2 rounded-xl text-lg font-bold"
            >
              <Camera className="size-6" aria-hidden="true" /> Take photo
            </label>
            <input
              id="photo-camera"
              type="file"
              accept={ACCEPT}
              capture="environment"
              className="sr-only"
              onChange={(e) => {
                add(e.target.files);
                e.target.value = "";
              }}
            />
            <label
              htmlFor="photo-files"
              className="border-border bg-surface hover:border-primary flex min-h-16 cursor-pointer items-center justify-center gap-2 rounded-xl border-2 text-lg font-bold"
            >
              <ImagePlus className="size-6" aria-hidden="true" /> Choose photos
            </label>
            <input
              id="photo-files"
              type="file"
              accept={ACCEPT}
              multiple
              className="sr-only"
              onChange={(e) => {
                add(e.target.files);
                e.target.value = "";
              }}
            />
          </div>
          {files.length > 0 ? (
            <ul aria-label="Pages to read" className="grid grid-cols-3 gap-2 sm:grid-cols-4">
              {files.map((f, i) => (
                <Thumb
                  key={`${f.name}-${f.lastModified}-${i}`}
                  file={f}
                  n={i + 1}
                  onRemove={() => setFiles((all) => all.filter((_, j) => j !== i))}
                />
              ))}
            </ul>
          ) : (
            <p className="text-muted-foreground text-base">
              No pages yet. Up to {maxPages} pages at a time; JPEG or PNG.
            </p>
          )}
          {tooMany && (
            <Notice tone="warning">
              That is more than {maxPages} pages. Remove some and import the rest next.
            </Notice>
          )}
        </SectionCard>
        <SectionCard title="Options">
          <ImportOptions value={options} onChange={setOptions} />
        </SectionCard>
        <p className="text-muted-foreground text-base">
          The photos are kept privately with this import and are never shown publicly.
        </p>
        <FormError message={error} />
        <Button
          size="touch"
          className="min-h-14 text-lg"
          disabled={files.length === 0 || tooMany || upload.isPending}
          onClick={() => upload.mutate()}
        >
          {upload.isPending
            ? "Uploading…"
            : files.length > 1
              ? `Read ${files.length} pages`
              : "Read the page"}
        </Button>
      </div>
    </RequireImport>
  );
}
