import type { DiscoveryOffer } from "./discovery";

export type CatalogOffer = DiscoveryOffer & {
  title: string;
  source_url: string;
  admission: "paid" | "free" | "unknown";
  adult_only?: boolean;
};

export const catalogBackend = process.env.API_INTERNAL_URL ?? "http://backend:8000";

export class CatalogResponseError extends Error {
  constructor(readonly status: number, readonly body: unknown) {
    super("Catalog request failed");
  }
}

export async function readCatalog(query: URLSearchParams, signal: AbortSignal, revalidate?: number) {
  const params = new URLSearchParams(query);
  const items = new Map<string, CatalogOffer>();
  let offset = 0;
  while (true) {
    if (offset) params.set("offset", String(offset));
    const response = await fetch(`${catalogBackend}/events?${params}`, {
      signal, ...(revalidate ? { next: { revalidate } } : { cache: "no-store" }),
    });
    const page = await response.json();
    if (!response.ok) throw new CatalogResponseError(response.status, page);
    if (!Array.isArray(page)) throw new Error("Invalid catalog page");
    for (const offer of page) items.set(offer.id, offer);
    const next = response.headers.get("X-Next-Offset");
    if (next === null) return [...items.values()];
    const nextOffset = Number(next);
    if (!Number.isSafeInteger(nextOffset) || nextOffset !== offset + page.length || !page.length) {
      throw new Error("Invalid catalog offset");
    }
    offset = nextOffset;
  }
}
