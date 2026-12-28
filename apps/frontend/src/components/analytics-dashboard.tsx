"use client";

import { useEffect, useState } from "react";
import { categoryLabel } from "../lib/catalog";

type Count = { label: string; count: number };
type Activity = { visit_id: string; kind: string; area: string; device: string; detail: string | null;
  venue: string | null; event_title: string | null; page: string | null; created_at: string };
type SocialPostActivity = { campaign: string; visits: number; clicks: number; favorites: number; searches: number; filters: number };
type Report = {
  visits: number; views: number; clicks: number; clicking_visits: number;
  venues: Count[]; events: Count[]; actions: Count[]; devices: Count[];
  areas: Count[]; daily_clicks: Count[]; acquisition: Count[]; social_posts?: SocialPostActivity[]; pages: Count[]; recent: Activity[];
};

const labels: Record<string, string> = {
  view: "Просмотр страницы", outbound: "Переход к событию", venue_outbound: "Переход к площадке",
  category: "Категория", day: "День", time: "Время", admission: "Оплата", favorite: "Добавление в избранное",
  unfavorite: "Удаление из избранного", save_filters: "Сохранение фильтров", reset_filters: "Сброс фильтров",
  open_section: "Открытие раздела", search: "Поиск", exclude_venue: "Исключение площадки",
  restore_venue: "Возврат площадки", home: "Главная", catalog: "Выдача", favorites: "Избранное",
  venues: "Площадки", venue_page: "Страница площадки", collection: "Подборка",
  desktop: "Широкий экран", mobile: "Узкий экран", direct: "Прямой или неизвестный",
  today: "Сегодня", tomorrow: "Завтра", friday: "Пятница", weekend: "Выходные", date: "Выбранная дата",
  morning: "Утро", evening: "Вечер", free: "Бесплатно", paid: "Платно", all: "Все",
};
const clock = new Intl.DateTimeFormat("ru-RU", { dateStyle: "short", timeStyle: "short", timeZone: "Europe/Moscow" });

function label(value: string) {
  const [kind, detail] = value.split(":");
  if (!detail) return labels[value] ?? value;
  const name = kind === "category" ? categoryLabel(detail) : kind === "time" && detail === "day" ? "Днём" : labels[detail] ?? detail;
  return `${labels[kind] ?? kind} · ${name}`;
}

function Breakdown({ title, rows, format = (value: string) => value }: { title: string; rows: Count[]; format?: (value: string) => string }) {
  return <section className="rounded-xl border bg-white p-4">
    <h3 className="mb-3 font-bold">{title}</h3>
    {rows.length ? <dl className="max-h-72 divide-y overflow-auto text-sm">
      {rows.map(row => <div key={row.label} className="flex justify-between gap-3 py-2"><dt>{format(row.label)}</dt><dd>{row.count}</dd></div>)}
    </dl> : <p className="text-sm text-neutral-600">Данных пока нет.</p>}
  </section>;
}

export function AnalyticsDashboard() {
  const [days, setDays] = useState(7);
  const [revision, setRevision] = useState(0);
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState(false);
  const [visit, setVisit] = useState<string>();
  useEffect(() => {
    const controller = new AbortController();
    fetch(`/api/editor/analytics?days=${days}`, { signal: controller.signal, cache: "no-store" })
      .then(response => { if (!response.ok) throw new Error("Report unavailable"); return response.json(); })
      .then(setReport).catch(() => { if (!controller.signal.aborted) setError(true); });
    return () => controller.abort();
  }, [days, revision]);

  return <section className="space-y-4" aria-label="Аналитика посещений">
    <div className="flex flex-wrap items-center gap-3">
      <label>Период <select className="rounded border p-2" value={days} onChange={event => {
        setReport(null); setError(false); setVisit(undefined); setDays(Number(event.target.value));
      }}><option value={1}>24 часа</option><option value={7}>7 дней</option><option value={30}>30 дней</option></select></label>
      <button className="underline" onClick={() => { setError(false); setRevision(value => value + 1); }}>Обновить статистику</button>
    </div>
    {error && <p role="alert">Не удалось загрузить статистику.</p>}
    {!report && !error && <p role="status">Загружаем статистику…</p>}
    {report && <>
      <p className="text-sm text-neutral-600">Визит — анонимный сеанс вкладки. Переходы считаются по кликам. Покупки и действия на сайтах площадок сюда не попадают.</p>
      <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {([["Визиты", report.visits], ["Просмотры", report.views], ["Переходы", report.clicks],
          ["Визиты с переходом", report.visits ? `${Math.round(100 * report.clicking_visits / report.visits)}%` : "—"]] as const)
          .map(([name, value]) => <div key={name} className="rounded-xl border bg-white p-3"><dt>{name}</dt><dd className="text-2xl font-bold">{value}</dd></div>)}
      </dl>
      <section className="rounded-xl border bg-white p-4">
        <h3 className="mb-3 font-bold">Переходы из постов Threads</h3>
        {report.social_posts?.length ? <div className="max-h-80 overflow-auto">
          <table className="w-full text-left text-sm">
            <thead><tr>{["Метка поста", "Визиты", "Клики к площадкам", "В избранное", "Поиск", "Фильтры"].map(title =>
              <th className="p-2" scope="col" key={title}>{title}</th>)}</tr></thead>
            <tbody className="divide-y">{report.social_posts.map(row => <tr key={row.campaign}>
              <th className="break-all p-2 font-normal" scope="row">{row.campaign}</th>
              {[row.visits, row.clicks, row.favorites, row.searches, row.filters].map((value, index) =>
                <td className="p-2" key={index}>{value}</td>)}
            </tr>)}</tbody>
          </table>
        </div> : <p className="text-sm text-neutral-600">Переходов по размеченным ссылкам пока нет.</p>}
      </section>
      <div className="grid gap-3 sm:grid-cols-2">
        <Breakdown title="Переходы по площадкам" rows={report.venues} />
        <Breakdown title="Переходы по событиям" rows={report.events} />
        <Breakdown title="Действия и фильтры" rows={report.actions} format={label} />
        <Breakdown title="Источники визитов" rows={report.acquisition} format={label} />
        <Breakdown title="Просмотры страниц" rows={report.pages} />
        <Breakdown title="Переходы по разделам" rows={report.areas} format={label} />
        <Breakdown title="Экраны" rows={report.devices} format={label} />
        <Breakdown title="Переходы по дням" rows={[...report.daily_clicks].sort((a,b)=>b.label.localeCompare(a.label))} />
      </div>
      <section className="rounded-xl border bg-white p-4">
        <h3 className="font-bold">Последние 100 действий</h3>
        {visit && <button className="underline" onClick={() => setVisit(undefined)}>Показать все визиты</button>}
        <ul className="divide-y text-sm">
          {report.recent.filter(row => !visit || row.visit_id === visit).map((row, index) => <li key={index} className="py-2">
            <button className="underline" onClick={() => setVisit(row.visit_id)}>Визит {row.visit_id.slice(0, 8)}</button>
            {" · "}{clock.format(new Date(row.created_at))}{" · "}{label(row.area)}{" · "}{label(row.detail ? `${row.kind}:${row.detail}` : row.kind)}
            {row.page && ` · ${row.page}`}{row.venue && ` · ${row.venue}`}{row.event_title && ` · ${row.event_title}`}
          </li>)}
        </ul>
      </section>
    </>}
  </section>;
}
