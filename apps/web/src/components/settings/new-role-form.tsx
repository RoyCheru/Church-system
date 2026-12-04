"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";

import { Field, FormError, TextInput } from "@/components/church/form";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import type { Role } from "@/lib/api/types";
import { qk } from "@/lib/queries";

export function NewRoleForm({ onCreated }: { onCreated: (id: string) => void }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const create = useMutation({
    mutationFn: () =>
      api<Role>("/api/v1/roles", { method: "POST", json: { name, description, permissions: [] } }),
    onSuccess: (role) => {
      void qc.invalidateQueries({ queryKey: qk.roles });
      onCreated(role.id);
      setOpen(false);
      setName("");
      setDescription("");
    },
  });
  if (!open) {
    return (
      <Button variant="outline" size="touch" onClick={() => setOpen(true)}>
        <Plus className="size-5" aria-hidden="true" /> New role
      </Button>
    );
  }
  const err = create.error instanceof ApiError ? create.error : null;
  return (
    <form
      className="border-border flex flex-col gap-3 rounded-xl border-2 p-4"
      onSubmit={(e) => {
        e.preventDefault();
        create.mutate();
      }}
    >
      <FormError message={err?.message} />
      <Field label="Role name" error={err?.fields.name}>
        {(p) => (
          <TextInput
            {...p}
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Assistant Pastor"
          />
        )}
      </Field>
      <Field label="What is it for?">
        {(p) => (
          <TextInput {...p} value={description} onChange={(e) => setDescription(e.target.value)} />
        )}
      </Field>
      <div className="flex gap-2">
        <Button type="submit" size="touch" disabled={name.trim().length < 2 || create.isPending}>
          Create role
        </Button>
        <Button type="button" variant="ghost" size="touch" onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
