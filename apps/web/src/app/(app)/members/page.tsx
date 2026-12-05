"use client";

import {
  Camera,
  FileSpreadsheet,
  Plus,
  Search,
  SlidersHorizontal,
  UserPlus,
  X,
} from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";

import { SelectInput } from "@/components/church/form";
import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { MemberCard } from "@/components/members/member-card";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-provider";
import { hasAny } from "@/lib/auth/permissions";
import { canImport } from "@/lib/imports";
import { MEMBER_CHIPS, flattenDepartments, memberQuery, type ChipKey } from "@/lib/members";
import { useDepartments, useLocations, useMemberList } from "@/lib/queries";
import { cn } from "@/lib/utils";

function useDebounced(value: string, ms = 300): string {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

function AddMenu({ canAdd, canImportPeople }: { canAdd: boolean; canImportPeople: boolean }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false);
    };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);
  return (
    <div
      ref={ref}
      className="fixed right-4 bottom-28 z-30 flex flex-col items-end gap-3 lg:right-8 lg:bottom-8"
    >
      {open && (
        <div
          role="menu"
          aria-label="Add people"
          className="border-border bg-surface flex w-72 flex-col rounded-2xl border p-2 shadow-lg"
        >
          {canAdd && (
            <Link
              role="menuitem"
              href="/members/new"
              className="hover:bg-primary-soft flex min-h-14 items-center gap-3 rounded-xl px-3 text-lg font-bold"
            >
              <UserPlus className="text-primary size-6" aria-hidden="true" /> Add member
            </Link>
          )}
          {canImportPeople && (
            <>
              <Link
                role="menuitem"
                href="/members/import/photo"
                className="hover:bg-primary-soft flex min-h-14 items-center gap-3 rounded-xl px-3 text-lg font-bold"
              >
                <Camera className="text-primary size-6" aria-hidden="true" /> Scan paper register
              </Link>
              <Link
                role="menuitem"
                href="/members/import/sheet"
                className="hover:bg-primary-soft flex min-h-14 items-center gap-3 rounded-xl px-3 text-lg font-bold"
              >
                <FileSpreadsheet className="text-primary size-6" aria-hidden="true" /> Import Excel
                / CSV
              </Link>
              <Link
                role="menuitem"
                href="/members/import"
                className="text-muted-foreground hover:bg-primary-soft flex min-h-12 items-center gap-3 rounded-xl px-3 text-base"
              >
                Past imports
              </Link>
            </>
          )}
        </div>
      )}
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={open ? "Close add menu" : "Add people"}
        onClick={() => setOpen((o) => !o)}
        className="bg-accent text-accent-foreground flex size-16 items-center justify-center rounded-full shadow-lg"
      >
        {open ? (
          <X className="size-7" aria-hidden="true" />
        ) : (
          <Plus className="size-8" strokeWidth={2.5} aria-hidden="true" />
        )}
      </button>
    </div>
  );
}

