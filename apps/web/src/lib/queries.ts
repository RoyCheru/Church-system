"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api/client";
import type { ChurchSettings, Page, PermissionDef, Role, User } from "@/lib/api/types";
import { useAuth } from "@/lib/auth/auth-provider";

export const qk = {
  settings: ["settings"] as const,
  notifications: ["notifications"] as const,
  users: ["users"] as const,
  user: (id: string) => ["users", id] as const,
  roles: ["roles"] as const,
  permissions: ["permissions"] as const,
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
