"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ChevronRight, X } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { Field, FormError, SelectInput, TextInput } from "@/components/church/form";
import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";
import { SectionCard } from "@/components/church/section-card";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { leadersLine, membersLine } from "@/components/departments/leaders-line";
import { MeetingSchedulesCard } from "@/components/meetings/schedules-card";
import { CategoryBadge, MemberAvatar } from "@/components/members/member-bits";
import { MemberPicker } from "@/components/members/member-picker";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import type { DepartmentDetail, DepartmentLeader, MemberRef } from "@/lib/api/types";
import { formatPhone } from "@/lib/phone";
import { qk, useDepartment } from "@/lib/queries";

function useDeptMutations(id: string, setError: (m: string | null) => void) {
  const qc = useQueryClient();
  const refresh = () => {
    setError(null);
    void qc.invalidateQueries({ queryKey: qk.department(id) });
    void qc.invalidateQueries({ queryKey: qk.departments });
    void qc.invalidateQueries({ queryKey: qk.members });
  };
  const onError = (e: unknown) => setError(e instanceof ApiError ? e.message : "Could not save.");
  return { refresh, onError };
}

function Leaders({ dept }: { dept: DepartmentDetail }) {
  const [error, setError] = useState<string | null>(null);
  const [person, setPerson] = useState<MemberRef | null>(null);
  const [kind, setKind] = useState<"leader" | "assistant">("leader");
  const { refresh, onError } = useDeptMutations(dept.id, setError);
  const add = useMutation({
    mutationFn: () =>
      api<{ items: DepartmentLeader[] }>(`/api/v1/departments/${dept.id}/leaders`, {
        method: "POST",
        json: { member_id: person?.id, kind },
      }),
    onSuccess: () => {
      setPerson(null);
      refresh();
    },
    onError,
  });
  const remove = useMutation({
    mutationFn: (leaderId: string) =>
      api(`/api/v1/departments/${dept.id}/leaders/${leaderId}`, { method: "DELETE" }),
    onSuccess: refresh,
    onError,
  });
  return (
    <SectionCard
      title="Leaders"
      subtitle={
        dept.can_manage ? "Leaders with a login see this department and its sub-teams." : undefined
      }
    >
      {dept.leaders.length === 0 && <p className="text-muted-foreground">No leader yet.</p>}
      <ul>
        {dept.leaders.map((l) => (
          <li
            key={l.id}
            className="border-border flex items-center gap-3 border-t py-2 first:border-t-0"
          >
            <Link href={`/members/${l.member_id}`} className="flex min-w-0 flex-1 flex-col">
              <span className="text-lg font-bold hover:underline">{l.full_name}</span>
              <span className="text-muted-foreground text-base">
                {l.kind === "leader" ? "Leader" : "Assistant leader"}
                {!l.has_login && " · no login"}
              </span>
            </Link>
            {dept.can_manage && (
              <button
                type="button"
                aria-label={`Remove ${l.full_name} as leader`}
                disabled={remove.isPending}
                onClick={() => remove.mutate(l.id)}
                className="text-muted-foreground hover:text-error flex size-12 items-center justify-center"
              >
                <X className="size-5" aria-hidden="true" />
              </button>
            )}
          </li>
        ))}
      </ul>
      {dept.can_manage && (
        <div className="flex flex-col gap-3">
          <MemberPicker
            label="Add a leader"
            value={person}
            onChange={setPerson}
            exclude={dept.leaders.map((l) => l.member_id)}
          />
          {person && (
            <>
              <Field label="As">
                {(p) => (
                  <SelectInput
                    {...p}
                    value={kind}
                    onChange={(e) => setKind(e.target.value as "leader" | "assistant")}
                  >
                    <option value="leader">Leader</option>
                    <option value="assistant">Assistant leader</option>
                  </SelectInput>
                )}
              </Field>
              <Button size="touch" disabled={add.isPending} onClick={() => add.mutate()}>
                Make {person.full_name.split(" ")[0]} {kind === "leader" ? "leader" : "assistant"}
              </Button>
            </>
          )}
        </div>
      )}
      <FormError message={error} />
    </SectionCard>
  );
}

