"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { FormError } from "@/components/church/form";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import type { PastoralNote } from "@/lib/api/types";
import { formatDate } from "@/lib/members";
import { qk, usePastoralNotes } from "@/lib/queries";

const box =
  "border-border bg-surface min-h-28 w-full rounded-xl border-2 p-3 text-base focus-visible:border-primary";

/** Sensitive (ADR-011): rendered only when the API says the viewer may read notes. */
export function PastoralNotes({ memberId, canEdit }: { memberId: string; canEdit: boolean }) {
  const qc = useQueryClient();
  const notes = usePastoralNotes(memberId, true);
  const [draft, setDraft] = useState("");
  const [editing, setEditing] = useState<{ id: string; body: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const onError = (e: unknown) => setError(e instanceof ApiError ? e.message : "Could not save.");
  const refresh = () => void qc.invalidateQueries({ queryKey: qk.notes(memberId) });

  const add = useMutation({
    mutationFn: () =>
      api<PastoralNote>(`/api/v1/members/${memberId}/pastoral-notes`, {
        method: "POST",
        json: { body: draft },
      }),
    onSuccess: () => {
      setDraft("");
      setError(null);
      refresh();
    },
    onError,
  });
  const save = useMutation({
    mutationFn: (n: { id: string; body: string }) =>
      api<PastoralNote>(`/api/v1/members/${memberId}/pastoral-notes/${n.id}`, {
        method: "PATCH",
        json: { body: n.body },
      }),
    onSuccess: () => {
      setEditing(null);
      setError(null);
      refresh();
    },
    onError,
  });

  return (
    <section
      aria-labelledby="notes-heading"
      className="border-accent bg-warning-soft/60 flex flex-col gap-3 rounded-2xl border-2 p-5"
    >
      <header className="flex items-baseline justify-between gap-3">
        <h2 id="notes-heading" className="text-primary text-xl font-bold">
          Pastoral notes
        </h2>
        <span className="text-muted-foreground text-sm font-bold">
          Private · every read is logged
        </span>
      </header>
      {notes.isLoading && <p className="text-muted-foreground">Loading…</p>}
      {notes.data?.items.length === 0 && <p className="text-muted-foreground">No notes yet.</p>}
      <ul className="flex flex-col gap-4">
        {notes.data?.items.map((n) => (
          <li key={n.id} className="flex flex-col gap-1">
            {editing?.id === n.id ? (
              <>
                <label className="sr-only" htmlFor={`note-${n.id}`}>
                  Edit note
                </label>
                <textarea
                  id={`note-${n.id}`}
                  className={box}
                  value={editing.body}
                  onChange={(e) => setEditing({ id: n.id, body: e.target.value })}
                />
                <div className="flex gap-2">
                  <Button
                    size="touch"
                    disabled={save.isPending || !editing.body.trim()}
                    onClick={() => save.mutate(editing)}
                  >
                    Save
                  </Button>
                  <Button size="touch" variant="outline" onClick={() => setEditing(null)}>
                    Cancel
                  </Button>
                </div>
              </>
            ) : (
              <>
                <p className="text-lg whitespace-pre-wrap">{n.body}</p>
                <p className="text-muted-foreground text-sm">
                  {n.author} · {formatDate(n.created_at)}
                  {n.updated_at.slice(0, 16) !== n.created_at.slice(0, 16) && " · edited"}
                  {n.can_edit && (
                    <>
                      {" · "}
                      <button
                        type="button"
                        className="text-primary min-h-12 font-bold underline"
                        onClick={() => setEditing({ id: n.id, body: n.body })}
                      >
                        Edit
                      </button>
                    </>
                  )}
                </p>
              </>
            )}
          </li>
        ))}
      </ul>
      {canEdit && (
        <form
          className="flex flex-col gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (draft.trim()) add.mutate();
          }}
        >
          <label htmlFor="new-note" className="text-base font-bold">
            Add a note
          </label>
          <textarea
            id="new-note"
            className={box}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
          />
          <Button type="submit" size="touch" disabled={add.isPending || !draft.trim()}>
            Add note
          </Button>
        </form>
      )}
      <FormError message={error} />
    </section>
  );
}
