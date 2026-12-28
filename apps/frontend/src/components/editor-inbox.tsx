"use client";

import { useEffect, useState } from "react";

const moscowDate = new Intl.DateTimeFormat("ru-RU", {
  dateStyle: "short", timeStyle: "short", timeZone: "Europe/Moscow",
});
const displayDate = (value: string | null) => value ? moscowDate.format(new Date(value)) : "—";

type Feedback = {
  id: string; kind: "free_place" | "free_search"; venue: string | null; message: string; created_at: string;
};

type MonitorStatus = "ok" | "error" | "blocked" | "deferred" | "stale" | "disabled" | "never";
type SourceRow = {
  slug: string; name: string; status: MonitorStatus; enabled: boolean;
  last_attempt: string | null; last_success: string | null;
  last_result: "success" | "unchanged" | "error" | "blocked" | "deferred" | null;
  code: string | null;
};

const statuses: Record<MonitorStatus, { label: string; color: string }> = {
  ok: { label: "Работает", color: "bg-emerald-100 text-emerald-900" },
  error: { label: "Ошибка", color: "bg-red-100 text-red-900" },
  blocked: { label: "Заблокирован", color: "bg-red-100 text-red-900" },
  deferred: { label: "Отложен", color: "bg-amber-100 text-amber-900" },
  stale: { label: "Давно без сбора", color: "bg-amber-100 text-amber-900" },
  disabled: { label: "Выключен", color: "bg-neutral-100 text-neutral-800" },
  never: { label: "Ещё не собирался", color: "bg-neutral-100 text-neutral-800" },
};
const results = { success: "Успешно", unchanged: "Без изменений", error: "Ошибка", blocked: "Остановлен", deferred: "Отложен" };
const reasons: Record<string, string> = {
  no_dated_events: "Нет событий с датами",
  http_access_denied: "Сайт отказал в доступе",
  captcha: "Сайт запросил автоматическую проверку",
  network_error: "Ошибка соединения",
  layout_changed: "Изменилась разметка афиши",
  robots_denied: "Сбор запрещён правилами сайта",
  policy_expired_or_missing: "Допуск к сбору истёк или отсутствует",
  source_disabled: "Сбор выключен",
  http_429: "Сайт ограничил частоту запросов",
};

function useEditorFeed<T>(path: string) {
  const [revision, setRevision] = useState(0);
  const [state, setState] = useState<{ path: string; rows: T[] | null }>();
  useEffect(() => {
    const controller = new AbortController();
    fetch(`/api/editor/${path}`, { cache: "no-store", signal: controller.signal })
      .then(async response => {
        if (!response.ok) throw new Error();
        return await response.json() as T[];
      })
      .then(rows => setState({ path, rows }))
      .catch(() => { if (!controller.signal.aborted) setState({ path, rows: null }); });
    return () => controller.abort();
  }, [path, revision]);
  return { rows: state?.path === path ? state.rows : undefined, refresh: () => setRevision(value => value + 1) };
}

export function FeedbackInbox() {
  const [offset, setOffset] = useState(0);
  const { rows, refresh } = useEditorFeed<Feedback>(`feedback?offset=${offset}`);
  return <section className="space-y-4" aria-labelledby="editor-feedback">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2 id="editor-feedback" className="text-xl font-semibold">Обратная связь</h2>
      <button type="button" className="underline" onClick={() => { setOffset(0); refresh(); }}>Обновить сообщения</button>
    </div>
    {rows === undefined ? <p role="status">Загружаем сообщения…</p> : rows === null ? <p role="alert">Не удалось загрузить сообщения.</p> :
      rows.length === 0 ? <p>{offset ? "Более ранних сообщений нет." : "Сообщений пока нет."}</p> :
        rows.map(row => <article key={row.id} className="space-y-2 rounded-xl border bg-white p-4">
          <p className="text-sm text-neutral-600">{row.kind === "free_place" ? "Предложение площадки" : "Отзыв о поиске"} · {displayDate(row.created_at)}</p>
          {row.venue && <h3 className="font-semibold wrap-anywhere">{row.venue}</h3>}
          {row.message && <p className="whitespace-pre-wrap wrap-anywhere">{row.message}</p>}
        </article>)}
    <div className="flex gap-4">
      {offset > 0 && <button type="button" className="underline" onClick={() => setOffset(offset - 50)}>Новее</button>}
      {rows?.length === 50 && <button type="button" className="underline" onClick={() => setOffset(offset + 50)}>Старее</button>}
    </div>
  </section>;
}

export function SourceMonitorPanel() {
  const { rows, refresh } = useEditorFeed<SourceRow>("source-monitor");
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");
  const priorities: MonitorStatus[] = ["error", "blocked", "stale", "deferred", "never", "ok", "disabled"];
  const visible = rows?.filter(row => (filter === "all" || row.status === filter) &&
    `${row.name} ${row.slug}`.toLocaleLowerCase("ru").includes(query.trim().toLocaleLowerCase("ru")))
    .sort((a, b) => priorities.indexOf(a.status) - priorities.indexOf(b.status) || a.name.localeCompare(b.name, "ru"));

  return <section className="space-y-4" aria-labelledby="editor-source-monitor">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2 id="editor-source-monitor" className="text-xl font-semibold">Монитор площадок</h2>
      <button type="button" className="underline" onClick={refresh}>Обновить статусы</button>
    </div>
    {rows && <p>Работают: {rows.filter(row => row.status === "ok").length} из {rows.filter(row => row.enabled).length} включённых. Время московское.</p>}
    <div className="flex flex-wrap gap-3">
      <input type="search" aria-label="Поиск площадки в мониторе" placeholder="Название площадки" className="rounded border p-2"
        value={query} onChange={event => setQuery(event.target.value)} />
      <select aria-label="Статус площадки" className="rounded border p-2" value={filter} onChange={event => setFilter(event.target.value)}>
        <option value="all">Все статусы</option>
        {priorities.map(status => <option key={status} value={status}>{statuses[status].label}</option>)}
      </select>
    </div>
    {rows === undefined ? <p role="status">Загружаем статусы…</p> : rows === null ? <p role="alert">Не удалось загрузить статусы площадок.</p> :
      !visible?.length ? <p>Площадки не найдены.</p> : <div className="overflow-x-auto rounded-xl border">
        <table className="w-full min-w-[620px] text-left text-sm">
          <thead className="bg-neutral-100"><tr>
            <th scope="col" className="p-3">Площадка</th><th scope="col" className="p-3">Статус</th>
            <th scope="col" className="p-3">Последняя попытка</th><th scope="col" className="p-3">Последний успешный сбор</th>
          </tr></thead>
          <tbody>{visible.map(row => <tr key={row.slug} className="border-t bg-white">
            <th scope="row" className="p-3 font-medium">{row.name}<span className="block text-xs text-neutral-500">{row.slug}</span></th>
            <td className="p-3"><span className={`inline-block rounded-full px-2 py-1 ${statuses[row.status].color}`}>{statuses[row.status].label}</span></td>
            <td className="p-3">{displayDate(row.last_attempt)}{row.last_result && <span className="block text-neutral-600">{results[row.last_result]}
              {row.code && reasons[row.code] && ` · ${reasons[row.code]}`}
            </span>}</td>
            <td className="p-3">{displayDate(row.last_success)}</td>
          </tr>)}</tbody>
        </table>
      </div>}
  </section>;
}
