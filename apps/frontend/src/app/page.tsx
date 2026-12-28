import type { Metadata } from "next";
import { siteDescription, siteName, sitePreview, siteUrl } from "../lib/site";
import { HomeCatalog } from "./home-catalog";

const title = `Афиша Санкт-Петербурга — ${siteName}`;

export const metadata: Metadata = {
  title,
  description: siteDescription,
  alternates: { canonical: siteUrl },
  openGraph: { type: "website", locale: "ru_RU", siteName, title, description: siteDescription, url: siteUrl, images: [sitePreview] },
  twitter: { card: "summary_large_image", title, description: siteDescription, images: [sitePreview] },
};

export default function Home() {
  return <HomeCatalog />;
}
