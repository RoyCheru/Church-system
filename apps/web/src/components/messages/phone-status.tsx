"use client";

import { Smartphone } from "lucide-react";

import { Notice } from "@/components/church/form";
import { useGatewayStatus } from "@/lib/messages/queries";
import { formatPhone } from "@/lib/phone";
import { cn } from "@/lib/utils";

/** "Sending via church phone (0712 …)" in place of SMS credits (R-40), with its health. */
export function PhoneStatusBadge() {
  const status = useGatewayStatus();
  const s = status.data;
  if (!s) return null;
  return (
    <div
      className="border-border bg-surface flex items-center gap-3 rounded-2xl border px-4 py-3 shadow-sm"
      aria-label="Church phone"
    >
      <span
        className={cn(
          "flex size-10 shrink-0 items-center justify-center rounded-full",
          s.healthy ? "bg-success-soft text-success" : "bg-warning-soft text-warning",
        )}
      >
        <Smartphone className="size-5" aria-hidden="true" />
      </span>
      <span className="flex flex-col">
        <span className="text-muted-foreground text-sm">Sending via church phone</span>
        <span className="text-foreground text-base font-bold">
          {s.phone_number
            ? formatPhone(s.phone_number)
            : s.provider === "mock"
              ? "Test phone"
              : "—"}
          <span className={cn("ml-2 text-sm", s.healthy ? "text-success" : "text-warning")}>
            {s.healthy ? "● Online" : "● Offline"}
          </span>
        </span>
      </span>
    </div>
  );
}

/** The warning shown on Messages when the phone hasn't checked in for 15 minutes. */
export function PhoneWarning() {
  const status = useGatewayStatus();
  const s = status.data;
  if (!s || s.healthy) return null;
  return (
    <Notice tone="warning">
      <strong>{s.message}</strong> Check it is on, charging and on Wi-Fi, with the SMS Gateway app
      running. You can still schedule messages; they go out when the phone is back.
    </Notice>
  );
}
