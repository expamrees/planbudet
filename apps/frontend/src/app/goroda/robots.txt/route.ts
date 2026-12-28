import { citiesUrl } from "../../../lib/site";

export const dynamic = "force-static";

export function GET() {
  return new Response(`User-agent: *\nAllow: /\nSitemap: ${new URL("sitemap.xml", citiesUrl).href}\n`,
    { headers: { "Content-Type": "text/plain; charset=utf-8" } });
}
