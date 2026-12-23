import type { Metadata, Viewport } from "next";
import { IBM_Plex_Mono, IBM_Plex_Sans_KR } from "next/font/google";
import "./globals.css";

const sans = IBM_Plex_Sans_KR({ weight: ["400", "600", "700"], variable: "--sans", display: "swap", preload: false });
const mono = IBM_Plex_Mono({ weight: ["400", "600"], subsets: ["latin"], variable: "--mono", display: "swap" });

export const metadata: Metadata = {
  title: { default: "예제로 배우는 Naya", template: "%s · 예제로 배우는 Naya" },
  description: "짧은 프로그램을 읽고, 고치고, 바로 실행하며 배우는 Naya",
};
export const viewport: Viewport = { themeColor: [{ media: "(prefers-color-scheme: light)", color: "#d9431e" }, { media: "(prefers-color-scheme: dark)", color: "#8f2a12" }] };

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="ko" className={`${sans.variable} ${mono.variable}`}>
      <body>{children}</body>
    </html>
  );
}
