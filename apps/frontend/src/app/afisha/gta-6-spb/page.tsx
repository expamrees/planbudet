import type { Metadata } from "next";
import Link from "next/link";
import { AgeGate } from "../../../components/age-gate";
import { GamepadIcon } from "../../../components/gaming-entry";
import { readAgePreference } from "../../../lib/age-preference-server";
import { gamingCheckedAt, gamingPlaces, gamingEvents, type GamingPlace } from "../../../lib/gaming-guide";
import { petersburgUrl, siteName, sitePreview } from "../../../lib/site";
import { taggedOrganizerUrl } from "../../../lib/utm";
import "./gaming.css";

const path = "/afisha/gta-6-spb";
const title = `Где поиграть в GTA 6 в Санкт-Петербурге — ${siteName}`;
const description = "GTA VI в Петербурге: игровые комнаты, антикафе и клубы с PS5. Адреса, условия, цены и тематические вечеринки. Прямые ссылки площадок, 18+.";
const canonical = new URL(path, petersburgUrl).href;
export const metadata: Metadata = {
  title, description, alternates: { canonical },
  openGraph: { type: "website", locale: "ru_RU", siteName, title, description, url: canonical, images: [sitePreview] },
  twitter: { card: "summary_large_image", title, description, images: [sitePreview] },
};

const networks = [
  { operator: "Игральня", id: "igralnya", image: "repa.svg", label: "Отдельные комнаты", intro: "Собраться своей компанией, устроиться перед большим экраном и отправиться в Вайс-Сити." },
  { operator: "VRPASS", id: "vrpass", image: "mir-vr.svg", label: "Игровые центры", intro: "Три адреса в торговых центрах, где сеть отдельно объявила о GTA VI на PS5." },
  { operator: "MIR VR", id: "mir-vr", image: "mir-vr.svg", label: "PS5 и большой экран", intro: "Пять клубов с отдельным предложением GTA VI. При записи выбирайте услугу «Игровая консоль»." },
  { operator: "RЁ / REPA", id: "repa", image: "repa.svg", label: "Игровое пространство", intro: "Место для игр и встреч на Радищева. Площадка объявила о восьми игровых местах с GTA VI." },
] as const;

function OrganizerAnchor({ href, id, children, className }: { href: string; id: string; children: React.ReactNode; className?: string }) {
  return <a className={className} href={taggedOrganizerUrl(href, "collection", `gta6_${id}`)} target="_blank" rel="noopener noreferrer">{children}</a>;
}

function AddressList({ places }: { places: readonly GamingPlace[] }) {
  return <ul className="game-addresses">{places.map(place => <li key={place.id}>
    <OrganizerAnchor href={place.addressUrl} id={place.id}>
      <svg viewBox="0 0 20 24" width="16" height="20" fill="none" aria-hidden="true"><path d="M18 9c0 6-8 13-8 13S2 15 2 9a8 8 0 0 1 16 0Z" stroke="currentColor" strokeWidth="1.5"/><circle cx="10" cy="9" r="2.5" stroke="currentColor" strokeWidth="1.5"/></svg>
      <span>{places.length > 1 && place.name.split(" — ")[1] && place.operator !== "Игральня" && <b>{place.name.split(" — ")[1]}</b>}{place.address}</span>
    </OrganizerAnchor>
  </li>)}</ul>;
}

