"use client";

import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api/client";
import type {
  ChurchSettings,
  DeletionRequest,
  DepartmentDetail,
  DepartmentTree,
  HandoverState,
  ImportHistory,
  ImportView,
  MemberDetail,
  MemberList,
  Page,
  PastoralNote,
  PermissionDef,
  Role,
  User,
} from "@/lib/api/types";
import { useAuth } from "@/lib/auth/auth-provider";

export const qk = {
  settings: ["settings"] as const,
  notifications: ["notifications"] as const,
  users: ["users"] as const,
  user: (id: string) => ["users", id] as const,
  roles: ["roles"] as const,
  permissions: ["permissions"] as const,
  members: ["members"] as const,
  memberList: (query: string) => ["members", "list", query] as const,
  member: (id: string) => ["members", id] as const,
  notes: (id: string) => ["members", id, "notes"] as const,
  locations: ["members", "locations"] as const,
  departments: ["departments"] as const,
  department: (id: string) => ["departments", id] as const,
  deletionRequests: ["deletion-requests"] as const,
  handovers: ["bishop-handovers"] as const,
  imports: ["imports"] as const,
  importBatch: (id: string) => ["imports", id] as const,
};

export function useChurchSettings() {
  const { status } = useAuth();
  return useQuery({
    queryKey: qk.settings,
    queryFn: () => api<ChurchSettings>("/api/v1/settings"),
    enabled: status === "authenticated",
    staleTime: 5 * 60_000,
  });
}

export type NotificationItem = {
  id: string;
  kind: string;
  title: string;
  body: string | null;
  link: string | null;
  read_at: string | null;
  created_at: string;
};

export function useNotifications() {
  const { status } = useAuth();
  return useQuery({
    queryKey: qk.notifications,
    queryFn: () =>
      api<Page<NotificationItem> & { unread_count: number }>("/api/v1/notifications?page_size=50"),
    enabled: status === "authenticated",
    refetchInterval: 60_000,
  });
}

export function useUsers(enabled = true) {
  return useQuery({
    queryKey: qk.users,
    queryFn: () => api<Page<User>>("/api/v1/users?page_size=100"),
    enabled,
  });
}

export function useUser(id: string) {
  return useQuery({ queryKey: qk.user(id), queryFn: () => api<User>(`/api/v1/users/${id}`) });
}

export function useRoles(enabled = true) {
  return useQuery({
    queryKey: qk.roles,
    queryFn: () => api<{ items: Role[] }>("/api/v1/roles"),
    enabled,
  });
}

export function usePermissionCatalogue(enabled = true) {
  return useQuery({
    queryKey: qk.permissions,
    queryFn: () => api<{ items: PermissionDef[] }>("/api/v1/permissions"),
    enabled,
    staleTime: Infinity,
  });
}

/** Infinite member list; ``query`` is built by memberQuery() without page params. */
export function useMemberList(query: string, enabled = true) {
  return useInfiniteQuery({
    queryKey: qk.memberList(query),
    queryFn: ({ pageParam }) => api<MemberList>(`/api/v1/members?${query}&page=${pageParam}`),
    initialPageParam: 1,
    getNextPageParam: (last) =>
      last.page * last.page_size < last.total ? last.page + 1 : undefined,
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useMember(id: string) {
  return useQuery({
    queryKey: qk.member(id),
    queryFn: () => api<MemberDetail>(`/api/v1/members/${id}`),
  });
}

export function usePastoralNotes(id: string, enabled: boolean) {
  return useQuery({
    queryKey: qk.notes(id),
    queryFn: () => api<{ items: PastoralNote[] }>(`/api/v1/members/${id}/pastoral-notes`),
    enabled,
  });
}

export function useLocations(enabled = true) {
  return useQuery({
    queryKey: qk.locations,
    queryFn: () => api<{ items: string[] }>("/api/v1/members/locations"),
    enabled,
    staleTime: 5 * 60_000,
  });
}

export function useDepartments(enabled = true) {
  return useQuery({
    queryKey: qk.departments,
    queryFn: () => api<DepartmentTree>("/api/v1/departments"),
    enabled,
  });
}

export function useDepartment(id: string) {
  return useQuery({
    queryKey: qk.department(id),
    queryFn: () => api<DepartmentDetail>(`/api/v1/departments/${id}`),
  });
}

export function useDeletionRequests(enabled = true) {
  return useQuery({
    queryKey: qk.deletionRequests,
    queryFn: () =>
      api<{ items: DeletionRequest[]; can_approve: boolean }>(
        "/api/v1/deletion-requests?status=pending",
      ),
    enabled,
  });
}

export function useHandovers(enabled = true) {
  return useQuery({
    queryKey: qk.handovers,
    queryFn: () => api<HandoverState>("/api/v1/bishop-handovers"),
    enabled,
  });
}

export function useImportHistory(enabled = true) {
  const { status } = useAuth();
  return useQuery({
    queryKey: qk.imports,
    queryFn: () => api<ImportHistory>("/api/v1/imports?page_size=50"),
    enabled: enabled && status === "authenticated",
  });
}

export function useImport(id: string) {
  const { status } = useAuth();
  return useQuery({
    queryKey: qk.importBatch(id),
    queryFn: () => api<ImportView>(`/api/v1/imports/${id}`),
    enabled: status === "authenticated",
    // Page images use signed links that expire after 10 minutes.
    staleTime: 60_000,
    refetchInterval: 8 * 60_000,
  });
}
