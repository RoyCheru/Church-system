"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Field, FormError, Notice, SelectInput, TextInput } from "@/components/church/form";
import { SectionCard } from "@/components/church/section-card";
import { MemberPicker } from "@/components/members/member-picker";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import type { BishopHandover, MemberRef } from "@/lib/api/types";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatDate } from "@/lib/members";
import { qk, useHandovers } from "@/lib/queries";

/** ADR-031: Bishop starts → Super Admin confirms → new Bishop places the previous one. */
export function BishopHandoverCard() {
  const { me } = useAuth();
  const qc = useQueryClient();
  const roles = new Set(me?.user.roles.map((r) => r.system_key) ?? []);
  const involved = roles.has("bishop") || roles.has("super_admin");
  const state = useHandovers(involved);
  const [to, setTo] = useState<MemberRef | null>(null);
  const [note, setNote] = useState("");
  const [placeRole, setPlaceRole] = useState("");
  const [error, setError] = useState<string | null>(null);
  const done = () => {
    setError(null);
    setTo(null);
    setNote("");
    void qc.invalidateQueries({ queryKey: qk.handovers });
    void qc.invalidateQueries({ queryKey: qk.users });
  };
  const onError = (e: unknown) => setError(e instanceof ApiError ? e.message : "Could not save.");
  const act = useMutation({
    mutationFn: ({ path, json }: { path: string; json?: unknown }) =>
      api<BishopHandover>(`/api/v1/bishop-handovers${path}`, { method: "POST", json: json ?? {} }),
    onSuccess: done,
    onError,
  });

  if (!involved || !state.data) return null;
  const h = state.data.current;
  const myId = me?.user.id;
  const isBishop = roles.has("bishop");
  const isAdmin = roles.has("super_admin");

  return (
    <SectionCard
      id="bishop-handover"
      title="Bishop role"
      subtitle="Handing over needs the Bishop and a Super Admin. Every step is logged."
    >
      {!h && isBishop && (
        <div className="flex flex-col gap-3">
          <MemberPicker
            label="Hand over the Bishop role to"
            value={to}
            onChange={setTo}
            exclude={me?.user.member_id ? [me.user.member_id] : []}
            hint="They need a login. A Super Admin can invite them first."
          />
          {to && (
            <>
              <Field label="Note for the Super Admin" hint="Optional">
                {(p) => <TextInput {...p} value={note} onChange={(e) => setNote(e.target.value)} />}
              </Field>
              <Notice tone="warning">
                When a Super Admin confirms, {to.full_name} becomes Bishop and you lose the Bishop
                role. They then choose your new role.
              </Notice>
              <Button
                size="touch"
                disabled={act.isPending}
                onClick={() =>
                  act.mutate({ path: "", json: { to_member_id: to.id, note: note || null } })
                }
              >
                Start handover
              </Button>
            </>
          )}
        </div>
      )}
      {!h && !isBishop && <p className="text-muted-foreground">No handover in progress.</p>}

      {h?.status === "pending" && (
        <div className="flex flex-col gap-3">
          <p className="text-lg">
            <strong>{h.from.name}</strong> wants to hand over to <strong>{h.to.name}</strong>{" "}
            <span className="text-muted-foreground">({formatDate(h.created_at)})</span>
          </p>
          {h.note && <p className="text-muted-foreground whitespace-pre-wrap">{h.note}</p>}
          {isAdmin && myId !== h.from.user_id && myId !== h.to.user_id ? (
            <div className="flex flex-wrap gap-2">
              <Button
                size="touch"
                disabled={act.isPending}
                onClick={() => act.mutate({ path: `/${h.id}/confirm` })}
              >
                Confirm handover
              </Button>
              <Button
                size="touch"
                variant="outline"
                disabled={act.isPending}
                onClick={() => act.mutate({ path: `/${h.id}/reject` })}
              >
                Don&apos;t confirm
              </Button>
            </div>
          ) : (
            <p className="text-muted-foreground">Waiting for a Super Admin to confirm.</p>
          )}
          {myId === h.from.user_id && (
            <Button
              size="touch"
              variant="ghost"
              className="self-start"
              disabled={act.isPending}
              onClick={() => act.mutate({ path: `/${h.id}/cancel` })}
            >
              Cancel handover
            </Button>
          )}
        </div>
      )}

      {h?.status === "confirmed" &&
        (myId === h.to.user_id ? (
          <div className="flex flex-col gap-3">
            <Notice tone="success">You are now the Bishop.</Notice>
            <Field label={`New role for ${h.from.name}`}>
              {(p) => (
                <SelectInput
                  {...p}
                  value={placeRole}
                  onChange={(e) => setPlaceRole(e.target.value)}
                >
                  <option value="">No role (member only)</option>
                  {state.data.placement_roles.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.name}
                    </option>
                  ))}
                </SelectInput>
              )}
            </Field>
            <Button
              size="touch"
              disabled={act.isPending}
              onClick={() =>
                act.mutate({
                  path: `/${h.id}/place-previous`,
                  json: { role_id: placeRole || null },
                })
              }
            >
              Finish handover
            </Button>
          </div>
        ) : (
          <p className="text-lg">
            {h.to.name} is now the Bishop and will choose {h.from.name}&apos;s new role.
          </p>
        ))}
      <FormError message={error} />
    </SectionCard>
  );
}
