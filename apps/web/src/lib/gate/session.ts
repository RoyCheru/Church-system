/**
 * The signed-in user, remembered on this phone so the gate and department registers open
 * without a signal (ADR-035, ADR-040). Only users who can take a register are remembered, and
 * everything goes on logout or when a different person signs in on the same phone.
 */
import type { Me } from "@/lib/api/types";
import { clearGateData, getMeta, setMeta } from "@/lib/gate/db";

const KEY = "me";

export function canUseGateOffline(me: Me | null | undefined): boolean {
  return me?.permissions["attendance.gate"] === "church";
}

export function canTakeRegisters(me: Me | null | undefined): boolean {
  return Boolean(
    me && ("meetings.take_register" in me.permissions || "meetings.manage" in me.permissions),
  );
}

/** Who may work offline on this phone: gate users and register takers. */
export function canWorkOffline(me: Me | null | undefined): boolean {
  return canUseGateOffline(me) || canTakeRegisters(me);
}

function available(): boolean {
  return typeof indexedDB !== "undefined";
}

export async function rememberGateUser(me: Me): Promise<void> {
  if (!available()) return;
  try {
    const previous = await getMeta<Me>(KEY);
    if (previous && previous.user.id !== me.user.id) await clearGateData();
    if (canWorkOffline(me)) await setMeta(KEY, me);
    else if (previous) await clearGateData();
  } catch {
    // Private browsing or storage full: the gate still works online.
  }
}

export async function rememberedGateUser(): Promise<Me | null> {
  if (!available()) return null;
  try {
    return (await getMeta<Me>(KEY)) ?? null;
  } catch {
    return null;
  }
}

export async function forgetGateUser(): Promise<void> {
  if (!available()) return;
  try {
    await clearGateData();
  } catch {
    // Nothing stored.
  }
}
