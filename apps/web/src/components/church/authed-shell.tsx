"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";

import { AppShell } from "@/components/church/app-shell";
import { Splash } from "@/components/church/splash";
import { useAuth } from "@/lib/auth/auth-provider";
import { canTakeRegisters, canUseGateOffline } from "@/lib/gate/session";
import { CloudOff } from "lucide-react";
import Link from "next/link";

export function AuthedShell({ children }: { children: React.ReactNode }) {
  const { status, me, signedOut, offline } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (status === "anonymous") {
      router.replace(signedOut ? "/login" : `/login?next=${encodeURIComponent(pathname)}`);
    }
    if (status === "authenticated" && me?.user.must_change_password) {
      router.replace("/change-password");
    }
  }, [status, me, signedOut, pathname, router]);

  if (status !== "authenticated" || !me || me.user.must_change_password) return <Splash />;
  if (offline && !pathname.startsWith("/gate") && !pathname.startsWith("/meetings")) {
    // Signed in from this phone's memory (ADR-035/040): only registers work without a connection.
    const gate = canUseGateOffline(me);
    const registers = canTakeRegisters(me);
    return (
      <AppShell>
        <div role="status" className="flex max-w-lg flex-col items-start gap-4 py-10">
          <CloudOff className="text-muted-foreground size-12" aria-hidden="true" />
          <h1 className="font-serif text-3xl font-bold">You&apos;re offline</h1>
          <p className="text-lg">
            Only registers work without a connection. This page opens again when you&apos;re back
            online.
          </p>
          <div className="flex flex-wrap gap-3">
            {gate && (
              <Link
                href="/gate"
                className="bg-primary text-primary-foreground flex min-h-14 items-center rounded-xl px-6 text-lg font-bold"
              >
                Open the gate register
              </Link>
            )}
            {registers && (
              <Link
                href="/meetings"
                className="bg-primary text-primary-foreground flex min-h-14 items-center rounded-xl px-6 text-lg font-bold"
              >
                Open my meetings
              </Link>
            )}
          </div>
        </div>
      </AppShell>
    );
  }
  return <AppShell>{children}</AppShell>;
}
