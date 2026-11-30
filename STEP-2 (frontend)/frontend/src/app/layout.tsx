import type { Metadata, Viewport } from "next";
import { Providers } from "@/components/layout/Providers";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "StockMind AI — Predict. Analyze. Understand.", template: "%s · StockMind AI" },
  description: "AI-powered stock analytics for NSE, BSE and US markets: live data, ML forecasts with honest validation, technical analysis, paper trading and backtesting.",
};
export const viewport: Viewport = { themeColor: "#050914", width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark" suppressHydrationWarning>
      <body><Providers>{children}</Providers></body>
    </html>
  );
}
