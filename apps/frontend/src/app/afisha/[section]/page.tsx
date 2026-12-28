import { notFound } from "next/navigation";
import { connection } from "next/server";
import { AfishaShell, EventList, SectionLinks } from "../../../components/seo-afisha";
import { afishaMetadata, sections, sectionOffers, seoCatalog, seoVenues } from "../../../lib/seo-afisha";

type Props = { params: Promise<{ section: string }> };
const description = "Ближайшие даты, время и ссылки на организаторов. Подборка обновляется по официальным афишам площадок.";

export async function generateMetadata({ params }: Props) {
  const { section: slug } = await params;
  const section = sections.find(item => item.slug === slug);
  if (!section) notFound();
  const offers = sectionOffers(section, await seoCatalog(section.category === "gastronomy" ? "gastronomy" : undefined));
  return afishaMetadata(section.title, `${section.title}. ${description}`, `/afisha/${section.slug}`, offers.length > 0);
}

export default async function AfishaSectionPage({ params }: Props) {
  await connection();
  const { section: slug } = await params;
  const section = sections.find(item => item.slug === slug);
  if (!section) notFound();
  const category = section.category === "gastronomy" ? "gastronomy" : undefined;
  const [catalog, venues] = await Promise.all([seoCatalog(category), seoVenues(category)]);
  const venuePaths = new Map(venues.filter(venue => venue.active).map(venue => [venue.name, `/ploshchadki/${venue.slug}`]));
  return <AfishaShell title={section.title} description={description}>
    <EventList offers={sectionOffers(section, catalog)} venuePaths={venuePaths} />
    <h2>Другие подборки</h2>
    <SectionLinks current={slug} />
  </AfishaShell>;
}
