import { Suspense } from "react";

import { AuthedShell } from "@/components/church/authed-shell";
import { Splash } from "@/components/church/splash";

// The signed-in area is rendered on the client (auth lives in memory); Suspense lets the
// build prerender the splash while URL-dependent hooks resolve at runtime.
export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={<Splash />}>
      <AuthedShell>{children}</AuthedShell>
    </Suspense>
  );
}
