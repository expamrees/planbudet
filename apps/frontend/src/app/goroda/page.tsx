import type { Metadata } from "next";
import { citiesUrl, petersburgUrl, siteName, sitePreview } from "../../lib/site";
import "./cities.css";

const title = "План будет! — афиша городов";
const description = "Выберите город и найдите, куда сходить. Сейчас доступна афиша Санкт-Петербурга.";
const cities = [
  {
    name: "Санкт-Петербург",
    url: petersburgUrl,
    cover: "/art/city-cover.webp",
    description: "Концерты, выставки, спектакли и другие события",
  },
];

export const metadata: Metadata = {
  metadataBase: new URL(citiesUrl),
  title,
  description,
  alternates: { canonical: citiesUrl },
  openGraph: { type: "website", locale: "ru_RU", url: citiesUrl, siteName, title, description, images: [sitePreview] },
  twitter: { card: "summary_large_image", title, description, images: [sitePreview] },
};

export default function CitiesPage() {
  return <main className="cities">
    <header className="cities-header">
      <strong>{siteName}</strong>
      <span>Афиша городов</span>
    </header>
    <section aria-labelledby="city-picker">
      <div className="cities-intro">
        <h1 id="city-picker">Куда пойдём?</h1>
        <p>Выберите город, чтобы открыть его афишу.</p>
      </div>
      <ul className="cities-grid">
        {cities.map(city => <li key={city.url}>
          <a className="cities-card" href={city.url}>
            <img src={city.cover} width="640" height="960" alt="" />
            <div className="cities-card-copy">
              <h2>{city.name}</h2>
              <p>{city.description}</p>
              <span>Открыть афишу <span aria-hidden="true">↗</span></span>
            </div>
          </a>
        </li>)}
      </ul>
    </section>
  </main>;
}
