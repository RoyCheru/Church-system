"use client";

import { Restricted } from "@/components/church/restricted";
import { useAuth } from "@/lib/auth/auth-provider";

export default function RestrictedPage() {
  const { me } = useAuth();
  return <Restricted homeHref={me?.home ?? "/"} />;
}
