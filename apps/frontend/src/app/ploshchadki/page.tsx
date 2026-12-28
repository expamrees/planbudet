import Link from "next/link";
import { connection } from "next/server";
import { AfishaShell } from "../../components/seo-afisha";
import { afishaMetadata, seoVenues } from "../../lib/seo-afisha";
import { allowsVenue } from "../../lib/age-preference";
import { readAgePreference } from "../../lib/age-preference-server";

const title = "Афиши площадок Санкт-Петербурга";
const description = "Расписания театров, музеев, концертных залов и других площадок с подтверждёнными ближайшими событиями.";
export const metadata = afishaMetadata(title, description, "/ploshchadki");

export default async function VenuesPage() {
  await connection();
  const age = await readAgePreference();
  const venues = (await seoVenues()).filter(venue => venue.active && allowsVenue(venue.name, age)).sort((a, b) => a.name.localeCompare(b.name, "ru"));
  return <AfishaShell title={title} description={description}>
    {venues.length ? <ul className="seo-afisha-links">
      {venues.map(venue => <li key={venue.slug}><Link href={`/ploshchadki/${venue.slug}`} prefetch={false}>{venue.name}</Link></li>)}
    </ul> : <p>Сейчас нет площадок с подтверждёнными ближайшими событиями.</p>}
  </AfishaShell>;
}
