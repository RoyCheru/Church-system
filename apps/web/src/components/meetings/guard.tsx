"use client";

import { Restricted } from "@/components/church/restricted";
import { useAuth } from "@/lib/auth/auth-provider";
import { canTakeRegisters } from "@/lib/gate/session";

/** Meetings pages: register takers and meeting managers only (UI hint; the API enforces). */
export function MeetingsGuard({ children }: { children: React.ReactNode }) {
  const { me } = useAuth();
  if (!canTakeRegisters(me)) return <Restricted homeHref={me?.home ?? "/"} />;
  return <>{children}</>;
}
