"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-provider";
import type {
  Followup,
  FollowupKind,
  FollowupPage,
  FollowupSummary,
  VisitorFilter,
  VisitorList,
} from "@/lib/followups/types";

export const fk = {
  all: ["followups"] as const,
  list: (status: string, kind: FollowupKind | null, dept: string | null) =>
    ["followups", "list", status, kind ?? "all", dept ?? "all"] as const,
  summary: ["followups", "summary"] as const,
  member: (id: string) => ["followups", "member", id] as const,
  visitors: (filter: VisitorFilter) => ["followups", "visitors", filter] as const,
};

export function useFollowups(
  status: "open" | "closed",
  kind: FollowupKind | null,
  departmentId: string | null,
  enabled = true,
) {
  const { status: auth } = useAuth();
  const params = new URLSearchParams({ status, page_size: "100" });
  if (kind) params.set("kind", kind);
  if (departmentId) params.set("department_id", departmentId);
  return useQuery({
    queryKey: fk.list(status, kind, departmentId),
    queryFn: () => api<FollowupPage>(`/api/v1/followups?${params.toString()}`),
    enabled: enabled && auth === "authenticated",
    placeholderData: keepPreviousData,
  });
}

export function useFollowupSummary(enabled = true) {
  const { status } = useAuth();
  return useQuery({
    queryKey: fk.summary,
    queryFn: () => api<FollowupSummary>("/api/v1/followups/summary"),
    enabled: enabled && status === "authenticated",
    staleTime: 60_000,
  });
}

export function useMemberFollowups(memberId: string, enabled = true) {
  const { status } = useAuth();
  return useQuery({
    queryKey: fk.member(memberId),
    queryFn: () => api<{ items: Followup[] }>(`/api/v1/members/${memberId}/followups`),
    enabled: enabled && status === "authenticated",
  });
}

export function useVisitors(filter: VisitorFilter) {
  const { status } = useAuth();
  return useQuery({
    queryKey: fk.visitors(filter),
    queryFn: () => api<VisitorList>(`/api/v1/visitors?filter=${filter}`),
    enabled: status === "authenticated",
    placeholderData: keepPreviousData,
  });
}
