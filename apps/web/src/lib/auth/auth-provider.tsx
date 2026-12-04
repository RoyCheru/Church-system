"use client";

import { useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

import {
  api,
  logoutRequest,
  onAccessTokenChange,
  refreshAccessToken,
  setAccessToken,
} from "@/lib/api/client";
import type { Me } from "@/lib/api/types";

type Status = "loading" | "authenticated" | "anonymous";

type AuthContextValue = {
  status: Status;
  me: Me | null;
  /** True after a deliberate logout, so guards send people to a plain /login. */
  signedOut: boolean;
  login: (identifier: string, password: string) => Promise<Me>;
  logout: () => Promise<void>;
  reload: () => Promise<void>;
  setMe: (me: Me) => void;
};

const AuthContext = createContext<AuthContextValue | null>(null);

type LoginResponse = Me & { access_token: string };

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState<Status>("loading");
  const [me, setMeState] = useState<Me | null>(null);
  const [signedOut, setSignedOut] = useState(false);

  const setMe = useCallback((value: Me) => {
    setMeState(value);
    setStatus("authenticated");
  }, []);

  const reload = useCallback(async () => {
    const token = await refreshAccessToken();
    if (!token) {
      setMeState(null);
      setStatus("anonymous");
      return;
    }
    try {
      setMe(await api<Me>("/api/v1/auth/me"));
    } catch {
      setMeState(null);
      setStatus("anonymous");
    }
  }, [setMe]);

  useEffect(() => {
    // Silent session restore on load (refresh cookie → access token → /me).
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void reload();
  }, [reload]);

  useEffect(
    () =>
      onAccessTokenChange((token) => {
        if (token === null) {
          setMeState(null);
          setStatus("anonymous");
        }
      }),
    [],
  );

  const login = useCallback(
    async (identifier: string, password: string) => {
      const res = await api<LoginResponse>("/api/v1/auth/login", {
        method: "POST",
        json: { identifier, password },
        withCredentials: true,
      });
      const { access_token, ...rest } = res;
      setAccessToken(access_token);
      setSignedOut(false);
      setMe(rest);
      return rest;
    },
    [setMe],
  );

  const logout = useCallback(async () => {
    setSignedOut(true);
    await logoutRequest();
    queryClient.clear();
    setMeState(null);
    setStatus("anonymous");
  }, [queryClient]);

  const value = useMemo(
    () => ({ status, me, signedOut, login, logout, reload, setMe }),
    [status, me, signedOut, login, logout, reload, setMe],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
