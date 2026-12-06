import type { Metadata, Viewport } from "next";
import { Atkinson_Hyperlegible, Source_Serif_4 } from "next/font/google";

import "./globals.css";
import { ServiceWorker } from "@/components/church/service-worker";

import { Providers } from "./providers";

const atkinson = Atkinson_Hyperlegible({
  subsets: ["latin"],
  weight: ["400", "700"],
  variable: "--font-atkinson",
});

const sourceSerif = Source_Serif_4({
  subsets: ["latin"],
  weight: ["600", "700"],
  variable: "--font-source-serif",
});

export const metadata: Metadata = {
  title: { default: "Banana Hills Main Altar", template: "%s · Banana Hills Main Altar" },
  description: "Church management for Banana Hills Main Altar — members, attendance, follow-up.",
  applicationName: "BH Main Altar",
  appleWebApp: { capable: true, title: "BH Main Altar", statusBarStyle: "default" },
};

export const viewport: Viewport = {
  colorScheme: "light",
  themeColor: "#0b4650",
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${atkinson.variable} ${sourceSerif.variable} bg-background`}>
      <body className="font-sans antialiased">
        <a
          href="#main"
          className="focus:bg-surface sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-xl focus:p-3"
        >
          Skip to content
        </a>
        <Providers>{children}</Providers>
        <ServiceWorker />
      </body>
    </html>
  );
}
