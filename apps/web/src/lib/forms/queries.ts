"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-provider";
import type {
  FormDetail,
  FormResponse,
  FormSummary,
  PublicForm,
  ResponsePage,
} from "@/lib/forms/types";

export const formKeys = {
  all: ["forms"] as const,
  list: ["forms", "list"] as const,
  one: (id: string) => ["forms", "one", id] as const,
  responses: (id: string, status: string) => ["forms", "responses", id, status] as const,
  response: (id: string, member: string | null) => ["forms", "response", id, member] as const,
  member: (id: string) => ["forms", "member", id] as const,
  public: (slug: string) => ["public-form", slug] as const,
};

function useOn(enabled = true) {
  const { status } = useAuth();
  return enabled && status === "authenticated";
}

export function useForms() {
  return useQuery({
    queryKey: formKeys.list,
    queryFn: () => api<{ items: FormSummary[] }>("/api/v1/forms"),
    enabled: useOn(),
  });
}

export function useForm(id: string | null) {
  return useQuery({
    queryKey: formKeys.one(id ?? ""),
    queryFn: () => api<FormDetail>(`/api/v1/forms/${id}`),
    enabled: useOn(!!id),
  });
}

export function useResponses(id: string, status: string) {
  return useQuery({
    queryKey: formKeys.responses(id, status),
    queryFn: () =>
      api<ResponsePage>(
        `/api/v1/forms/${id}/responses?page_size=100${status === "all" ? "" : `&status=${status}`}`,
      ),
    enabled: useOn(),
    placeholderData: keepPreviousData,
  });
}

/** One answer; for a shared phone, ``member`` picks whose changes to show. */
export function useResponse(id: string, member: string | null, enabled: boolean) {
  return useQuery({
    queryKey: formKeys.response(id, member),
    queryFn: () =>
      api<FormResponse>(`/api/v1/form-responses/${id}${member ? `?member_id=${member}` : ""}`),
    enabled: useOn(enabled),
  });
}

export function useMemberResponses(memberId: string, enabled: boolean) {
  return useQuery({
    queryKey: formKeys.member(memberId),
    queryFn: () =>
      api<{
        items: {
          id: string;
          form_id: string;
          form_title: string;
          submitted_at: string;
          review_status: string;
        }[];
      }>(`/api/v1/members/${memberId}/form-responses`),
    enabled: useOn(enabled),
  });
}

/** The public form needs no login. */
export function usePublicForm(slug: string) {
  return useQuery({
    queryKey: formKeys.public(slug),
    queryFn: () => api<PublicForm>(`/api/v1/public/forms/${slug}`),
    retry: false,
  });
}
