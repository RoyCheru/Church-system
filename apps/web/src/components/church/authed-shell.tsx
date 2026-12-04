"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";

import { AppShell } from "@/components/church/app-shell";
import { Splash } from "@/components/church/splash";
import { useAuth } from "@/lib/auth/auth-provider";

export function AuthedShell({ children }: { children: React.ReactNode }) {
  const { status, me, signedOut } = useAuth();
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
  return <AppShell>{children}</AppShell>;
}
