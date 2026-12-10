"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-provider";
import type {
  Dashboard,
  EventList,
  MemberAttendance,
  MonthlyReport,
  ReportOptions,
} from "@/lib/dashboard/types";
import { monthRange } from "@/lib/events/calendar";

export const dk = {
  dashboard: (dept: string | null) => ["dashboard", dept ?? "church"] as const,
  events: (month: string) => ["events", month] as const,
  allEvents: ["events"] as const,
  reportOptions: ["reports", "options"] as const,
  report: (month: string, dept: string | null) => ["reports", month, dept ?? "church"] as const,
  memberAttendance: (id: string, period = "month", month = "") =>
    ["members", id, "attendance", period, month] as const,
};

export function useDashboard(departmentId: string | null) {
  const { status } = useAuth();
  const q = departmentId ? `?department_id=${encodeURIComponent(departmentId)}` : "";
  return useQuery({
    queryKey: dk.dashboard(departmentId),
    queryFn: () => api<Dashboard>(`/api/v1/dashboard${q}`),
    enabled: status === "authenticated",
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  });
}

export function useEvents(month: string) {
  const { status } = useAuth();
  const { from, to } = monthRange(month);
  return useQuery({
    queryKey: dk.events(month),
    queryFn: () => api<EventList>(`/api/v1/events?from=${from}&to=${to}`),
    enabled: status === "authenticated",
    placeholderData: keepPreviousData,
  });
}

export function useReportOptions() {
  const { status } = useAuth();
  return useQuery({
    queryKey: dk.reportOptions,
    queryFn: () => api<ReportOptions>("/api/v1/reports/options"),
    enabled: status === "authenticated",
    staleTime: 5 * 60_000,
  });
}

export function reportQuery(month: string, departmentId: string | null): string {
  const params = new URLSearchParams({ month });
  if (departmentId) params.set("department_id", departmentId);
  return params.toString();
}

export function useMonthlyReport(month: string, departmentId: string | null, enabled = true) {
  const { status } = useAuth();
  return useQuery({
    queryKey: dk.report(month, departmentId),
    queryFn: () =>
      api<MonthlyReport>(`/api/v1/reports/monthly?${reportQuery(month, departmentId)}`),
    enabled: status === "authenticated" && enabled,
    placeholderData: keepPreviousData,
  });
}

export function useMemberAttendance(memberId: string, period = "month", month = "") {
  const { status } = useAuth();
  const qs = new URLSearchParams({ period, ...(month ? { month } : {}) });
  return useQuery({
    queryKey: dk.memberAttendance(memberId, period, month),
    queryFn: () => api<MemberAttendance>(`/api/v1/members/${memberId}/attendance?${qs}`),
    enabled: status === "authenticated",
    placeholderData: keepPreviousData,
  });
}
