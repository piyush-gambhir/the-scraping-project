import { RootProvider } from "fumadocs-ui/provider/next";
import type { Metadata, Viewport } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import type { ReactNode } from "react";

import SearchDialog from "@/components/lazy-search-dialog";
import { site } from "@/lib/site";

import "./globals.css";

const geist = Geist({
  subsets: ["latin"],
  variable: "--font-geist",
});
const geistMono = Geist_Mono({
  subsets: ["latin"],
  variable: "--font-geist-mono",
});

export const metadata: Metadata = {
  metadataBase: new URL(site.url),
  title: {
    default: `${site.name}: web pages to clean JSON`,
    template: `%s | ${site.name}`,
  },
  description:
    "Describe the data you want from a web page and get it back as checked JSON. Works with six LLM providers and runs on your own server.",
  alternates: { canonical: "./" },
  openGraph: {
    type: "website",
    siteName: "scraping-everything",
    url: "./",
    images: [
      {
        url: "/og.png",
        width: 1200,
        height: 630,
        alt: "Turn any web page into clean JSON",
      },
    ],
  },
  twitter: { card: "summary_large_image", images: ["/og.png"] },
};

export const viewport: Viewport = {
  colorScheme: "dark",
  themeColor: "#0a0a0a",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html
      lang="en"
      suppressHydrationWarning
      className={`dark ${geist.variable} ${geistMono.variable} font-sans antialiased`}
    >
      <body className="flex min-h-svh flex-col">
        <RootProvider search={{ SearchDialog }} theme={{ forcedTheme: "dark" }}>
          {children}
        </RootProvider>
      </body>
    </html>
  );
}
