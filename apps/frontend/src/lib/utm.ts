export type LinkPlacement = "home" | "catalog" | "favorites" | "venues" | "venue_page" | "collection";

export function taggedOrganizerUrl(value: string, placement: LinkPlacement, offerId?: string) {
  try {
    const url = new URL(value);
    if (url.protocol !== "http:" && url.protocol !== "https:") return value;
    url.searchParams.set("utm_source", "planbudet");
    url.searchParams.set("utm_medium", "referral");
    url.searchParams.set("utm_campaign", "spb_afisha");
    url.searchParams.set("utm_content", offerId ? `${placement}_${offerId}` : placement);
    return url.href;
  } catch {
    return value;
  }
}
