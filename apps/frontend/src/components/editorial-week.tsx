"use client";

import Image from "next/image";
import { useEffect, useState } from "react";

type Settings = {
  enabled: boolean;
  approval: boolean;
  times: string[];
  animation_slot: number | null;
  account_ids: number[];
};
type Event = { offer_id: string; title: string; venue: string; event_at: string; source: string; excerpt: string };
type Slot = {
  label: string; state: string; post_at: string; animated?: boolean; cover_ready?: boolean; text?: string; detail?: string;
  events?: Event[]; receipts?: Record<string, { id: number; account: string }>;
};
type Preview = { day: string; running: boolean; slots: Slot[] };
type Overview = {
  day: string; settings: Settings; worker_online: boolean; preview_worker_online: boolean; preview: Preview | null;
  week: { day: string; labels: string[] }[]; slots: Slot[];
};
type Account = { id: number; platform: string; label: string; name: string };

const status: Record<string, string> = {
  waiting: "Ожидает начала подготовки", select: "Подбираем события", research: "Проверяем источник",
  cover: "Готовим обложку", review: "На согласовании", ready: "Готов к отправке", sending: "Отправка в PostMyPost",
  submitted: "Запланировано в PostMyPost", failed: "Ошибка", expired: "Время вышло",
  skipped: "Мало подходящих событий", draft: "Черновик готов",
};
const clock = new Intl.DateTimeFormat("ru-RU", {
  timeZone: "Europe/Moscow", hour: "2-digit", minute: "2-digit",
});
const eventDate = new Intl.DateTimeFormat("ru-RU", {
  timeZone: "Europe/Moscow", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
});
const button = "rounded border px-3 py-2 disabled:opacity-50";

async function request<T>(path: string, data?: object): Promise<T> {
  const response = await fetch("/api/editor/" + path, {
    cache: "no-store",
    ...(data && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) }),
  });
  const body = await response.json();
  if (!response.ok) {
    const detail = Array.isArray(body.detail) ? body.detail[0]?.msg : body.detail;
    throw new Error(typeof detail === "string" ? detail.replace(/^Value error, /, "") : "Редактор не принял запрос.");
  }
  return body;
}

