"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-provider";
import type {
  Audience,
  AudiencePerson,
  Audiences,
  GatewayStatus,
  Message,
  MessagePage,
  Preview,
  RecipientPage,
  RecipientStatus,
  Template,
} from "@/lib/messages/types";

export const mk = {
  all: ["messages"] as const,
  list: ["messages", "list"] as const,
  one: (id: string) => ["messages", "one", id] as const,
  recipients: (id: string, status: string) => ["messages", "recipients", id, status] as const,
  audiences: ["messages", "audiences"] as const,
  templates: ["messages", "templates"] as const,
  status: ["messages", "status"] as const,
  preview: (audience: Audience, body: string) => ["messages", "preview", audience, body] as const,
  people: (audience: Audience) => ["messages", "audience-people", audience] as const,
};

function useOn(enabled: boolean) {
  const { status } = useAuth();
  return enabled && status === "authenticated";
}

/** Refresh every 10 s while something is being sent (progress), else every minute. */
export function useMessages(enabled = true) {
  return useQuery({
    queryKey: mk.list,
    queryFn: () => api<MessagePage>("/api/v1/messages?page_size=20"),
    enabled: useOn(enabled),
    refetchInterval: (q) =>
      q.state.data?.items.some((m) => m.status === "sending") ? 10_000 : 60_000,
  });
}

export function useMessage(id: string, enabled = true) {
  return useQuery({
    queryKey: mk.one(id),
    queryFn: () => api<Message>(`/api/v1/messages/${id}`),
    enabled: useOn(enabled),
    refetchInterval: (q) => (q.state.data?.status === "sending" ? 10_000 : false),
  });
}

export function useRecipients(id: string, status: RecipientStatus | "all", enabled = true) {
  const params = new URLSearchParams({ page_size: "200" });
  if (status !== "all") params.set("status", status);
  return useQuery({
    queryKey: mk.recipients(id, status),
    queryFn: () => api<RecipientPage>(`/api/v1/messages/${id}/recipients?${params.toString()}`),
    enabled: useOn(enabled),
    placeholderData: keepPreviousData,
  });
}

export function useAudiences(enabled = true) {
  return useQuery({
    queryKey: mk.audiences,
    queryFn: () => api<Audiences>("/api/v1/messages/audiences"),
    enabled: useOn(enabled),
    staleTime: 60_000,
  });
}

export function useTemplates(enabled = true) {
  return useQuery({
    queryKey: mk.templates,
    queryFn: () => api<{ items: Template[] }>("/api/v1/message-templates"),
    enabled: useOn(enabled),
    staleTime: 60_000,
  });
}

export function useGatewayStatus(enabled = true) {
  return useQuery({
    queryKey: mk.status,
    queryFn: () => api<GatewayStatus>("/api/v1/messaging/status"),
    enabled: useOn(enabled),
    refetchInterval: 60_000,
  });
}

export function usePreview(audience: Audience | null, body: string, enabled = true) {
  return useQuery({
    queryKey: mk.preview(audience ?? { kind: "everyone" }, body),
    queryFn: () =>
      api<Preview>("/api/v1/messages/preview", { method: "POST", json: { audience, body } }),
    enabled: useOn(enabled) && !!audience,
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });
}

/** Everyone in the audience, to review and untick before sending (R-51). */
export function useAudiencePeople(audience: Audience | null, enabled = true) {
  return useQuery({
    queryKey: mk.people(audience ?? { kind: "everyone" }),
    queryFn: () =>
      api<{ items: AudiencePerson[] }>("/api/v1/messages/audience-people", {
        method: "POST",
        json: { audience },
      }),
    enabled: useOn(enabled) && !!audience,
    staleTime: 30_000,
  });
}
