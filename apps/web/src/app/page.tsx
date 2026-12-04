"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { Splash } from "@/components/church/splash";
import { useAuth } from "@/lib/auth/auth-provider";

export default function Home() {
  const { status, me } = useAuth();
  const router = useRouter();
  useEffect(() => {
    if (status === "anonymous") router.replace("/login");
    if (status === "authenticated" && me) {
      router.replace(me.user.must_change_password ? "/change-password" : me.home);
    }
  }, [status, me, router]);
  return <Splash />;
}