export function EditorialWeek() {
  const [overview, setOverview] = useState<Overview>();
  const [settings, setSettings] = useState<Settings>();
  const [accounts, setAccounts] = useState<Account[]>();
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [notice, setNotice] = useState("");
  const [queueError, setQueueError] = useState("");
  const [accountsError, setAccountsError] = useState("");
  const [busy, setBusy] = useState(false);
  const [previewDate, setPreviewDate] = useState("");
  const [showPreview, setShowPreview] = useState<boolean>();

  useEffect(() => {
    let active = true;
    let loadingAccounts = false;
    let loadingQueue = false;
    async function refresh() {
      if (loadingQueue) return;
      loadingQueue = true;
      try {
        const data = await request<Overview>("editorial-week");
        if (active) {
          setOverview(data);
          setSettings(current => current ?? data.settings);
          setQueueError("");
        }
      } catch (error) {
        if (active) setQueueError((error as Error).message);
      } finally {
        loadingQueue = false;
      }
    }
    async function refreshAccounts() {
      if (loadingAccounts) return;
      loadingAccounts = true;
      try {
        const data = await request<{ accounts: Account[]; reason?: string }>("postmypost/destinations");
        if (active) { setAccounts(data.accounts); setAccountsError(data.reason ?? ""); }
      } catch (error) {
        if (active) setAccountsError((error as Error).message);
      } finally {
        loadingAccounts = false;
      }
    }
    void refresh();
    void refreshAccounts();
    const queueTimer = setInterval(refresh, 5000);
    const accountsTimer = setInterval(refreshAccounts, 60000);
    window.addEventListener("focus", refreshAccounts);
    return () => {
      active = false;
      clearInterval(queueTimer);
      clearInterval(accountsTimer);
      window.removeEventListener("focus", refreshAccounts);
    };
  }, []);

  async function action(work: () => Promise<void>, success: string) {
    setBusy(true);
    try { await work(); setNotice(success); }
    catch (error) { setNotice((error as Error).message); }
    finally { setBusy(false); }
  }

  if (!overview || !settings) return <p role="status">{queueError || "Загружаем недельный план…"}</p>;
  const change = (patch: Partial<Settings>) => setSettings({ ...settings, ...patch });
  const preview = (showPreview ?? !!overview.preview) ? overview.preview : null;
  const activeDay = preview?.day ?? overview.day;
  const lastPreviewDay = new Date(Date.parse(overview.day) + 14 * 86400000).toISOString().slice(0, 10);
  const staleAccounts = accounts && settings.account_ids.filter(id => !accounts.some(account => account.id === id));

  return <section aria-label="Недельный план контент-завода" className="space-y-5">
    <div className="flex flex-wrap items-center gap-3">
      <h3 className="text-xl font-bold">Недельный план</h3>
      <span className="text-sm">{overview.worker_online ? "Обработчик автопубликации подключён" : "Обработчик автопубликации отключён"}</span>
    </div>
    <p className="text-sm">Подготовка начинается с 00:01 по Москве. Выпуски обрабатываются по очереди. Готовые посты передаются в PostMyPost с указанным временем выхода.</p>
    {queueError && <p role="alert">{queueError}</p>}
    {!overview.worker_online && <p role="status" className="rounded border border-amber-400 bg-amber-50 p-3">Автопубликация отключена на этом стенде. {overview.preview_worker_online ? "Подготовка черновиков доступна." : "Обработчик черновиков ещё не подключён."}</p>}
    <fieldset disabled={busy} className="space-y-3 rounded-xl border bg-white p-4">
      <legend className="font-bold">Настройки</legend>
      <label className="block"><input type="checkbox" checked={settings.enabled} onChange={event => change({ enabled: event.target.checked })}/> Включить недельный план</label>
      <label className="block"><input type="checkbox" checked={settings.approval} onChange={event => change({ approval: event.target.checked })}/> Согласовывать текст перед отправкой</label>
      <div className="flex flex-wrap gap-4">
        {settings.times.map((time, index) => <label key={index} className="grid gap-1 text-sm">
          Выпуск {index + 1}
          <input type="time" className="rounded border p-2" value={time}
            onChange={event => change({ times: settings.times.map((value, item) => item === index ? event.target.value : value) })}/>
        </label>)}
      </div>
      <label className="flex flex-wrap items-center gap-2">Анимация обложки
        <select className="rounded border p-2" value={settings.animation_slot ?? ""}
          onChange={event => change({ animation_slot: event.target.value === "" ? null : Number(event.target.value) })}>
          <option value="">Выключена</option>
          {settings.times.map((time, index) => <option value={index} key={index}>Выпуск {index + 1} · {time}</option>)}
        </select>
      </label>
      <p className="text-sm">Один пятисекундный зацикленный MP4 в день. Остальные выпуски идут с фотообложками. Shorts получает только выпуск с анимацией.</p>
      <fieldset className="space-y-1">
        <legend className="font-semibold">Площадки PostMyPost</legend>
        {accountsError && <p role="status" className="text-sm">{accountsError}</p>}
        {!accounts && !accountsError && <p className="text-sm">Загружаем площадки…</p>}
        {accounts?.map(account => <label key={account.id} className="block">
          <input type="checkbox" checked={settings.account_ids.includes(account.id)}
            onChange={event => change({ account_ids: event.target.checked
              ? [...settings.account_ids, account.id] : settings.account_ids.filter(id => id !== account.id) })}/>
          {" "}{account.platform === "instagram" ? "Instagram" : account.label} · {account.name}
        </label>)}
        {!!staleAccounts?.length && <button type="button" className={button}
          onClick={() => change({ account_ids: settings.account_ids.filter(id => !staleAccounts.includes(id)) })}>Убрать отключённые аккаунты ({staleAccounts.length})</button>}
      </fieldset>
      <div className="flex flex-wrap gap-2">
        <button type="button" className={button} onClick={() => void action(async () => {
          const saved = await request<Settings>("editorial-week", settings);
          setSettings(saved);
          setOverview(current => current && { ...current, settings: saved });
        }, "Настройки сохранены.")}>Сохранить настройки</button>
      </div>
      <p className="text-sm">Время и формат фиксируются при создании карточки.</p>
    </fieldset>
    <fieldset disabled={busy} className="space-y-3 rounded-xl border bg-white p-4">
      <legend className="font-bold">Проверка выпуска</legend>
      <p className="text-sm">Выбери дату, чтобы проверить её рубрики, тексты и обложки. Для прогона используются сохранённые настройки. Подготовка работает и после времени выхода, без отправки в соцсети.</p>
      <div className="flex flex-wrap items-end gap-2">
        <label className="grid gap-1 text-sm">Дата выпуска
          <input type="date" className="rounded border p-2" min={overview.day} max={lastPreviewDay}
            value={previewDate || overview.day} onChange={event => setPreviewDate(event.target.value)}/>
        </label>
        <button type="button" className={button} disabled={!!overview.preview?.running || !overview.preview_worker_online}
          onClick={() => void action(async () => {
            const result = await request<Preview>("editorial-week/prepare", { day: previewDate || overview.day });
            setOverview(current => current && { ...current, preview: result });
            setShowPreview(true);
          }, "Подготовка добавлена в очередь.")}>{overview.preview?.running ? "Готовим черновики…" : "Подготовить черновики сейчас"}</button>
      </div>
    </fieldset>
    {notice && <p role="status">{notice}</p>}
    <details className="rounded-xl border bg-white p-4">
      <summary className="cursor-pointer font-bold">Рубрики на каждый день</summary>
      <dl className="mt-3 grid gap-3 md:grid-cols-2">
        {overview.week.map(day => <div key={day.day}>
          <dt className="font-semibold">{day.day}</dt>
          {day.labels.map((label, index) => <dd className="text-sm" key={label}>{settings.times[index]} · {label}</dd>)}
        </div>)}
      </dl>
    </details>
    <div className="space-y-3">
      {overview.preview && <div className="flex flex-wrap gap-2">
        <button type="button" className={button} aria-pressed={!!preview} onClick={() => setShowPreview(true)}>Черновики для проверки</button>
        <button type="button" className={button} aria-pressed={!preview} onClick={() => setShowPreview(false)}>Очередь публикаций</button>
      </div>}
      <h4 className="font-bold">{preview ? "Черновики на" : "Очередь на"} {activeDay.split("-").reverse().join(".")}</h4>
      {(preview?.slots ?? overview.slots).map((slot, index) => {
        const path = "editorial-week/" + (preview ? "preview-slots/" : "slots/") + activeDay + "/" + index;
        const hasCover = slot.cover_ready;
        const value = drafts[path] ?? slot.text ?? "";
        return <article key={path} className="space-y-2 rounded-xl border bg-white p-4">
          <h5 className="font-bold">{clock.format(new Date(slot.post_at))} · {slot.label}</h5>
          <p className="text-sm font-semibold">{status[slot.state] ?? slot.state}</p>
          {slot.detail && <p className="text-sm">{slot.detail}</p>}
          {slot.text && (slot.state === "review" ? <div className="space-y-2">
            <textarea className="min-h-28 w-full rounded border p-2" maxLength={500} aria-label="Текст публикации"
              value={value} onChange={event => setDrafts(current => ({ ...current, [path]: event.target.value }))}/>
            <div className="flex flex-wrap gap-2">
              {[false, true].map(approve => <button key={String(approve)} type="button" className={button}
                disabled={busy || !value.trim()} onClick={() => void action(async () => {
                  const updated = await request<Slot>(path, { text: value, approve });
                  setOverview(current => current?.day === overview.day ? {
                    ...current, slots: current.slots.map((old, item) => item === index ? updated : old),
                  } : current);
                }, approve ? "Текст согласован." : "Текст сохранён.")}>{approve ? "Согласовать" : "Сохранить текст"}</button>)}
            </div>
          </div> : <p className="whitespace-pre-wrap break-words text-sm">{slot.text}</p>)}
          {!!slot.events?.length && <details>
            <summary className="cursor-pointer">События и источники ({slot.events.length})</summary>
            <ul className="mt-2 space-y-2 text-sm">
              {slot.events.map(event => <li key={event.offer_id}>
                <strong>{event.title}</strong> · {eventDate.format(new Date(event.event_at))} · {event.venue}
                <p>{event.excerpt}</p>
                <a className="underline" href={event.source} target="_blank" rel="noreferrer">Первоисточник</a>
              </li>)}
            </ul>
          </details>}
          {hasCover && <details>
            <summary className="cursor-pointer">Посмотреть {slot.animated ? "анимацию обложки" : "обложку"}</summary>
            {slot.animated
              ? <video className="mt-2 w-48 rounded" loop muted controls playsInline preload="none" src={"/api/editor/" + path + "/video"}/>
              : <Image className="mt-2 w-48 rounded" src={"/api/editor/" + path + "/image"}
                width={720} height={900} alt={"Обложка выпуска «" + slot.label + "»"} unoptimized/>}
          </details>}
          {Object.values(slot.receipts ?? {}).map(receipt => <p key={receipt.id} className="text-sm">
            PostMyPost №{receipt.id} · {receipt.account}
          </p>)}
        </article>;
      })}
    </div>
  </section>;
}
