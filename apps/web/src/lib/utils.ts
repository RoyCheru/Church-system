import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

/** Merge Tailwind class names, later classes winning (same helper as the v0 reference). */
export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}
