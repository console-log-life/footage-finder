import type { Metadata } from "next";
import { Inter } from "next/font/google";

import "./globals.css";

// Loaded through next/font so the file is self-hosted at build time: no request
// to Google at runtime, and no layout shift from a late-arriving webfont.
const inter = Inter({
  subsets: ["latin"],
  variable: "--font-inter",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Footage Finder",
  description: "Search inside a video by meaning and jump to the moment.",
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={inter.variable}>
      <body className="bg-ink-950 font-sans text-mist-200 antialiased">{children}</body>
    </html>
  );
}