function Members({ dept }: { dept: DepartmentDetail }) {
  const [error, setError] = useState<string | null>(null);
  const [person, setPerson] = useState<MemberRef | null>(null);
  const [role, setRole] = useState("");
  const { refresh, onError } = useDeptMutations(dept.id, setError);
  const add = useMutation({
    mutationFn: () =>
      api(`/api/v1/departments/${dept.id}/members`, {
        method: "POST",
        json: { member_id: person?.id, role_in_department: role || null },
      }),
    onSuccess: () => {
      setPerson(null);
      setRole("");
      refresh();
    },
    onError,
  });
  const remove = useMutation({
    mutationFn: (memberId: string) =>
      api(`/api/v1/departments/${dept.id}/members/${memberId}`, { method: "DELETE" }),
    onSuccess: refresh,
    onError,
  });
  return (
    <SectionCard
      title="Members"
      subtitle={
        dept.sub_teams.length > 0
          ? `${membersLine(dept.direct_member_count)} directly · ${membersLine(dept.member_count)} with sub-teams`
          : membersLine(dept.direct_member_count)
      }
    >
      {dept.can_manage && (
        <div className="flex flex-col gap-3">
          <MemberPicker
            label="Add someone"
            value={person}
            onChange={setPerson}
            exclude={dept.members.map((m) => m.id)}
          />
          {person && (
            <>
              <Field label="Role in this department" hint="Optional, e.g. Tenor, Keyboard">
                {(p) => <TextInput {...p} value={role} onChange={(e) => setRole(e.target.value)} />}
              </Field>
              <Button size="touch" disabled={add.isPending} onClick={() => add.mutate()}>
                Add {person.full_name.split(" ")[0]}
              </Button>
            </>
          )}
        </div>
      )}
      {dept.members.length === 0 ? (
        <p className="text-muted-foreground">No members yet.</p>
      ) : (
        <ul>
          {dept.members.map((m) => (
            <li
              key={m.id}
              className="border-border flex items-center gap-3 border-t py-2 first:border-t-0"
            >
              <MemberAvatar name={m.full_name} category={m.category} status={m.status} />
              <Link href={`/members/${m.id}`} className="flex min-w-0 flex-1 flex-col">
                <span className="flex flex-wrap items-center gap-2">
                  <span className="text-lg font-bold hover:underline">{m.full_name}</span>
                  <CategoryBadge category={m.category} />
                </span>
                <span className="text-muted-foreground text-base">
                  {[m.role_in_department, m.phone ? formatPhone(m.phone) : null, m.location]
                    .filter(Boolean)
                    .join(" · ")}
                </span>
              </Link>
              {dept.can_manage && (
                <button
                  type="button"
                  aria-label={`Remove ${m.full_name} from ${dept.name}`}
                  disabled={remove.isPending}
                  onClick={() => remove.mutate(m.id)}
                  className="text-muted-foreground hover:text-error flex size-12 items-center justify-center"
                >
                  <X className="size-5" aria-hidden="true" />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      <FormError message={error} />
    </SectionCard>
  );
}

function EditDepartment({ dept }: { dept: DepartmentDetail }) {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [name, setName] = useState(dept.name);
  const [description, setDescription] = useState(dept.description ?? "");
  const { refresh, onError } = useDeptMutations(dept.id, setError);
  const save = useMutation({
    mutationFn: () =>
      api<DepartmentDetail>(`/api/v1/departments/${dept.id}`, {
        method: "PATCH",
        json: { name, description: description || null },
      }),
    onSuccess: () => {
      setOpen(false);
      refresh();
    },
    onError,
  });
  const del = useMutation({
    mutationFn: () => api(`/api/v1/departments/${dept.id}`, { method: "DELETE" }),
    onSuccess: () => {
      refresh();
      router.push("/departments");
    },
    onError,
  });
  return (
    <SectionCard title="Manage">
      {open ? (
        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          <Field label="Name">
            {(p) => <TextInput {...p} value={name} onChange={(e) => setName(e.target.value)} />}
          </Field>
          <Field label="Description">
            {(p) => (
              <TextInput
                {...p}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            )}
          </Field>
          <div className="flex gap-2">
            <Button type="submit" size="touch" disabled={save.isPending || name.trim().length < 2}>
              Save
            </Button>
            <Button type="button" size="touch" variant="outline" onClick={() => setOpen(false)}>
              Cancel
            </Button>
          </div>
        </form>
      ) : (
        <div className="flex flex-wrap gap-2">
          <Button size="touch" variant="outline" onClick={() => setOpen(true)}>
            Rename
          </Button>
          <Link
            href={`/departments/new?parent=${dept.id}`}
            className="border-border flex min-h-12 items-center rounded-xl border px-5 text-base font-bold"
          >
            Add sub-team
          </Link>
          {confirmDelete ? (
            <>
              <Button
                variant="danger"
                size="touch"
                disabled={del.isPending}
                onClick={() => del.mutate()}
              >
                Yes, delete {dept.name}
              </Button>
              <Button variant="outline" size="touch" onClick={() => setConfirmDelete(false)}>
                Keep it
              </Button>
            </>
          ) : (
            <Button variant="danger" size="touch" onClick={() => setConfirmDelete(true)}>
              Delete
            </Button>
          )}
        </div>
      )}
      {confirmDelete && (
        <p className="text-muted-foreground text-base">
          Leaders lose access to it and members are taken out. History is kept.
        </p>
      )}
      <FormError message={error} />
    </SectionCard>
  );
}

export default function DepartmentPage() {
  const { id } = useParams<{ id: string }>();
  const dept = useDepartment(id);
  const d = dept.data;
  return (
    <RequireNav nav="departments">
      {dept.isLoading ? (
        <SectionCardSkeleton rows={5} />
      ) : dept.error ? (
        <p role="alert" className="text-lg font-bold">
          {dept.error instanceof ApiError && dept.error.status === 404
            ? "This department was not found, or is outside your departments."
            : "Could not load this department."}
        </p>
      ) : d ? (
        <>
          <PageHeader
            title={d.name}
            subtitle={`${d.parent ? `${d.parent.name} · ` : ""}${membersLine(d.member_count)} · ${leadersLine(d.leaders)}`}
            backHref={d.parent ? `/departments/${d.parent.id}` : "/departments"}
          />
          <div className="flex flex-col gap-5">
            {d.description && <p className="text-lg">{d.description}</p>}
            {d.sub_teams.length > 0 && (
              <SectionCard title="Sub-teams">
                <ul>
                  {d.sub_teams.map((s) => (
                    <li key={s.id} className="border-border border-t first:border-t-0">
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
              </SectionCard>
            )}
            <MeetingSchedulesCard departmentId={d.id} />
            <Leaders dept={d} />
            <Members dept={d} />
            {d.can_manage && <EditDepartment key={d.name} dept={d} />}
          </div>
        </>
      ) : null}
    </RequireNav>
  );
}
