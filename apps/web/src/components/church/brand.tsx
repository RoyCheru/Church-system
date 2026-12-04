"use client";

import { Cross } from "lucide-react";
import Link from "next/link";

import { useChurchSettings } from "@/lib/queries";

export function Brand({ href = "/" }: { href?: string }) {
  const { data } = useChurchSettings();
  const name = data?.name ?? "Banana Hills";
  const branch = data?.branch ?? "Main Altar";
  return (
    <Link
      href={href}
      className="flex min-h-12 items-center gap-3 rounded-xl"
      aria-label={`${name} ${branch} home`}
    >
      <span className="bg-primary text-accent flex size-11 shrink-0 items-center justify-center rounded-full">
        <Cross className="size-5" strokeWidth={2.5} aria-hidden="true" />
      </span>
      <span className="flex flex-col leading-tight">
        <span className="text-foreground font-serif text-xl font-bold">{name}</span>
        <span className="text-primary text-xs font-bold tracking-[0.18em] uppercase">{branch}</span>
      </span>
    </Link>
  );
}