export default async function GamingGuide() {
  const age = await readAgePreference();
  const adult = age === "adult";
  const places = gamingPlaces;
  const events = gamingEvents.filter(event => Date.parse(event.endsAt) > Date.now());
  const date = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "long", year: "numeric", timeZone: "Europe/Moscow" }).format(new Date(`${gamingCheckedAt}T12:00:00+03:00`));
  return <main className="gaming-guide">
    <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify({
      "@context": "https://schema.org", "@type": "CollectionPage", name: title,
      description, url: canonical, inLanguage: "ru-RU",
      ...(adult ? { mainEntity: { "@type": "ItemList", numberOfItems: places.length,
        itemListElement: places.map((place, index) => ({ "@type": "ListItem", position: index + 1, name: place.name, url: place.addressUrl })) } } : {}),
    }).replace(/</g, "\\u003c") }} />
    <nav className="game-nav" aria-label="Навигация по афише">
      <Link className="game-brand" href="/" prefetch={false}><strong>{siteName}</strong><span>Афиша Санкт-Петербурга</span></Link>
      <div><Link href="/" prefetch={false}>События</Link><Link href="/ploshchadki" prefetch={false}>Площадки</Link>{adult && <a href="#places" aria-current="page"><GamepadIcon />Где поиграть</a>}</div>
    </nav>
    <section className="game-hero" aria-labelledby="gaming-title">
      <div className="game-hero-copy"><p className="game-eyebrow">НОВЫЙ ПЛАН НА ВЕЧЕР <span>18+</span></p>
        <h1 id="gaming-title">GTA VI.<br/>Вайс-Сити ближе,<br/>чем кажется.</h1>
        <p className="game-lead">Где поиграть в GTA 6 в Петербурге — без покупки своей консоли. Выберите место, посмотрите условия и запишитесь у площадки.</p>
        {adult ? <a className="game-button game-button-light" href="#places">Выбрать, где поиграть</a> : <span className="game-age-label">Подборка для гостей старше 18 лет</span>}
      </div>
      <div className="game-hero-art" aria-hidden="true"><span className="game-roman">VI</span><div className="game-pad"><GamepadIcon /></div><span className="game-art-label">ПЛАН НА ВЕЧЕР<br/><b>ПЕТЕРБУРГ</b></span><svg className="game-route" viewBox="0 0 400 350" fill="none"><path d="M30 240C65 290 95 185 155 220S310 320 355 125" stroke="#afc5bb" strokeWidth="2" strokeDasharray="5 9"/><circle cx="355" cy="120" r="12" fill="#afc5bb"/><path d="M50 70h20m-10-10v20M320 285h20m-10-10v20" stroke="#d9c9a3" strokeWidth="2"/></svg></div>
    </section>

    {adult ? <>
      <div className="game-intro"><p><b>{places.length} адресов · Игровые комнаты и клубы</b><span>Наличие GTA VI заявлено самими площадками. Свободное время уточняйте при записи.</span></p><p className="game-checked">Проверено {date}</p></div>
      <section id="places" className="game-section" aria-labelledby="places-title">
        <div className="game-section-heading"><div><p className="game-eyebrow">ПРИЙТИ И ПОИГРАТЬ</p><h2 id="places-title">Какой план ближе вам?</h2></div><p>Уютная комната или игровой клуб.<br/>Всё нужное для первого выбора — здесь.</p></div>
        <div className="game-networks">{networks.map(network => {
          const branches = places.filter(place => place.operator === network.operator);
          const offer = branches[0];
          if (!offer) return null;
          return <article className={`game-network game-network-${network.id}`} id={network.id} key={network.id}>
            <div className="game-network-image"><img src={`/art/gaming/${network.image}`} alt={network.image.endsWith(".svg") ? "Иллюстрация игрового контроллера" : `Фото пространства сети ${network.operator}`} width="960" height="640" loading="lazy"/><span>{network.label}</span></div>
            <div className="game-network-body"><div className="game-network-title"><h3>{network.operator}</h3><span>{offer.platform !== "unknown" && `${offer.platform} · `}{branches.length} {branches.length === 1 ? "адрес" : branches.length === 3 ? "адреса" : "адресов"}</span></div>
              <p className="game-network-intro">{network.intro}</p><p className="game-price">{offer.price}</p><p className="game-price-note">{offer.priceUnitStatement}</p>
              <AddressList places={branches}/>
              <details className="game-conditions"><summary>Что уточнить при записи</summary><ul>{offer.limitations.map(note => <li key={note}>{note}</li>)}</ul></details>
              <OrganizerAnchor className="game-button" href={offer.sourceUrl} id={network.id}>Условия и запись</OrganizerAnchor>
            </div>
          </article>;
        })}</div>
      </section>

      {events.length > 0 && <section className="game-section" aria-labelledby="gaming-events-title"><div className="game-section-heading"><div><p className="game-eyebrow">ИГРА ПЛЮС ВЕЧЕРИНКА</p><h2 id="gaming-events-title">Если хочется большего</h2></div></div>
        {events.map(event => <article className="game-event" key={event.id}><div className="game-event-date"><strong>{new Intl.DateTimeFormat("ru-RU", { day: "numeric", timeZone: "Europe/Moscow" }).format(new Date(event.startsAt))}</strong><span>ноября</span><time dateTime={event.startsAt}>23:00–06:00</time></div><div className="game-event-copy"><span className="game-tag">18+ · Вечеринка</span><h3>{event.name}</h3><p>Музыка, компания и PS5 с GTA VI прямо на тусовке.</p><p>{event.operator} · {event.address}</p><p className="game-small">{event.limitations[0]}</p></div><OrganizerAnchor className="game-button" href={event.sourceUrl} id={event.id}>Посмотреть афишу</OrganizerAnchor></article>)}
      </section>}

      <section className="game-help" aria-labelledby="gaming-help-title"><h2 id="gaming-help-title">Чтобы вечер сложился</h2><div><article><span>01</span><h3>Бронируйте именно GTA VI</h3><p>PS5 в комнате ещё не означает, что на ней установлена нужная игра. Уточните это при записи.</p></article><article><span>02</span><h3>Сверьте полный чек</h3><p>У площадок разный расчёт: за гостя, консоль или комнату. Проверьте минимум времени и возможные доплаты.</p></article><article><span>03</span><h3>Спросите про сохранения</h3><p>Если захотите вернуться к своему прохождению. GTA VI — одиночная игра; компанией можно играть по очереди.</p></article></div></section>
      <div className="game-more"><div><h2>А что после Вайс-Сити?</h2><p>В Петербурге тоже есть куда отправиться. Найдите свой следующий вечер в афише.</p></div><Link className="game-button" href="/" prefetch={false}>Выбрать событие</Link></div>
    </> : <section className="game-age-state"><h2>{age === "under18" ? "Посмотрим другие планы?" : "Сначала — один короткий вопрос"}</h2><p>{age === "under18" ? "Эта подборка доступна гостям старше 18 лет. В основной афише найдутся другие поводы выйти из дома." : "Подтвердите возраст, чтобы открыть адреса и условия игровых площадок."}</p><Link className="game-button" href="/" prefetch={false}>В основную афишу</Link></section>}

    <footer className="game-footer"><Link href="/" prefetch={false}>{siteName}</Link><span>У хорошего вечера теперь есть план.</span><Link href="/afisha" prefetch={false}>Все подборки</Link></footer>
    {!age && <AgeGate/>}
  </main>;
}
