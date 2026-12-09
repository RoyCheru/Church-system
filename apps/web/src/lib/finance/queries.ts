"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-provider";
import type {
  Collection,
  CollectionPage,
  FinanceAudit,
  FinanceOptions,
  FinanceSummary,
  Giving,
} from "@/lib/finance/types";

export const fk = {
  all: ["finance"] as const,
  summary: (month: string) => ["finance", "summary", month] as const,
  list: (month: string) => ["finance", "list", month] as const,
  mine: ["finance", "mine"] as const,
  one: (id: string) => ["finance", "one", id] as const,
  options: (date: string) => ["finance", "options", date] as const,
  members: (q: string) => ["finance", "members", q] as const,
  audit: ["finance", "audit"] as const,
  giving: (member: string, year: number) => ["finance", "giving", member, year] as const,
};

function useOn(enabled: boolean) {
  const { status } = useAuth();
  return enabled && status === "authenticated";
}

export function useFinanceSummary(month: string, enabled = true) {
  return useQuery({
    queryKey: fk.summary(month),
    queryFn: () => api<FinanceSummary>(`/api/v1/finance/summary?month=${month}`),
    enabled: useOn(enabled),
    placeholderData: keepPreviousData,
  });
}

export function useCollections(month: string, enabled = true) {
  return useQuery({
    queryKey: fk.list(month),
    queryFn: () => api<CollectionPage>(`/api/v1/collections?month=${month}&page_size=200`),
    enabled: useOn(enabled),
    placeholderData: keepPreviousData,
  });
}

export function useAwaitingMe(enabled = true) {
  return useQuery({
    queryKey: fk.mine,
    queryFn: () => api<CollectionPage>("/api/v1/collections?status=mine&page_size=50"),
    enabled: useOn(enabled),
  });
}

export function useCollection(id: string | null) {
  return useQuery({
    queryKey: fk.one(id ?? ""),
    queryFn: () => api<Collection>(`/api/v1/collections/${id}`),
    enabled: useOn(!!id),
  });
}

export function useFinanceOptions(date: string, enabled = true) {
  return useQuery({
    queryKey: fk.options(date),
    queryFn: () => api<FinanceOptions>(`/api/v1/finance/options?date=${date}`),
    enabled: useOn(enabled) && /^\d{4}-\d{2}-\d{2}$/.test(date),
    placeholderData: keepPreviousData,
  });
}

export function useGiverSearch(q: string, enabled = true) {
  return useQuery({
    queryKey: fk.members(q),
    queryFn: () =>
      api<{ items: { id: string; name: string }[] }>(
        `/api/v1/finance/members?q=${encodeURIComponent(q)}`,
      ),
    enabled: useOn(enabled) && q.trim().length >= 2,
    placeholderData: keepPreviousData,
  });
}

export function useFinanceAudit(enabled = true) {
  return useQuery({
    queryKey: fk.audit,
    queryFn: () => api<FinanceAudit>("/api/v1/finance/audit?page_size=100"),
    enabled: useOn(enabled),
  });
}

/** Each read is audited on the server (AC3): no background refetching. */
export function useGiving(memberId: string, year: number, enabled = true) {
  return useQuery({
    queryKey: fk.giving(memberId, year),
    queryFn: () => api<Giving>(`/api/v1/members/${memberId}/giving?year=${year}`),
    enabled: useOn(enabled),
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
}
