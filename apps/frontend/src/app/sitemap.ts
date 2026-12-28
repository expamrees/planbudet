import type { MetadataRoute } from "next";
import { connection } from "next/server";
import { sections, sectionOffers, seoCatalog, seoVenues } from "../lib/seo-afisha";
import { siteUrl } from "../lib/site";

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  await connection();
  const [catalog, venues] = await Promise.all([seoCatalog(), seoVenues()]);
  return [
    "/", "/afisha", "/ploshchadki", "/afisha/gta-6-spb",
    ...sections.filter(section => sectionOffers(section, catalog).length).map(section => `/afisha/${section.slug}`),
    ...venues.filter(venue => venue.active).map(venue => `/ploshchadki/${venue.slug}`),
  ].map(path => ({ url: new URL(path, siteUrl).href }));
}
