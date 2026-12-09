"use client";

import { Plus } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { FormError } from "@/components/church/form";
import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { Builder } from "@/components/forms/builder";
import { FormList } from "@/components/forms/form-list";
import { NewForm } from "@/components/forms/new-form";
import { Responses } from "@/components/forms/responses";
import { Share } from "@/components/forms/share";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/client";
import { useForm, useForms } from "@/lib/forms/queries";
import { cn } from "@/lib/utils";

type Tab = "builder" | "responses" | "share";
const TABS: [Tab, string][] = [
  ["builder", "Builder"],
  ["responses", "Responses"],
  ["share", "Share"],
];

function Editor({ id, onDeleted }: { id: string; onDeleted: () => void }) {
  const form = useForm(id);
  const [tab, setTab] = useState<Tab>("builder");
  if (form.error)
    return (
      <FormError
        message={form.error instanceof ApiError ? form.error.message : "Could not load the form."}
      />
    );
  if (!form.data) return <SectionCardSkeleton rows={4} />;
  const f = form.data;
  return (
    <section
      aria-labelledby="editing-heading"
      className="border-border bg-surface flex flex-col gap-5 rounded-3xl border p-5 shadow-sm"
    >
      <div className="flex flex-col gap-1">
        <p className="text-muted-foreground text-base">Editing</p>
        <h2 id="editing-heading" className="text-primary text-2xl font-bold text-balance">
          {f.title}
        </h2>
      </div>
      <div
        role="tablist"
        aria-label="Form sections"
        className="border-border grid grid-cols-3 border-b"
      >
        {TABS.map(([key, label]) => (
          <button
            key={key}
            role="tab"
            type="button"
            aria-selected={tab === key}
            onClick={() => setTab(key)}
            className={cn(
              "-mb-px min-h-14 border-b-4 text-lg font-bold",
              tab === key
                ? "border-primary text-primary"
                : "text-muted-foreground border-transparent",
            )}
          >
            {label}
            {key === "responses" && f.pending > 0 && (
              <span className="bg-warning text-primary-foreground ml-1 rounded-full px-2 text-sm">
                {f.pending}
              </span>
            )}
          </button>
        ))}
      </div>
      <div role="tabpanel" aria-label={tab}>
        {tab === "builder" && (
          <Builder key={`${f.id}-${f.fields.map((x) => x.id).join()}`} form={f} />
        )}
        {tab === "responses" && <Responses form={f} />}
        {tab === "share" && <Share key={f.id} form={f} onDeleted={onDeleted} />}
      </div>
    </section>
  );
}

function FormsBody() {
  const router = useRouter();
  const params = useSearchParams();
  const forms = useForms();
  const [making, setMaking] = useState(false);
  const items = forms.data?.items ?? [];
  const selected = params.get("form") ?? items[0]?.id ?? null;
  const select = (id: string | null) =>
    router.replace(id ? `/forms?form=${id}` : "/forms", { scroll: false });

  return (
    <>
      <PageHeader
        title="Forms"
        backHref="/dashboard"
        action={
          <Button
            size="lg"
            className="min-h-14 rounded-2xl px-5 text-lg font-bold"
            onClick={() => setMaking(true)}
          >
            <Plus className="size-5" aria-hidden="true" />
            New form
          </Button>
        }
      />
      <div className="flex flex-col gap-6 lg:grid lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)] lg:items-start">
        <div className="flex flex-col gap-4">
          {making && (
            <NewForm
              onCancel={() => setMaking(false)}
              onMade={(id) => {
                setMaking(false);
                select(id);
              }}
            />
          )}
          {forms.error && (
            <FormError
              message={
                forms.error instanceof ApiError ? forms.error.message : "Could not load forms."
              }
            />
          )}
          {!forms.data && !forms.error ? (
            <SectionCardSkeleton rows={3} />
          ) : (
            <FormList items={items} selected={selected} onSelect={select} />
          )}
        </div>
        {selected && <Editor key={selected} id={selected} onDeleted={() => select(null)} />}
      </div>
    </>
  );
}

export default function FormsPage() {
  return (
    <RequireNav nav="forms">
      <Suspense fallback={<SectionCardSkeleton rows={4} />}>
        <FormsBody />
      </Suspense>
    </RequireNav>
  );
}
