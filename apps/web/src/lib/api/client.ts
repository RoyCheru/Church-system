/**
 * API client (ADR-005).
 * - Access token lives in memory only.
 * - On 401 the client refreshes once (serialised across tabs with the Web Locks API, and within
 *   a tab with a shared promise), then retries the request.
 * - Refresh/logout send credentials (the path-limited refresh cookie) and the CSRF header.
 */
import type { ApiErrorBody } from "./types";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:5050").replace(
  /\/$/,
  "",
);
const CSRF_HEADERS = { "X-Requested-With": "bhma" };

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details: Record<string, unknown> = {},
  ) {
    super(message);
  }

  /** Field errors from a 422 validation_error. */
  get fields(): Record<string, string> {
    return (this.details.fields as Record<string, string> | undefined) ?? {};
  }
}

let accessToken: string | null = null;
const listeners = new Set<(token: string | null) => void>();

export function getAccessToken(): string | null {
  return accessToken;
}

export function setAccessToken(token: string | null): void {
  accessToken = token;
  listeners.forEach((fn) => fn(token));
}

export function onAccessTokenChange(fn: (token: string | null) => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

async function toApiError(res: Response): Promise<ApiError> {
  try {
    const body = (await res.json()) as ApiErrorBody;
    return new ApiError(res.status, body.error.code, body.error.message, body.error.details);
  } catch {
    return new ApiError(res.status, "network_error", "The server could not be reached.");
  }
}

let refreshing: Promise<string | null> | null = null;
let lastRefreshOffline = false;

/**
 * Did the last refresh fail because the network was down (as opposed to the server refusing
 * the session)? Offline is not a logout (ADR-035): the gate keeps working.
 */
export function refreshFailedOffline(): boolean {
  return lastRefreshOffline;
}

async function doRefresh(): Promise<string | null> {
  try {
    const res = await fetch(`${API_URL}/api/v1/auth/refresh`, {
      method: "POST",
      credentials: "include",
      headers: CSRF_HEADERS,
    });
    lastRefreshOffline = false;
    if (!res.ok) return null;
    const body = (await res.json()) as { access_token: string };
    return body.access_token;
  } catch {
    lastRefreshOffline = true;
    return null;
  }
}

/** Refresh the access token once, however many callers ask at the same time. */
export function refreshAccessToken(): Promise<string | null> {
  if (!refreshing) {
    const locks = typeof navigator !== "undefined" ? navigator.locks : undefined;
    const run: Promise<string | null> = locks
      ? // The lock resolves with the callback's resolved value (TS types it as a nested promise).
        (locks.request("bhma-refresh", () => doRefresh()) as unknown as Promise<string | null>)
      : doRefresh();
    refreshing = run
      .then((token) => {
        // No network: keep what we have instead of signing the person out.
        if (token !== null || !lastRefreshOffline) setAccessToken(token);
        return token;
      })
      .finally(() => {
        refreshing = null;
      });
  }
  return refreshing;
}

type Options = Omit<RequestInit, "body"> & {
  json?: unknown;
  /** Multipart upload; the browser sets the boundary header. */
  form?: FormData;
  withCredentials?: boolean;
};

export async function api<T>(path: string, options: Options = {}, retried = false): Promise<T> {
  const { json, form, withCredentials, headers, ...rest } = options;
  const h = new Headers(headers);
  if (json !== undefined) h.set("Content-Type", "application/json");
  if (accessToken) h.set("Authorization", `Bearer ${accessToken}`);
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...rest,
      headers: h,
      body: form ?? (json !== undefined ? JSON.stringify(json) : undefined),
      credentials: withCredentials ? "include" : "same-origin",
    });
  } catch {
    throw new ApiError(0, "network_error", "No connection to the server. Check your internet.");
  }
  if (res.status === 401 && !retried && accessToken) {
    const token = await refreshAccessToken();
    if (token) return api<T>(path, options, true);
  }
  if (!res.ok) throw await toApiError(res);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** Fetch an authenticated file (an export) with its file name. */
export async function apiFile(path: string, fallbackName: string): Promise<File> {
  const send = () =>
    fetch(`${API_URL}${path}`, {
      headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
    });
  let res: Response;
  try {
    res = await send();
    if (res.status === 401 && (await refreshAccessToken())) res = await send();
  } catch {
    throw new ApiError(0, "network_error", "No connection to the server. Check your internet.");
  }
  if (!res.ok) throw await toApiError(res);
  const disposition = res.headers.get("Content-Disposition") ?? "";
  const name = /filename="([^"]+)"/.exec(disposition)?.[1] ?? fallbackName;
  const blob = await res.blob();
  return new File([blob], name, { type: blob.type });
}

/** Save a file the browser already holds. */
export function saveFile(file: File): void {
  const url = URL.createObjectURL(file);
  const a = document.createElement("a");
  a.href = url;
  a.download = file.name;
  a.click();
  URL.revokeObjectURL(url);
}

/** Download an authenticated file (e.g. a member's data export) and save it. */
export async function apiDownload(path: string, fallbackName: string): Promise<void> {
  saveFile(await apiFile(path, fallbackName));
}

/**
 * Share a file through the phone's share sheet (WhatsApp, email…); download it where sharing
 * files is not supported. Returns how it went. Nothing is published as a link.
 */
export async function shareFile(
  file: File,
  title: string,
): Promise<"shared" | "saved" | "cancelled"> {
  const nav = typeof navigator !== "undefined" ? navigator : undefined;
  if (nav?.canShare?.({ files: [file] }) && nav.share) {
    try {
      await nav.share({ files: [file], title });
      return "shared";
    } catch (e) {
      if (e instanceof DOMException && e.name === "AbortError") return "cancelled";
    }
  }
  saveFile(file);
  return "saved";
}

export async function logoutRequest(): Promise<void> {
  try {
    await fetch(`${API_URL}/api/v1/auth/refresh`, {
      method: "DELETE",
      credentials: "include",
      headers: CSRF_HEADERS,
    });
  } finally {
    setAccessToken(null);
  }
}
