"use client";

import { useEffect, useState } from "react";

type Settings = {
  enabled: boolean; approval: boolean; account_ids: number[];
  today: string[]; tomorrow: string[]; preparation_hours: number; preparation_mode: "advance" | "immediate";
  model: string; chained: boolean;
};
type Slot = { state: string; phase?: string; candidate?: string; post_at?: string; event_at?: string; title?: string; text?: string; excerpt?: string; source?: string; error?: string; expedited?: boolean; receipt?: { id: number; scheduled_at?: string } };
type Account = { id: number; label: string; name: string };
type VenueIssue = { key: string; venue: string; blocked: boolean; events: Record<string, { title: string; reason: string; at: string }> };
const statuses: Record<string, string> = {
  select: "Поиск события", review: "На согласовании", approved: "Текст согласован",
  video_submitting: "Запуск видео", video: "Готовится видео", sending: "Проверьте очередь PostMyPost",
  submitted: "Запланировано в PostMyPost", failed: "Ошибка", expired: "Время вышло",
};
const stages = [
  ["search", "Поиск темы"], ["research", "Источник"], ["text", "Текст и факты"],
  ["script", "Сценарий"], ["video", "Видео"], ["check", "Монтаж и проверка"], ["send", "PostMyPost"],
];
const slotPhases: Record<string, string> = { select: "search", review: "text", approved: "text", video_submitting: "script", video: "video", sending: "send", submitted: "send" };

