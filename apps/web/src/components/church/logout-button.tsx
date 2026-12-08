"use client";

import { LogOut } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { useAuth } from "@/lib/auth/auth-provider";
import { pendingCount } from "@/lib/gate/outbox";
import { syncOutbox } from "@/lib/gate/remote";

/**
 * Logging out wipes this phone's offline data (ADR-035, ADR-040), so first send anything still queued.
 * If that's impossible (offline), say how many check-ins would be lost and ask.
 */
export function LogoutButton() {
  const { logout } = useAuth();
  const [unsent, setUnsent] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);

  const start = async () => {
    setBusy(true);
    try {
      let left = 0;
      try {
        left = await pendingCount();
        if (left > 0) {
          await syncOutbox().catch(() => undefined);
          left = await pendingCount();
        }
      } catch {
        left = 0; // no local store (private browsing): nothing to lose
      }
      if (left > 0) setUnsent(left);
      else await logout();
    } finally {
      setBusy(false);
    }
  };

  if (unsent !== null) {
    return (
      <div
        role="alert"
        className="border-error/40 bg-error-soft flex flex-col gap-3 rounded-xl border-2 p-4"
      >
        <p className="text-error text-base font-bold">
          {unsent === 1 ? "1 register record hasn't" : `${unsent} register records haven't`} reached
          the server yet. Logging out now deletes {unsent === 1 ? "it" : "them"} from this phone.
          Connect to the internet first if you can.
        </p>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="touch" onClick={() => setUnsent(null)}>
            Stay signed in
          </Button>
          <Button variant="danger" size="touch" onClick={() => void logout()}>
            Log out anyway
          </Button>
        </div>
      </div>
    );
  }
  return (
    <Button variant="danger" size="xl" disabled={busy} onClick={() => void start()}>
      <LogOut className="size-5" aria-hidden="true" /> Log out
    </Button>
  );
}
