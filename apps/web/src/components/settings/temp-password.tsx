"use client";

import { Copy } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";

export function TemporaryPassword({ name, password }: { name: string; password: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div
      role="status"
      className="border-success/40 bg-success-soft flex flex-col gap-3 rounded-xl border-2 p-4"
    >
      <p className="text-success text-base">
        Temporary password for <strong>{name}</strong>. Give it to them in person or by phone — it
        is shown only once. They must choose their own password when they first log in.
      </p>
      <p
        className="text-foreground font-mono text-2xl font-bold tracking-wider"
        data-testid="temp-password"
      >
        {password}
      </p>
      <Button
        type="button"
        variant="outline"
        size="touch"
        onClick={async () => {
          await navigator.clipboard?.writeText(password);
          setCopied(true);
        }}
      >
        <Copy className="size-5" aria-hidden="true" /> {copied ? "Copied" : "Copy"}
      </Button>
    </div>
  );
}
