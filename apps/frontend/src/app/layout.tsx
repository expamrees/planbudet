import type { Metadata } from "next";
import { siteName, siteUrl } from "../lib/site";
import { AnalyticsPage } from "../components/analytics";
import "./globals.css";
export const metadata: Metadata = { metadataBase: new URL(siteUrl), title: siteName };
export default function Layout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="ru"><body>{children}<AnalyticsPage /></body></html>;
}
