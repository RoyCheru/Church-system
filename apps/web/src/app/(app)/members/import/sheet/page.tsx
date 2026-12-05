"use client";

import { useMutation } from "@tanstack/react-query";
import { FileSpreadsheet } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { FormError } from "@/components/church/form";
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
import { qk } from "@/lib/queries";
import { useQueryClient } from "@tanstack/react-query";

export default function SheetImportPage() {
  const { me } = useAuth();
  const router = useRouter();
  const qc = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [options, setOptions] = useState(() => defaultOptions(canImportMembers(me)));
  const [error, setError] = useState<string | null>(null);

  const upload = useMutation({
    mutationFn: () => {
      const form = new FormData();
      if (file) form.append("file", file);
      appendOptions(form, options);
      return api<ImportView>("/api/v1/imports/sheet", { method: "POST", form });
    },
    onSuccess: (view) => {
      qc.setQueryData(qk.importBatch(view.batch.id), view);
      void qc.invalidateQueries({ queryKey: qk.imports });
      router.push(`/members/import/${view.batch.id}`);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "Could not upload the file."),
  });

  return (
    <RequireImport>
      <PageHeader
        title="Import Excel / CSV"
        subtitle="One person per row. Headings like MEN, WOMEN or WATOTO are understood."
        backHref="/members/import"
      />
      <div className="flex max-w-2xl flex-col gap-5">
        <StepBar current="upload" />
        <SectionCard title="Choose the file">
          <label
            htmlFor="sheet-file"
            className="border-border hover:border-primary flex min-h-32 cursor-pointer flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed p-6 text-center"
          >
            <FileSpreadsheet className="text-primary size-10" aria-hidden="true" />
            <span className="text-lg font-bold">
              {file ? file.name : "Choose a .xlsx or .csv file"}
            </span>
            <span className="text-muted-foreground text-sm">
              {file ? `${Math.ceil(file.size / 1024)} KB` : "Up to 5 MB and 2,000 rows"}
            </span>
          </label>
          <input
            id="sheet-file"
            type="file"
            accept=".xlsx,.csv,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            className="sr-only"
            onChange={(e) => {
              setError(null);
              setFile(e.target.files?.[0] ?? null);
            }}
          />
        </SectionCard>
        <SectionCard title="Options">
          <ImportOptions value={options} onChange={setOptions} />
        </SectionCard>
        <FormError message={error} />
        <Button
          size="touch"
          className="min-h-14 text-lg"
          disabled={!file || upload.isPending}
          onClick={() => upload.mutate()}
        >
          {upload.isPending ? "Reading the file…" : "Read the file"}
        </Button>
      </div>
    </RequireImport>
  );
}
