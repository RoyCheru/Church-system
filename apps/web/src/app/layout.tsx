import type { Metadata, Viewport } from "next";

import "./globals.css";

export const metadata: Metadata = {
  title: "Banana Hills Main Altar",
  description: "Church Management System for Banana Hills Main Altar",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
};

// Phase 1 replaces this with the v0 theme (Atkinson Hyperlegible + Source Serif 4) and the app shell.
export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en">
      <body className="min-h-dvh antialiased">{children}</body>
    </html>
  );
}
