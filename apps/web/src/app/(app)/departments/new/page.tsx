"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { Field, FormError, SelectInput, TextInput } from "@/components/church/form";
import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import type { DepartmentDetail } from "@/lib/api/types";
import { flattenDepartments } from "@/lib/members";
import { qk, useDepartments } from "@/lib/queries";

function NewDepartmentForm() {
  const params = useSearchParams();
  const router = useRouter();
  const qc = useQueryClient();
  const tree = useDepartments();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [parentId, setParentId] = useState(params.get("parent") ?? "");
  const [error, setError] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: () =>
      api<DepartmentDetail>("/api/v1/departments", {
        method: "POST",
        json: { name, description: description || null, parent_id: parentId || null },
      }),
    onSuccess: (d) => {
      void qc.invalidateQueries({ queryKey: qk.departments });
      router.push(`/departments/${d.id}`);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "Could not save."),
  });
  return (
    <form
      className="flex max-w-xl flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <Field label="Name">
        {(p) => <TextInput {...p} value={name} onChange={(e) => setName(e.target.value)} />}
      </Field>
      <Field label="Part of" hint="Leave as 'Its own department' for a top-level department.">
        {(p) => (
          <SelectInput {...p} value={parentId} onChange={(e) => setParentId(e.target.value)}>
            {tree.data?.can_create && <option value="">Its own department</option>}
            {flattenDepartments(tree.data?.items ?? []).map((d) => (
              <option key={d.id} value={d.id}>
                {d.label}
              </option>
            ))}
          </SelectInput>
        )}
      </Field>
      <Field label="Description" hint="Optional">
        {(p) => (
          <TextInput {...p} value={description} onChange={(e) => setDescription(e.target.value)} />
        )}
      </Field>
      <FormError message={error} />
      <Button type="submit" size="xl" disabled={save.isPending || name.trim().length < 2}>
        {save.isPending ? "Saving…" : "Add department"}
      </Button>
    </form>
  );
}

export default function NewDepartmentPage() {
  return (
    <RequireNav nav="departments">
      <PageHeader title="Add department" backHref="/departments" />
      <Suspense>
        <NewDepartmentForm />
      </Suspense>
    </RequireNav>
  );
}
