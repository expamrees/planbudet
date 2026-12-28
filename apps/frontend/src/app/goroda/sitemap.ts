import type { MetadataRoute } from "next";
import { citiesUrl } from "../../lib/site";

export default function sitemap(): MetadataRoute.Sitemap {
  return [{ url: citiesUrl }];
}