export default function MembersPage() {
  const { me } = useAuth();
  const [q, setQ] = useState("");
  const [chip, setChip] = useState<ChipKey>("all");
  const [departmentId, setDepartmentId] = useState("");
  const [location, setLocation] = useState("");
  const [filtersOpen, setFiltersOpen] = useState(false);
  const search = useDebounced(q);
  const query = useMemo(
    () => memberQuery({ q: search, chip, departmentId, location }),
    [search, chip, departmentId, location],
  );

  const canView = hasAny(me, ["members.view"]);
  const list = useMemberList(query, canView);
  const departments = useDepartments(canView);
  const locations = useLocations(canView);
  const first = list.data?.pages[0];
  const items = list.data?.pages.flatMap((p) => p.items) ?? [];
  const counts = first?.counts;
  const filtersActive = Boolean(departmentId || location);

  return (
    <RequireNav nav="members">
      <PageHeader
        title="Members"
        subtitle={
          counts
            ? `${counts.people} people · ${counts.men} men · ${counts.women} women · ${counts.children} children`
            : " "
        }
      />

      <div className="flex flex-col gap-4 pb-24">
        <div className="relative">
          <Search
            className="text-muted-foreground pointer-events-none absolute top-1/2 left-5 size-6 -translate-y-1/2"
            aria-hidden="true"
          />
          <input
            type="search"
            aria-label="Search members"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder={
              first?.can_search_phone === false
                ? "Search name or location"
                : "Search name, phone or location"
            }
            className="border-border bg-surface focus-visible:border-primary min-h-14 w-full rounded-2xl border-2 pr-4 pl-14 text-lg shadow-sm"
          />
        </div>

        <div className="flex items-center gap-2">
          <div
            role="group"
            aria-label="Show"
            className="-mx-1 flex flex-1 gap-2 overflow-x-auto px-1 pb-1"
          >
            {MEMBER_CHIPS.map((c) => (
              <button
                key={c.key}
                type="button"
                aria-pressed={chip === c.key}
                onClick={() => setChip(c.key)}
                className={cn(
                  "min-h-12 shrink-0 rounded-full border-2 px-5 text-base font-bold",
                  chip === c.key
                    ? "border-primary bg-primary text-primary-foreground"
                    : "border-border bg-surface text-primary",
                )}
              >
                {c.label}
              </button>
            ))}
          </div>
          <button
            type="button"
            aria-expanded={filtersOpen}
            onClick={() => setFiltersOpen((o) => !o)}
            className={cn(
              "flex min-h-12 shrink-0 items-center gap-2 rounded-full border-2 px-4 text-base font-bold",
              filtersActive ? "border-primary text-primary" : "border-border text-foreground",
            )}
          >
            <SlidersHorizontal className="size-5" aria-hidden="true" />
            <span className="sr-only sm:not-sr-only">Filters</span>
            {filtersActive && <span className="sr-only">(on)</span>}
          </button>
        </div>

        {filtersOpen && (
          <div className="border-border bg-surface grid gap-3 rounded-2xl border p-4 sm:grid-cols-2">
            <label className="flex flex-col gap-1.5">
              <span className="text-base font-bold">Department</span>
              <SelectInput value={departmentId} onChange={(e) => setDepartmentId(e.target.value)}>
                <option value="">All departments</option>
                {flattenDepartments(departments.data?.items ?? []).map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.label}
                  </option>
                ))}
              </SelectInput>
            </label>
            <label className="flex flex-col gap-1.5">
              <span className="text-base font-bold">Location</span>
              <SelectInput value={location} onChange={(e) => setLocation(e.target.value)}>
                <option value="">All locations</option>
                {(locations.data?.items ?? []).map((l) => (
                  <option key={l} value={l}>
                    {l}
                  </option>
                ))}
              </SelectInput>
            </label>
            {filtersActive && (
              <Button
                variant="outline"
                size="touch"
                className="sm:col-span-2"
                onClick={() => {
                  setDepartmentId("");
                  setLocation("");
                }}
              >
                Clear filters
              </Button>
            )}
          </div>
        )}

        {list.isLoading ? (
          <SectionCardSkeleton rows={6} />
        ) : list.isError ? (
          <p role="alert" className="text-error text-lg font-bold">
            {list.error instanceof ApiError ? list.error.message : "Could not load members."}
          </p>
        ) : items.length === 0 ? (
          <div className="border-border bg-surface flex flex-col items-center gap-3 rounded-2xl border p-8 text-center">
            <p className="text-lg font-bold">No one matches.</p>
            <p className="text-muted-foreground text-base">
              {q || chip !== "all" || filtersActive
                ? "Try a different name, chip or filter."
                : "Add the first member to get started."}
            </p>
          </div>
        ) : (
          <>
            <p className="text-muted-foreground text-base" aria-live="polite">
              Showing {items.length} of {first?.total ?? items.length}
            </p>
            <ul className="flex flex-col gap-3" aria-label="Members">
              {items.map((m) => (
                <MemberCard key={m.id} member={m} />
              ))}
            </ul>
            {list.hasNextPage && (
              <Button
                variant="outline"
                size="xl"
                disabled={list.isFetchingNextPage}
                onClick={() => void list.fetchNextPage()}
              >
                {list.isFetchingNextPage ? "Loading…" : "Load more"}
              </Button>
            )}
          </>
        )}
      </div>

      {(first?.can_add || canImport(me)) && (
        <AddMenu canAdd={Boolean(first?.can_add)} canImportPeople={canImport(me)} />
      )}
    </RequireNav>
  );
}
