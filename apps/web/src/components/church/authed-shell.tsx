"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";

import { AppShell } from "@/components/church/app-shell";
import { Splash } from "@/components/church/splash";
import { useAuth } from "@/lib/auth/auth-provider";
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
  if (offline && !pathname.startsWith("/gate")) {
    // Signed in from this phone's memory (ADR-035): only the gate works without a connection.
    return (
      <AppShell>
        <div role="status" className="flex max-w-lg flex-col items-start gap-4 py-10">
          <CloudOff className="text-muted-foreground size-12" aria-hidden="true" />
          <h1 className="font-serif text-3xl font-bold">You&apos;re offline</h1>
          <p className="text-lg">
            Only the gate register works without a connection. This page opens again when
            you&apos;re back online.
          </p>
          <Link
            href="/gate"
            className="bg-primary text-primary-foreground flex min-h-14 items-center rounded-xl px-6 text-lg font-bold"
          >
            Open the gate register
          </Link>
        </div>
      </AppShell>
    );
  }
  return <AppShell>{children}</AppShell>;
}
