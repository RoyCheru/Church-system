"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api/client";
import type { Category } from "@/lib/api/types";
import type { AbsentPerson } from "@/lib/attendance/format";
import { useAuth } from "@/lib/auth/auth-provider";

export type ServiceInfo = {
  id: string;
  date: string;
  start_time: string;
  title: string;
  status: string;
};

export type AbsentView = {
  date: string;
  service_id: string;
  visitor_weeks: number;
  count: number;
  people: AbsentPerson[];
};

export type BackfillPerson = {
  id: string;
  full_name: string;
  category: Category;
  status: string;
  location: string | null;
  present: boolean;
  method: "gate" | "early_arrival_by_leader" | "backfill" | null;
};

export type ServiceBackfill = {
  service: ServiceInfo;
  editable: boolean;
  people: BackfillPerson[];
  saved?: { added: number; removed: number };
};

export type MemberBackfill = {
  window: { start: string; end: string };
  sundays: { date: string; present: boolean; method: string | null; has_service: boolean }[];
  saved?: { added: number; removed: number };
};

export type PhotoLine = { written: string | null; match: { id: string; full_name: string } | null };

export const ak = {
  all: ["attendance"] as const,
  day: (date: string) => ["attendance", "day", date] as const,
  absent: (sid: string, dept: string) => ["attendance", "absent", sid, dept] as const,
  backfill: (sid: string) => ["attendance", "backfill", sid] as const,
  member: (id: string) => ["attendance", "member-backfill", id] as const,
};

function useOn(enabled = true) {
  const { status } = useAuth();
  return enabled && status === "authenticated";
}

export function useServicesOn(date: string) {
  return useQuery({
    queryKey: ak.day(date),
    queryFn: () => api<{ date: string; services: ServiceInfo[] }>(`/api/v1/services?date=${date}`),
    enabled: useOn(!!date),
  });
}

export function useAbsent(serviceId: string | null, departmentId: string | null) {
  return useQuery({
    queryKey: ak.absent(serviceId ?? "", departmentId ?? ""),
    queryFn: () =>
      api<AbsentView>(
        `/api/v1/services/${serviceId}/absent${departmentId ? `?department_id=${departmentId}` : ""}`,
      ),
    enabled: useOn(!!serviceId),
    placeholderData: keepPreviousData,
  });
}

export function useServiceBackfill(serviceId: string | null, enabled: boolean) {
  return useQuery({
    queryKey: ak.backfill(serviceId ?? ""),
    queryFn: () => api<ServiceBackfill>(`/api/v1/services/${serviceId}/backfill`),
    enabled: useOn(enabled && !!serviceId),
  });
}

export function useMemberBackfill(memberId: string | null, enabled: boolean) {
  return useQuery({
    queryKey: ak.member(memberId ?? ""),
    queryFn: () => api<MemberBackfill>(`/api/v1/members/${memberId}/backfill`),
    enabled: useOn(enabled && !!memberId),
  });
}

export function useBackfillWindow(enabled: boolean) {
  return useQuery({
    queryKey: ["attendance", "window"],
    queryFn: () => api<{ window: { start: string; end: string } }>("/api/v1/backfill/sundays"),
    enabled: useOn(enabled),
  });
}

export function saveServiceBackfill(serviceId: string, present: string[]) {
  return api<ServiceBackfill>(`/api/v1/services/${serviceId}/backfill`, {
    method: "PUT",
    json: { present },
  });
}

export function saveMemberBackfill(memberId: string, dates: string[]) {
  return api<MemberBackfill>(`/api/v1/members/${memberId}/backfill`, {
    method: "PUT",
    json: { dates },
  });
}

export function setUpSunday(date: string) {
  return api<{ date: string; services: ServiceInfo[] }>(
    `/api/v1/backfill/sundays/${date}/services`,
    { method: "POST" },
  );
}

export function readRegisterPhoto(serviceId: string, file: File) {
  const form = new FormData();
  form.append("file", file);
  return api<{ lines: PhotoLine[] }>(`/api/v1/services/${serviceId}/backfill/photo`, {
    method: "POST",
    form,
  });
}

export function setAbsenceReason(
  serviceId: string,
  memberId: string,
  reason: string,
  note: string | null,
) {
  return api(`/api/v1/services/${serviceId}/absence-reasons/${memberId}`, {
    method: "PUT",
    json: { reason, note },
  });
}

/** The most recent Sunday on or before ``today`` (YYYY-MM-DD, church time). */
export function lastSunday(today: string): string {
  const d = new Date(`${today}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() - d.getUTCDay());
  return d.toISOString().slice(0, 10);
}

export function addDays(iso: string, days: number): string {
  const d = new Date(`${iso}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}
