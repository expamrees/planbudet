import { notFound } from "next/navigation";
import { connection } from "next/server";
import { OrganizerLink } from "../../../components/analytics";
import { AfishaShell, EventList } from "../../../components/seo-afisha";
import { afishaMetadata, seoCatalog, seoVenues } from "../../../lib/seo-afisha";
import { allowsVenue } from "../../../lib/age-preference";
import { readAgePreference } from "../../../lib/age-preference-server";
import Link from "next/link";

type Props = { params: Promise<{ slug: string }> };
const description = "Ближайшие события, даты, время и ссылки на официальные анонсы.";

async function getVenue(slug: string) {
  const venue = (await seoVenues()).find(source => source.slug === slug);
  if (!venue) notFound();
  return venue;
}

export async function generateMetadata({ params }: Props) {
  const venue = await getVenue((await params).slug);
  if (!allowsVenue(venue.name, await readAgePreference())) {
    return { title: "Афиша площадки", robots: { index: false, follow: true } };
  }
  return afishaMetadata(`${venue.name} — афиша Санкт-Петербурга`,
    `Афиша площадки «${venue.name}» в Санкт-Петербурге. ${description}`, `/ploshchadki/${venue.slug}`, venue.active);
}

export default async function VenuePage({ params }: Props) {
  await connection();
  const venue = await getVenue((await params).slug);
  if (!allowsVenue(venue.name, await readAgePreference())) {
    return <AfishaShell title="Афиша площадки" description="Эта площадка доступна посетителям от 18 лет.">
      <Link href="/">Вернуться к афише</Link>
    </AfishaShell>;
  }
  const { offers } = await seoCatalog();
  return <AfishaShell title={`${venue.name} — афиша`} description={description}>
    <p><OrganizerLink href={venue.submitted_url} placement="venue_page" venue={venue.name} target="_blank" rel="noopener noreferrer">Официальная афиша ↗</OrganizerLink></p>
    <EventList offers={offers.filter(offer => offer.venue === venue.name)} />
  </AfishaShell>;
}
