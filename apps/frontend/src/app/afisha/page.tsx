import { AfishaShell, SectionLinks } from "../../components/seo-afisha";
import { afishaMetadata } from "../../lib/seo-afisha";
import { HomeCatalog } from "../home-catalog";

const title = "Подборки событий Санкт-Петербурга";
const description = "Выберите день или формат. В подборках — актуальные события из официальных афиш Петербурга.";
export const metadata = afishaMetadata(title, description, "/afisha");

export default async function AfishaIndex({ searchParams }: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { on, event, at } = await searchParams;
  if (typeof on === "string" && /^\d{4}-\d{2}-\d{2}$/.test(on) &&
      typeof event === "string" && /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i.test(event)) {
    return <HomeCatalog eventTarget={{ day: on, id: event, at: typeof at === "string" ? at : undefined }} />;
  }
  return <AfishaShell title={title} description={description}><SectionLinks /></AfishaShell>;
}
