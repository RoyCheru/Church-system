"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Field, FormError, SelectInput, TextInput } from "@/components/church/form";
import { SectionCard } from "@/components/church/section-card";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import type { Household, MemberDetail, MemberRef, Relation } from "@/lib/api/types";
import { CATEGORY_LABEL, STATUS_LABEL } from "@/lib/members";
import { qk } from "@/lib/queries";

import { MemberAvatar } from "./member-bits";
import { MemberPicker } from "./member-picker";

const RELATION_LABEL: Record<Relation, string> = {
  parent: "Parent",
  child: "Child",
  spouse: "Spouse",
  other: "Family",
};

function Row({
  person,
  detail,
  trailing,
}: {
  person: MemberRef;
  detail: string;
  trailing?: React.ReactNode;
}) {
  return (
    <li className="border-border flex items-center gap-3 border-t py-2 first:border-t-0">
      <MemberAvatar name={person.full_name} category={person.category} />
      <Link href={`/members/${person.id}`} className="flex min-w-0 flex-1 flex-col">
        <span className="text-lg font-bold hover:underline">{person.full_name}</span>
        <span className="text-muted-foreground text-base">{detail}</span>
      </Link>
      {trailing}
    </li>
  );
}

function RelationSelect({ value, onChange }: { value: Relation; onChange: (r: Relation) => void }) {
  return (
    <Field label="Relationship in the household">
      {(p) => (
        <SelectInput {...p} value={value} onChange={(e) => onChange(e.target.value as Relation)}>
          {Object.entries(RELATION_LABEL).map(([k, label]) => (
            <option key={k} value={k}>
              {label}
            </option>
          ))}
        </SelectInput>
      )}
    </Field>
  );
}

/** Family & connections (v2 mockup), with household management for church-scope managers. */
export function FamilyCard({ member }: { member: MemberDetail }) {
  const qc = useQueryClient();
  const [mode, setMode] = useState<"idle" | "create" | "add">("idle");
  const [name, setName] = useState(`${member.full_name.split(" ").slice(-1)[0] ?? ""} family`);
  const [relation, setRelation] = useState<Relation>(
    member.age_group === "child" ? "child" : "parent",
  );
  const [person, setPerson] = useState<MemberRef | null>(null);
  const [error, setError] = useState<string | null>(null);
  const done = () => {
    setMode("idle");
    setPerson(null);
    setError(null);
    void qc.invalidateQueries({ queryKey: qk.member(member.id) });
    void qc.invalidateQueries({ queryKey: qk.members });
  };
  const onError = (e: unknown) => setError(e instanceof ApiError ? e.message : "Could not save.");
  const household = member.household;

  const create = useMutation({
    mutationFn: () =>
      api<Household>("/api/v1/households", {
        method: "POST",
        json: { name, members: [{ member_id: member.id, relation }] },
      }),
    onSuccess: done,
    onError,
  });
  const add = useMutation({
    mutationFn: (p: MemberRef) =>
      api<Household>(`/api/v1/households/${household?.id}/members`, {
        method: "POST",
        json: { member_id: p.id, relation },
      }),
    onSuccess: done,
    onError,
  });
  const remove = useMutation({
    mutationFn: (memberId: string) =>
      api<Household>(`/api/v1/households/${household?.id}/members/${memberId}`, {
        method: "DELETE",
      }),
    onSuccess: done,
    onError,
  });

  const manage = member.can.manage_household;
  const empty =
    !household &&
    !member.guardian &&
    member.children.length === 0 &&
    member.invited.length === 0 &&
    !member.invited_by;

  return (
    <SectionCard
      title="Family & connections"
      subtitle={household ? household.name : undefined}
      action={
        manage && mode === "idle" ? (
          <Button
            variant="outline"
            size="touch"
            onClick={() => {
              setRelation(household ? "child" : relation);
              setMode(household ? "add" : "create");
            }}
          >
            {household ? "Add to household" : "Start household"}
          </Button>
        ) : undefined
      }
    >
      {empty && mode === "idle" && (
        <p className="text-muted-foreground text-base">No family links recorded.</p>
      )}
      <ul>
        {household?.members.map((m) => (
          <Row
            key={m.id}
            person={m}
            detail={`${RELATION_LABEL[m.relation]} · ${CATEGORY_LABEL[m.category]}`}
            trailing={
              manage ? (
                <button
                  type="button"
                  aria-label={`Remove ${m.full_name} from the household`}
                  disabled={remove.isPending}
                  onClick={() => remove.mutate(m.id)}
                  className="text-muted-foreground hover:text-error flex size-12 items-center justify-center"
                >
                  <X className="size-5" aria-hidden="true" />
                </button>
              ) : undefined
            }
          />
        ))}
        {member.guardian && !household?.members.some((m) => m.id === member.guardian?.id) && (
          <Row person={member.guardian} detail="Parent or guardian" />
        )}
        {member.children
          .filter((c) => !household?.members.some((m) => m.id === c.id))
          .map((c) => (
            <Row key={c.id} person={c} detail="Child (guardian)" />
          ))}
        {member.invited_by && <Row person={member.invited_by} detail="Invited them" />}
        {member.invited.map((v) => (
          <Row
            key={v.id}
            person={v}
            detail={`Invited by ${member.full_name.split(" ")[0]} · ${STATUS_LABEL[v.status]}`}
          />
        ))}
      </ul>
      {household && manage && mode === "idle" && (
        <Button
          variant="ghost"
          size="touch"
          className="self-start"
          disabled={remove.isPending}
          onClick={() => remove.mutate(member.id)}
        >
          Remove {member.full_name.split(" ")[0]} from this household
        </Button>
      )}

      {mode === "create" && (
        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            create.mutate();
          }}
        >
          <Field label="Household name">
            {(p) => <TextInput {...p} value={name} onChange={(e) => setName(e.target.value)} />}
          </Field>
          <RelationSelect value={relation} onChange={setRelation} />
          <div className="flex gap-2">
            <Button
              type="submit"
              size="touch"
              disabled={create.isPending || name.trim().length < 2}
            >
              Create household
            </Button>
            <Button type="button" size="touch" variant="outline" onClick={() => setMode("idle")}>
              Cancel
            </Button>
          </div>
        </form>
      )}
      {mode === "add" && (
        <div className="flex flex-col gap-3">
          <MemberPicker
            label="Person to add"
            value={person}
            onChange={setPerson}
            exclude={[member.id, ...(household?.members.map((m) => m.id) ?? [])]}
          />
          <RelationSelect value={relation} onChange={setRelation} />
          <div className="flex gap-2">
            <Button
              size="touch"
              disabled={!person || add.isPending}
              onClick={() => person && add.mutate(person)}
            >
              Add
            </Button>
            <Button size="touch" variant="outline" onClick={() => setMode("idle")}>
              Cancel
            </Button>
          </div>
        </div>
      )}
      <FormError message={error} />
    </SectionCard>
  );
}
