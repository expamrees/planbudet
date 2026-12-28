import { cache } from "react";
import { calendarAnchor, calendarTimeline, matchesCalendarPeriod, timeline } from "./discovery";
import { catalogBackend, readCatalog } from "./server-catalog";
import { siteName, sitePreview, siteUrl } from "./site";

export const sections = [
  { slug: "segodnya", label: "Сегодня", title: "Куда сходить сегодня в Санкт-Петербурге", period: "today" },
  { slug: "zavtra", label: "Завтра", title: "Куда сходить завтра в Санкт-Петербурге", period: "tomorrow" },
  { slug: "na-vyhodnyh", label: "На выходных", title: "Куда сходить на выходных в Санкт-Петербурге", period: "weekend" },
  { slug: "besplatno", label: "Бесплатно", title: "Бесплатные мероприятия в Санкт-Петербурге", free: true },
  { slug: "koncerty", label: "Концерты и музыка", title: "Концерты и музыкальные события в Санкт-Петербурге", category: "music" },
  { slug: "vystavki", label: "Выставки", title: "Выставки в Санкт-Петербурге", category: "exhibition" },
  { slug: "spektakli", label: "Спектакли", title: "Театральная афиша Санкт-Петербурга", category: "theatre" },
  { slug: "stendap", label: "Стендап и юмор", title: "Стендап и комедийные шоу в Санкт-Петербурге", category: "humor" },
  { slug: "master-klassy", label: "Мастер-классы", title: "Мастер-классы в Санкт-Петербурге", category: "workshop" },
  { slug: "gastronomiya", label: "Гастрономия", title: "Гастрономические события в Санкт-Петербурге", category: "gastronomy" },
  { slug: "razvitie-biznesa", label: "Развитие бизнеса", title: "Бизнес-встречи, нетворкинг и конференции в Санкт-Петербурге", category: "business" },
  { slug: "sport", label: "Спорт", title: "Спортивные события в Санкт-Петербурге", category: "sport" },
  { slug: "ekskursii", label: "Экскурсии", title: "Экскурсии в Санкт-Петербурге", category: "tour" },
  { slug: "kino", label: "Кино", title: "Кинопоказы в Санкт-Петербурге", category: "cinema" },
  { slug: "lekcii", label: "Лекции", title: "Лекции в Санкт-Петербурге", category: "lecture" },
  { slug: "dlya-detey", label: "Для детей", title: "Детская афиша Санкт-Петербурга", category: "children" },
  { slug: "festivali", label: "Фестивали", title: "Фестивали в Санкт-Петербурге", category: "festival" },
  { slug: "kvizy", label: "Квизы", title: "Квизы в Санкт-Петербурге", category: "quiz" },
  { slug: "nastolnye-igry", label: "Настольные игры", title: "Настольные игры и игротеки в Санкт-Петербурге", category: "boardgames" },
  { slug: "cirk-i-shou", label: "Цирк и шоу", title: "Цирк и шоу в Санкт-Петербурге", category: "show" },
  { slug: "vstrechi", label: "Встречи", title: "Открытые встречи в Санкт-Петербурге", category: "meeting" },
] satisfies { slug: string; label: string; title: string; category?: string; period?: string; free?: boolean }[];

export type AfishaSection = (typeof sections)[number];
type Source = { slug: string; name: string; submitted_url: string; kind: string; scope: string; access_status: string };

export const seoCatalog = cache(async (category?: string) => {
  const now = new Date();
  const query = new URLSearchParams({ when: "all" });
  if (category) query.set("category", category);
  const offers = await readCatalog(query, AbortSignal.timeout(category ? 45000 : 15000), 60);
  return { now, offers: timeline(offers, now) };
});

export function sectionOffers(section: AfishaSection, catalog: Awaited<ReturnType<typeof seoCatalog>>) {
  const { offers, now } = catalog;
  const filtered = offers.flatMap(offer => {
    if ((section.category && !offer.categories.includes(section.category)) || (section.free && offer.admission !== "free")) return [];
    if (!section.period) return [offer];
    const sessions = offer.proposal.sessions.filter(session => matchesCalendarPeriod(session, section.period!, "", now));
    return sessions.length ? [{ ...offer, proposal: { ...offer.proposal, sessions } }] : [];
  });
  return section.period
    ? calendarTimeline(filtered, now, false, false, "all", calendarAnchor(section.period, "", now)).map(({ offer }) => offer)
    : filtered;
}

export const seoVenues = cache(async (category?: string) => {
  const [catalog, response] = await Promise.all([
    seoCatalog(category),
    fetch(`${catalogBackend}/sources`, { next: { revalidate: 300 }, signal: AbortSignal.timeout(8000) }),
  ]);
  if (!response.ok) throw new Error("Venue registry is unavailable");
  const sources: Source[] = await response.json();
  const activeNames = new Set(catalog.offers.map(offer => offer.venue));
  const seen = new Set<string>();
  return sources.filter(source => {
    if (source.kind !== "primary_candidate" || source.scope === "excluded" || seen.has(source.name)) return false;
    if (!activeNames.has(source.name) && source.access_status !== "reviewed") return false;
    seen.add(source.name);
    return true;
  }).map(source => ({ ...source, active: activeNames.has(source.name) }));
});

export function afishaMetadata(title: string, description: string, path: string, index = true) {
  const canonical = new URL(path, siteUrl).href;
  const fullTitle = `${title} — ${siteName}`;
  return {
    title: fullTitle, description, alternates: { canonical },
    robots: { index, follow: true },
    openGraph: { type: "website" as const, locale: "ru_RU", siteName, title: fullTitle, description, url: canonical, images: [sitePreview] },
    twitter: { card: "summary_large_image" as const, title: fullTitle, description, images: [sitePreview] },
  };
}
