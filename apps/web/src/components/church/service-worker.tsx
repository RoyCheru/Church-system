"use client";

import { useEffect } from "react";

/** Registers /sw.js in production builds so the gate opens offline (ADR-035). */
export function ServiceWorker() {
  useEffect(() => {
    if (process.env.NODE_ENV !== "production" || !("serviceWorker" in navigator)) return;
    navigator.serviceWorker.register("/sw.js").catch(() => undefined);
  }, []);
  return null;
}
