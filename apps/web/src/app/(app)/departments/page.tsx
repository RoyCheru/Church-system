"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, ChevronUp, Plus } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { FormError } from "@/components/church/form";
import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { leadersLine, membersLine } from "@/components/departments/leaders-line";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import type { DepartmentDetail, DepartmentNode } from "@/lib/api/types";
import { qk, useDepartments } from "@/lib/queries";

function AddSubTeam({ parent }: { parent: DepartmentNode }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const add = useMutation({
    mutationFn: () =>
      api<DepartmentDetail>("/api/v1/departments", {
        method: "POST",
        json: { name, parent_id: parent.id },
      }),
    onSuccess: () => {
      setName("");
      setOpen(false);
      setError(null);
      void qc.invalidateQueries({ queryKey: qk.departments });
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "Could not add."),
  });
  if (!open)
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="border-primary/50 text-primary mt-2 flex min-h-12 items-center gap-2 self-start rounded-full border-2 border-dashed px-5 text-base font-bold"
      >
        <Plus className="size-5" aria-hidden="true" /> Add sub-team
      </button>
    );
  return (
    <form
      className="mt-2 flex flex-col gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        add.mutate();
      }}
    >
      <label htmlFor={`sub-${parent.id}`} className="text-base font-bold">
        New sub-team in {parent.name}
      </label>
      <input
        id={`sub-${parent.id}`}
        value={name}
        autoFocus
        onChange={(e) => setName(e.target.value)}
        className="border-border bg-surface focus-visible:border-primary min-h-12 rounded-xl border-2 px-4 text-base"
      />
      <div className="flex gap-2">
        <Button type="submit" size="touch" disabled={add.isPending || name.trim().length < 2}>
          Add
        </Button>
        <Button type="button" size="touch" variant="outline" onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
      <FormError message={error} />
    </form>
  );
}

function DepartmentCard({ node }: { node: DepartmentNode }) {
  const [open, setOpen] = useState(false);
  const expandable = node.sub_teams.length > 0 || node.can_manage;
  return (
    <li className="border-border bg-surface overflow-hidden rounded-2xl border shadow-sm">
      <div className="flex items-center gap-4 p-4">
        <span
          aria-hidden="true"
          className="bg-primary-soft text-primary flex size-14 shrink-0 items-center justify-center rounded-xl text-xl font-bold"
        >
          {node.name.slice(0, 1)}
        </span>
        <Link href={`/departments/${node.id}`} className="flex min-w-0 flex-1 flex-col">
          <span className="text-xl font-bold hover:underline">{node.name}</span>
          <span className="text-muted-foreground text-base">
            {membersLine(node.member_count)} · {leadersLine(node.leaders)}
          </span>
          {node.sub_teams.length > 0 && (
            <span className="text-muted-foreground text-sm">
              {node.sub_teams.length} {node.sub_teams.length === 1 ? "sub-team" : "sub-teams"}
            </span>
          )}
        </Link>
        {expandable && (
          <button
            type="button"
            aria-expanded={open}
            aria-label={`${open ? "Hide" : "Show"} sub-teams of ${node.name}`}
            onClick={() => setOpen((o) => !o)}
            className="text-muted-foreground hover:text-foreground flex size-12 shrink-0 items-center justify-center"
          >
            {open ? (
              <ChevronUp className="size-6" aria-hidden="true" />
            ) : (
              <ChevronDown className="size-6" aria-hidden="true" />
            )}
          </button>
        )}
      </div>
      {open && (
        <div className="border-border flex flex-col border-t px-4 pt-1 pb-4 sm:pl-22">
          <ul>
            {node.sub_teams.map((s) => (
              <li key={s.id} className="border-border border-b">
                <Link
                  href={`/departments/${s.id}`}
                  className="hover:bg-primary-soft/50 flex items-center gap-3 py-3"
                >
                  <span className="flex min-w-0 flex-1 flex-col">
                    <span className="text-lg font-bold">{s.name}</span>
                    <span className="text-muted-foreground text-base">
                      {membersLine(s.member_count)} · {leadersLine(s.leaders)}
                    </span>
                  </span>
                  <ChevronRight className="text-muted-foreground size-5" aria-hidden="true" />
                </Link>
              </li>
            ))}
          </ul>
          {node.sub_teams.length === 0 && (
            <p className="text-muted-foreground py-2 text-base">No sub-teams yet.</p>
          )}
          {node.can_manage && <AddSubTeam parent={node} />}
        </div>
      )}
    </li>
  );
}

export default function DepartmentsPage() {
  const tree = useDepartments();
  const data = tree.data;
  return (
    <RequireNav nav="departments">
      <PageHeader
        title="Departments"
        subtitle={
          data ? `${data.counts.departments} departments · ${data.counts.sub_teams} sub-teams` : " "
        }
        action={
          data?.can_create ? (
            <Link
              href="/departments/new"
              aria-label="Add department"
              className="bg-primary text-accent flex size-14 items-center justify-center rounded-2xl"
            >
              <Plus className="size-7" strokeWidth={2.5} aria-hidden="true" />
            </Link>
          ) : undefined
        }
      />
      {tree.isLoading ? (
        <SectionCardSkeleton rows={5} />
      ) : tree.isError ? (
        <p role="alert" className="text-error text-lg font-bold">
          Could not load departments.
        </p>
      ) : data && data.items.length === 0 ? (
        <p className="text-muted-foreground text-lg">No departments yet.</p>
      ) : (
        <>
          <ul className="flex flex-col gap-3" aria-label="Departments">
            {data?.items.map((n) => (
              <DepartmentCard key={n.id} node={n} />
            ))}
          </ul>
          <p className="text-muted-foreground mt-4 text-center text-base">
            Attendance bars and registers arrive with department meetings (Phase 5).
          </p>
        </>
      )}
    </RequireNav>
  );
}
