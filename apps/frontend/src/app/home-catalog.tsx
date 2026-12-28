import { siteDescription, siteName, siteUrl } from "../lib/site";
import Guest, { type EventTarget, type Offer } from "./guest";
import { AgeGate } from "../components/age-gate";
import { readAgePreference } from "../lib/age-preference-server";
import { visibleOffers } from "../lib/age-preference";
import { readCatalog } from "../lib/server-catalog";
import "./guest.css";

const website = {
  "@context": "https://schema.org",
  "@type": "WebSite",
  url: siteUrl,
  name: siteName,
  description: siteDescription,
  inLanguage: "ru",
};

export async function HomeCatalog({ eventTarget }: { eventTarget?: EventTarget }) {
  const age = await readAgePreference();
  let initialOffers: Offer[] | undefined;
  if (eventTarget) {
    try {
      const query = new URLSearchParams({ when: "date", on: eventTarget.day });
      const offers = await readCatalog(query, AbortSignal.timeout(5000));
      initialOffers = visibleOffers(offers, age) as Offer[];
    } catch {
      // The client loader can retry if the initial request fails.
    }
  }
  return <>
    <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(website).replace(/</g, "\\u003c") }} />
    <Guest key={age ?? "unanswered"} age={age} eventTarget={eventTarget} initialOffers={initialOffers} />
    {!age && <AgeGate />}
  </>;
}
