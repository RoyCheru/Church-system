"use client";

import { useQuery } from "@tanstack/react-query";
import { Search, X } from "lucide-react";
import { useEffect, useId, useState } from "react";

import { api } from "@/lib/api/client";
import type { MemberList, MemberRef } from "@/lib/api/types";
import { CATEGORY_LABEL } from "@/lib/members";

import { MemberAvatar } from "./member-bits";

function useDebounced<T>(value: T, ms = 250): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

/** Search-as-you-type member chooser. Only shows members the API lets this user see. */
export function MemberPicker({
  label,
  value,
  onChange,
  exclude = [],
  filter,
  hint,
  error,
}: {
  label: string;
  value: MemberRef | null;
  onChange: (m: MemberRef | null) => void;
  exclude?: string[];
  filter?: string;
  hint?: string;
  error?: string;
}) {
  const id = useId();
  const [q, setQ] = useState("");
  const query = useDebounced(q);
  const results = useQuery({
    queryKey: ["members", "picker", query, filter ?? ""],
    queryFn: () =>
      api<MemberList>(
        `/api/v1/members?page_size=8&q=${encodeURIComponent(query)}${filter ? `&${filter}` : ""}`,
      ),
    enabled: query.trim().length >= 2 && value === null,
  });
  const items = (results.data?.items ?? []).filter((m) => !exclude.includes(m.id));

  if (value) {
    return (
      <div className="flex flex-col gap-1.5">
        <span className="text-base font-bold">{label}</span>
        <div className="border-border bg-surface flex min-h-12 items-center gap-3 rounded-xl border-2 px-3">
          <MemberAvatar name={value.full_name} category={value.category} />
          <span className="flex-1 text-lg">{value.full_name}</span>
          <button
            type="button"
            onClick={() => onChange(null)}
            aria-label={`Clear ${label}`}
            className="text-muted-foreground hover:text-foreground flex size-12 items-center justify-center"
          >
            <X className="size-5" aria-hidden="true" />
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-base font-bold">
        {label}
      </label>
      <div className="relative">
        <Search
          className="text-muted-foreground pointer-events-none absolute top-1/2 left-4 size-5 -translate-y-1/2"
          aria-hidden="true"
        />
        <input
          id={id}
          type="search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Type a name…"
          autoComplete="off"
          aria-invalid={error ? true : undefined}
          className="border-border bg-surface focus-visible:border-primary aria-invalid:border-error min-h-12 w-full rounded-xl border-2 pr-4 pl-12 text-base"
        />
      </div>
      {(error || hint) && (
        <p className={error ? "text-error text-sm font-bold" : "text-muted-foreground text-sm"}>
          {error ?? hint}
        </p>
      )}
      {query.trim().length >= 2 && (
        <ul
          aria-label={`${label} results`}
          className="border-border bg-surface flex flex-col rounded-xl border"
        >
          {results.isLoading && <li className="text-muted-foreground p-3">Searching…</li>}
          {!results.isLoading && items.length === 0 && (
            <li className="text-muted-foreground p-3">No one found.</li>
          )}
          {items.map((m) => (
            <li key={m.id} className="border-border border-t first:border-t-0">
              <button
                type="button"
                onClick={() => {
                  onChange({ id: m.id, full_name: m.full_name, category: m.category });
                  setQ("");
                }}
                className="hover:bg-primary-soft/60 flex min-h-12 w-full items-center gap-3 px-3 py-2 text-left"
              >
                <MemberAvatar name={m.full_name} category={m.category} status={m.status} />
                <span className="flex flex-col">
                  <span className="text-lg font-bold">{m.full_name}</span>
                  <span className="text-muted-foreground text-sm">
                    {[CATEGORY_LABEL[m.category], m.location].filter(Boolean).join(" · ")}
                  </span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
