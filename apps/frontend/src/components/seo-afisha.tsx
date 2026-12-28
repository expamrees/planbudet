import Link from "next/link";
import { OrganizerLink } from "./analytics";
import { categoryLabel } from "../lib/catalog";
import { sections } from "../lib/seo-afisha";
import type { CatalogOffer } from "../lib/server-catalog";
import { siteName } from "../lib/site";
import { AgeGate } from "./age-gate";
import { visibleOffers } from "../lib/age-preference";
import { readAgePreference } from "../lib/age-preference-server";

const dayFormat = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "long", timeZone: "UTC" });
const timeFormat = new Intl.DateTimeFormat("ru-RU", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/Moscow" });

function schedule(session: CatalogOffer["proposal"]["sessions"][number]) {
  const { starts_on, ends_on, starts_at, ends_at } = session;
  if (!starts_on) return "";
  const date = (value: string) => dayFormat.format(new Date(`${value}T00:00:00Z`));
  const time = (value?: string | null) => value ? `, ${timeFormat.format(new Date(value))}` : "";
  const start = date(starts_on) + time(starts_at);
  return ends_on && (ends_on !== starts_on || ends_at) ? `${start} — ${date(ends_on)}${time(ends_at)}` : start;
}

export async function AfishaShell({ title, description, children }: {
  title: string; description: string; children: React.ReactNode;
}) {
  return <main className="seo-afisha">
    <nav className="seo-afisha-nav" aria-label="Навигация по афише">
      <Link href="/" prefetch={false}>{siteName}</Link>
      <Link href="/afisha" prefetch={false}>Подборки</Link>
      <Link href="/ploshchadki" prefetch={false}>Афиши площадок</Link>
    </nav>
    <header><h1>{title}</h1><p>{description}</p></header>
    {children}
    {!await readAgePreference() && <AgeGate />}
  </main>;
}

export function SectionLinks({ current }: { current?: string }) {
  return <ul className="seo-afisha-links">
    {sections.filter(section => section.slug !== current).map(section =>
      <li key={section.slug}><Link href={`/afisha/${section.slug}`} prefetch={false}>{section.label}</Link></li>
    )}
  </ul>;
}

export async function EventList({ offers: catalog, venuePaths }: { offers: CatalogOffer[]; venuePaths?: ReadonlyMap<string, string> }) {
  const offers = visibleOffers(catalog, await readAgePreference());
  if (!offers.length) return <p>Сейчас в этой подборке нет подтверждённых событий. <Link href="/">Открыть общую афишу</Link></p>;
  return <>
    <ul className="seo-afisha-events">
      {offers.slice(0, 60).map(offer => {
        const dates = [...new Set(offer.proposal.sessions.map(schedule).filter(Boolean))];
        const venuePath = venuePaths?.get(offer.venue);
        return <li key={offer.id}>
          <article>
            <h2><OrganizerLink href={offer.source_url} placement={venuePaths?"collection":"venue_page"} offerId={offer.id} target="_blank" rel="noopener noreferrer">{offer.title} <span aria-hidden="true">↗</span></OrganizerLink></h2>
            <p>{venuePath ? <Link href={venuePath} prefetch={false}>{offer.venue}</Link> : offer.venue}{offer.categories.map(categoryLabel).filter(Boolean).map(label=><span key={label}> · {label}</span>)}</p>
            {dates.length > 0 && <p>{dates.join(" · ")}</p>}
          </article>
        </li>;
      })}
    </ul>
    {offers.length > 60 && <p>Здесь показаны ближайшие 60 событий. <Link href="/">Открыть подбор по всем событиям</Link></p>}
  </>;
}