async function request(path: string, body?: object) {
  const response = await fetch("/api/editor/" + path, {
    cache: "no-store",
    ...(body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {}),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Редактор не принял настройки.");
  return data;
}

export function ContentAutomation() {
  const [config, setConfig] = useState<Settings>();
  const [slots, setSlots] = useState<(Slot | null)[]>([]);
  const [day, setDay] = useState("");
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [accountsLoaded, setAccountsLoaded] = useState(false);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [preparing, setPreparing] = useState(false);
  const [workerOnline, setWorkerOnline] = useState<boolean>();
  const [venueIssues, setVenueIssues] = useState<VenueIssue[]>([]);

  useEffect(() => {
    let live = true;
    const refresh = () => request("content-auto").then(data => {
      if (!live) return;
      setSlots(data.slots);
      setPreparing(data.preparing);
      setWorkerOnline(data.worker_online);
      setVenueIssues(data.venue_issues ?? []);
      setDay(data.day);
      setConfig(current => current ?? data.settings);
    }).catch(error => { if (live) setNotice(error.message); });
    void refresh();
    let refreshingAccounts = false;
    const refreshAccounts = async () => {
      if (refreshingAccounts) return;
      refreshingAccounts = true;
      try {
        const data = await request("postmypost/destinations");
        if (live) { setAccounts(data.accounts); setAccountsLoaded(true); }
      } catch (error) {
        if (live) setNotice(error instanceof Error ? error.message : "Не удалось обновить площадки.");
      } finally { refreshingAccounts = false; }
    };
    void refreshAccounts();
    window.addEventListener("focus", refreshAccounts);
    const accountsTimer = setInterval(refreshAccounts, 60000);
    const timer = setInterval(refresh, 15000);
    return () => { live = false; clearInterval(timer); clearInterval(accountsTimer); window.removeEventListener("focus", refreshAccounts); };
  }, []);

  async function action(run: () => Promise<void>) {
    setBusy(true);
    try { await run(); setNotice("Сохранено."); }
    catch (error) { setNotice(error instanceof Error ? error.message : "Ошибка сохранения."); }
    finally { setBusy(false); }
  }

  if (!config) return <p role="status">{notice || "Загружаем настройки…"}</p>;
  const change = (patch: Partial<Settings>) => setConfig({ ...config, ...patch });
  return <div className="space-y-4">
    <div className="flex flex-wrap items-center gap-3">
      <button type="button" className="rounded bg-[#18383b] px-3 py-2 text-white disabled:opacity-50"
        disabled={busy || preparing} onClick={() => void action(async () => {
          await request("content-auto/prepare", {});
          setPreparing(true);
        })}>{preparing ? "Готовим черновики…" : "Подготовить сейчас"}</button>
      <p className="text-sm">Запускает поиск и подготовку сейчас. При включённом автомате проверенные тексты идут дальше по настройкам согласования.</p>
    </div>
    <fieldset disabled={busy} className="space-y-3 rounded-xl border bg-white p-4">
      <legend className="font-bold">Автопубликация · время Москвы</legend>
      <label className="block"><input type="checkbox" checked={config.enabled}
        onChange={event => change({ enabled: event.target.checked })}/> Включить автоматический режим</label>
      <label className="block"><input type="checkbox" checked={config.approval}
        onChange={event => change({ approval: event.target.checked })}/> Согласовывать каждый текст вручную до видео</label>
      <p className="text-sm">Все пять постов выходят сегодня. Время ниже — время публикации в соцсетях.</p>
      {(["today", "tomorrow"] as const).map(group => <div key={group} className="space-y-1">
        <strong>{group === "today" ? "Утром · события на сегодня" : "Вечером · события на завтра"}</strong>
        <div className="flex flex-wrap gap-3">
        {config[group].map((time, index) => <input key={index} type="time" aria-label={(group === "today" ? "Сегодня" : "Завтра") + " · слот " + (index + 1)}
          value={time} onChange={event => change({ [group]: config[group].map((value, i) => i === index ? event.target.value : value) })}/>)}
        </div>
        <p className="text-sm">{group === "today" ? "Подойдут события, которые начнутся после выхода поста." : "Подойдут события в любое время завтрашнего дня."}</p>
      </div>)}
      <details>
        <summary className="cursor-pointer">Настройки подготовки</summary>
        <label className="block"><input type="radio" name="preparation-mode" checked={config.preparation_mode !== "immediate"}
          onChange={() => change({ preparation_mode: "advance" })}/> Заранее, перед каждым постом</label>
        <label className="block"><input type="radio" name="preparation-mode" checked={config.preparation_mode === "immediate"}
          onChange={() => change({ preparation_mode: "immediate" })}/> Сразу · с 00:01 по Москве</label>
        {config.preparation_mode !== "immediate" && <label className="block">Начать работу за <input type="number" min={1} max={12} value={config.preparation_hours}
          onChange={event => change({ preparation_hours: Number(event.target.value) })}/> ч до публикации</label>}
        <p className="text-sm">Готовые посты передаются в PostMyPost с временем выхода из расписания выше.</p>
      </details>
      <label className="block">Модель автора <select value={config.model} onChange={event => change({ model: event.target.value })}>
        <option value="gpt-5-6-sol">OpenAI GPT-5.6 Sol</option>
        <option value="gemini-3-6-flash-openai">Gemini 3.6 Flash</option>
        <option value="gemini-3-8-flash-openai">Gemini 3.8 Flash</option>
      </select></label>
      <label className="block"><input type="checkbox" checked={config.chained}
        onChange={event => change({ chained: event.target.checked })}/> Продолжать сцены с последнего кадра</label>
      <div><strong>Площадки PostMyPost</strong>
        {accountsLoaded && config.account_ids.some(id => !accounts.some(account => account.id === id)) &&
          <p className="text-sm">Часть выбранных площадок отключена. Автомат отправляет посты на доступные выбранные площадки.</p>}
        {accounts.map(account => <label key={account.id} className="block"><input type="checkbox" checked={config.account_ids.includes(account.id)}
          onChange={event => change({ account_ids: event.target.checked ? [...config.account_ids, account.id] : config.account_ids.filter(id => id !== account.id) })}/>
          {" "}{account.label} · {account.name}</label>)}
      </div>
      <button className="rounded border px-3 py-2" onClick={() => void action(async () => {
        const account_ids = accountsLoaded ? config.account_ids.filter(id => accounts.some(account => account.id === id)) : config.account_ids;
        setConfig(await request("content-auto", { ...config, account_ids }));
      })}>Сохранить настройки</button>
    </fieldset>
    <details className="space-y-2 rounded-xl border bg-white p-4">
      <summary className="cursor-pointer font-bold">Проблемные площадки · исключено {venueIssues.filter(item => item.blocked).length}</summary>
      <p className="text-sm">После сбоев загрузки трёх разных событий площадка исключается из автоматического отбора.</p>
      {venueIssues.length === 0 && <p className="text-sm">Сбоев загрузки пока нет.</p>}
      {venueIssues.map(item => <article key={item.key} className="rounded border p-3">
        <strong>{item.venue} · {item.blocked ? "Исключена" : `${Object.keys(item.events).length} из 3 событий`}</strong>
        <ul className="my-2 space-y-1 text-sm">{Object.values(item.events).map(event =>
          <li key={event.title}>{event.title} · {event.at.slice(0, 10)} · {event.reason}</li>)}</ul>
        <button type="button" disabled={busy} className="underline" onClick={() => void action(async () => {
          await request("content-auto/restore-venue", { key: item.key });
          setVenueIssues(previous => previous.filter(venue => venue.key !== item.key));
        })}>{item.blocked ? "Вернуть в автоотбор" : "Сбросить счётчик"}</button>
      </article>)}
    </details>
    {notice && <p role="status">{notice}</p>}
    {workerOnline === false && <p role="status" className="rounded border border-amber-400 bg-amber-50 p-3">
      Фоновый обработчик не подключён. Черновики можно подготовить кнопкой выше. Сценарии, видео и отправка ждут запуска обработчика.
    </p>}
    <section className="space-y-2" aria-label="Очередь автоматической подготовки">
      <p className="text-sm">Обработчик завершает текущее видео и отправку, затем берёт следующий пост.</p>
      <p className="text-sm">Принято PostMyPost: {slots.filter(slot => slot?.state === "submitted").length} из 5</p>
      {slots.map((slot, index) => {
        const stage = stages.findIndex(([key]) => key === (slot?.phase ?? slotPhases[slot?.state ?? ""]));
        const todayCount = config.today.length;
        const time = slot?.post_at?.slice(11, 16) ?? (index < todayCount ? config.today[index] : config.tomorrow[index - todayCount]);
        const eventIsToday = slot?.event_at ? new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Moscow" }).format(new Date(slot.event_at)) === day : index < todayCount;
        const stopped = slot?.state === "failed" || slot?.state === "expired";
        const queued = slot?.state === "approved";
        return <article key={index} className="space-y-2 rounded border bg-white p-3">
        <strong>Выход в {time} · событие {eventIsToday ? "сегодня" : "завтра"}{slot?.title || slot?.candidate ? " · " + (slot.title ?? slot.candidate) : ""}</strong>
        <ol aria-label="Этапы подготовки" className="flex flex-wrap gap-2 text-xs">
          {stages.map(([key, label], position) => {
            const complete = position < stage || slot?.state === "submitted" || (position === stage && slot?.state === "approved");
            const current = position === stage && !complete;
            const detail = complete ? "Готово" : queued && key === "script"
              ? (workerOnline === false ? "Ждёт обработчик" : "В очереди")
              : current ? (stopped ? "Остановлено" : slot?.state === "review" ? "На согласовании" : slot?.error ? "Требует внимания" : key === "search" && !preparing ? "Поиск кандидатов" : "В работе") : "Ожидает";
            return <li key={key} aria-current={current ? "step" : undefined}
              className={"rounded border px-2 py-1 " + (complete ? "bg-emerald-50" : current ? "bg-amber-50 font-semibold" : "text-neutral-600")}>
              {label}<span className="block">{detail}</span>
            </li>;
          })}
        </ol>
        <p>{slot?.expedited ? "Передано в PostMyPost на ближайший выход" : slot ? statuses[slot.state] ?? slot.state : "Ожидает начала подготовки"}{slot?.receipt ? " · №" + slot.receipt.id : ""}</p>
        {slot?.state === "submitted" && !slot.expedited && slot.receipt?.scheduled_at && Date.parse(slot.receipt.scheduled_at) > Date.now() &&
          <button type="button" disabled={busy} className="rounded border px-3 py-2" onClick={() => void action(async () => {
            const updated = await request("content-auto/slots/" + index + "/publish-now", { day, receipt_id: slot.receipt?.id });
            setSlots(previous => previous.map((value, i) => i === index ? updated : value));
          })}>Опубликовать сейчас</button>}
        {slot?.error && <p role="status">{slot.error}</p>}
        {slot?.source && <a className="underline" href={slot.source} target="_blank" rel="noreferrer">Источник</a>}
        {slot?.excerpt && <details><summary>Проверенные факты</summary><p>{slot.excerpt}</p></details>}
        {slot?.state === "review" ? <>
          <textarea className="w-full rounded border p-2" aria-label="Текст на согласовании" rows={6} maxLength={500}
            value={drafts[day + ":" + index] ?? slot.text ?? ""} onChange={event => setDrafts({ ...drafts, [day + ":" + index]: event.target.value })}/>
          {[false, true].map(approve => <button key={String(approve)} disabled={busy} className="mr-2 rounded border px-3 py-2"
            onClick={() => void action(async () => {
              const updated = await request("content-auto/slots/" + index, { text: drafts[day + ":" + index] ?? slot.text, approve, day });
              setSlots(previous => previous.map((value, i) => i === index ? updated : value));
            })}>{approve ? "Согласовать и подготовить видео" : "Сохранить текст"}</button>)}
        </> : slot?.text && <p className="whitespace-pre-wrap">{slot.text}</p>}
      </article>;
      })}
    </section>
  </div>;
}
