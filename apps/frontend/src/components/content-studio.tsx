"use client";

import { useEffect, useState } from "react";
import { ThreadsTomorrow } from "./threads-tomorrow";
import { categories } from "../lib/catalog";
import { candidates, choose, initialRule, issueDay, planTime, sameFacts, type Offer, type Plan, type Rule } from "../lib/content-studio";
import { download, drawSlide, recordShort, slidesFor } from "../lib/content-render";

type Draft = { day: string; hook: string; caption: string; plans: Plan[]; rule: Rule; cover?: string; seconds: number };
const field = "mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2";
const action = "rounded-lg bg-[#18383b] px-4 py-2 text-white disabled:opacity-50";
const key = "planbudet-content-v1";

async function catalog(day: string): Promise<Offer[]> {
  const response = await fetch("/api/editor/content-catalog?day=" + encodeURIComponent(day), { cache: "no-store" });
  const data = await response.json();
  if (!response.ok || !Array.isArray(data)) throw new Error(data.detail ?? "Не удалось прочитать афишу");
  return data;
}
async function photoData(file?: File) {
  if (!file) return undefined;
  if (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 10_000_000)
    throw new Error("Выберите JPG, PNG или WebP размером до 10 МБ");
  const image = await createImageBitmap(file);
  try {
    const scale = Math.min(1, 1440 / Math.max(image.width, image.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(image.width * scale));
    canvas.height = Math.max(1, Math.round(image.height * scale));
    canvas.getContext("2d")!.drawImage(image, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", 0.82);
  } finally { image.close(); }
}

export function ContentStudio() {
  const [rule, setRule] = useState<Rule>(initialRule);
  const [rules, setRules] = useState<Rule[]>([]);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [pool, setPool] = useState<Plan[]>([]);
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [preview, setPreview] = useState<string[]>([]);
  const [short, setShort] = useState("");
  const [replacement, setReplacement] = useState<File | null>(null);
  const [replacementUrl, setReplacementUrl] = useState("");
  useEffect(() => {
    try {
      const raw = localStorage.getItem(key);
      if (raw) {
        const saved = JSON.parse(raw);
        setRule(saved.rule ?? initialRule);
        setRules(saved.rules ?? []);
        setDraft(saved.draft ?? null);
      }
    } catch { setError("Не удалось прочитать сохранённый черновик"); }
    setReady(true);
  }, []);
  useEffect(() => {
    if (!ready) return;
    try { localStorage.setItem(key, JSON.stringify({ rule, rules, draft })); }
    catch { setError("Черновик не сохранился в браузере. Уменьшите количество или размер фотографий."); }
  }, [ready, rule, rules, draft]);
  useEffect(() => () => { if (short) URL.revokeObjectURL(short); }, [short]);
  useEffect(() => () => { if (replacementUrl) URL.revokeObjectURL(replacementUrl); }, [replacementUrl]);

  async function run(task: () => Promise<void>) {
    setBusy(true); setError(""); setStatus("");
    try { await task(); }
    catch (e) { setError(e instanceof Error ? e.message : "Не удалось выполнить действие"); }
    finally { setBusy(false); }
  }
  function edit(next: Draft) {
    setDraft(next); setPreview([]); setShort(""); setReplacement(null); setReplacementUrl("");
  }
  function editPlan(index: number, plan: Plan) {
    if (!draft) return;
    edit({ ...draft, plans: draft.plans.map((p, i) => i === index ? plan : p) });
  }
  async function scan() {
    const day = issueDay(rule.days);
    const offers = await catalog(day);
    const found = candidates(offers, day, rule);
    const picked = choose(found, rule.count);
    setPool(found);
    setStatus(day + " · " + offers.length + " событий в каталоге · " + found.length + " подходящих сеансов.");
    if (picked.length < rule.count) throw new Error("Не хватает событий на разных площадках. Измените фильтры рубрики.");
    edit({ day, hook: rule.hook, caption: "", plans: picked, rule: { ...rule }, seconds: 5 });
  }
  async function verify(value: Draft) {
    const fresh = candidates(await catalog(value.day), value.day, value.rule);
    if (value.plans.some(p => !fresh.some(f => sameFacts(p, f)))) {
      setPool(fresh);
      throw new Error("Один из сеансов изменился или уже прошёл. Обновите список и замените событие перед экспортом.");
    }
  }
  async function images() {
    if (!draft) return;
    await verify(draft);
    const urls = await Promise.all(slidesFor(draft.hook, draft.plans, draft.cover).map(async slide => {
      const canvas = document.createElement("canvas");
      await drawSlide(canvas, slide, false);
      return canvas.toDataURL("image/jpeg", 0.9);
    }));
    setPreview(urls);
    setStatus("Карусель готова. Карточки можно скачать по порядку.");
  }
  async function video() {
    if (!draft) return;
    await verify(draft);
    const slides = slidesFor(draft.hook, draft.plans, draft.cover);
    const blob = await recordShort(slides, draft.seconds, index => setStatus("Запись MP4 · кадр " + index + " из " + slides.length));
    setShort(URL.createObjectURL(blob));
    setStatus("Ролик готов.");
  }
  const caption = draft ? draft.caption || [draft.hook, ...draft.plans.map(p => [p.title, planTime(p.at), p.venue, p.note, p.source].filter(Boolean).join("\n"))].join("\n\n") : "";
  return <section className="space-y-5 text-slate-900">
    <header><h2 className="text-2xl font-bold">Контент «План будет!»</h2></header>
    <ThreadsTomorrow/>
    {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-red-900">{error}</p>}
    {status && <p role="status" className="rounded-lg bg-emerald-50 p-3">{status}</p>}
    <fieldset disabled={busy || !ready} className="grid gap-4 rounded-xl border bg-white p-4 sm:grid-cols-2">
      <legend className="px-2 font-semibold">Рубрика</legend>
      <label>Название<input className={field} value={rule.name} onChange={e => setRule({ ...rule, name: e.target.value })}/></label>
      <label>Заголовок обложки<input className={field} maxLength={110} value={rule.hook} onChange={e => setRule({ ...rule, hook: e.target.value })}/></label>
      <label>День<select className={field} value={rule.days} onChange={e => setRule({ ...rule, days: Number(e.target.value) })}>
        <option value={0}>Сегодня</option><option value={1}>Завтра</option><option value={2}>Послезавтра</option>
      </select></label>
      <label>Начало с (Москва)<input className={field} type="time" value={rule.after} onChange={e => setRule({ ...rule, after: e.target.value })}/></label>
      <label>Категория<select className={field} value={rule.categories} onChange={e => setRule({ ...rule, categories: e.target.value })}>
        {categories.map(([id, label]) => <option key={id} value={id === "all" ? "" : id}>{label}</option>)}
      </select></label>
      <label>Количество событий<select className={field} value={rule.count} onChange={e => setRule({ ...rule, count: Number(e.target.value) })}>
        {[2, 3, 4].map(n => <option key={n}>{n}</option>)}
      </select></label>
      <div className="flex flex-wrap items-center gap-3 sm:col-span-2">
        <button className={action} onClick={() => void run(async () => {
          if (!rule.name.trim() || !rule.hook.trim() || !rule.after) throw new Error("Заполните название, заголовок и время");
          if (draft && !window.confirm("Заменить текущий черновик новой подборкой?")) return;
          await scan();
        })}>Сканировать и собрать</button>
        <button className="underline" onClick={() => {
          const next = { ...rule, version: Math.max(1, ...rules.map(r => r.version)) + 1 };
          setRules([...rules, next]); setRule(next); setStatus("Сохранена версия " + next.version);
        }}>Сохранить версию рубрики</button>
        {rules.length > 0 && <label>Версии <select value="" onChange={e => {
          const saved = rules.find(r => r.version === Number(e.target.value)); if (saved) setRule(saved);
        }}><option value="">Выбрать</option>{rules.map(r => <option key={r.version} value={r.version}>{r.name} · {r.version}</option>)}</select></label>}
      </div>
    </fieldset>
    {draft && <fieldset disabled={busy} className="space-y-4 rounded-xl border bg-white p-4">
      <legend className="px-2 font-semibold">Выпуск · {draft.day}</legend>
      <label>Заголовок<input className={field} maxLength={110} value={draft.hook} onChange={e => edit({ ...draft, hook: e.target.value })}/></label>
      <label>Обложка · изображение с разрешением на публикацию<input className={field} type="file" accept="image/jpeg,image/png,image/webp" onChange={e => {
        const file = e.target.files?.[0]; if (file) void run(async () => edit({ ...draft, cover: await photoData(file) }));
      }}/></label>
      {draft.cover && <button className="underline" onClick={() => edit({ ...draft, cover: undefined })}>Убрать изображение обложки</button>}
      <button className="block underline" onClick={() => void run(async () => {
        const list = candidates(await catalog(draft.day), draft.day, draft.rule);
        setPool(list); setStatus("Подходящих сеансов: " + list.length);
      })}>Обновить список сеансов</button>
      {draft.plans.map((plan, index) => <article key={index} className="space-y-2 rounded-lg border p-3">
        <p className="font-semibold">{plan.title}</p><p>{planTime(plan.at)} · {plan.venue}</p>
        <a href={/^https?:\/\//.test(plan.source) ? plan.source : undefined} target="_blank" rel="noreferrer" className="underline">Первоисточник</a>
        {pool.length > 0 && <label className="block">Заменить сеанс<select className={field} value="" onChange={e => {
          if (!e.target.value) return;
          const next = pool[Number(e.target.value)];
          if (next) editPlan(index, next);
        }}><option value="">Выбрать</option>{pool.map((p, i) => <option disabled={draft.plans.some((other, j) => j !== index && other.id === p.id)} key={i} value={i}>{planTime(p.at)} · {p.title} · {p.venue}</option>)}</select></label>}
        <label className="block">Зачем идти<textarea className={field} maxLength={230} value={plan.note} onChange={e => editPlan(index, { ...plan, note: e.target.value })}/></label>
        <label className="block">Изображение карточки<input className={field} type="file" accept="image/jpeg,image/png,image/webp" onChange={e => {
          const file = e.target.files?.[0]; if (file) void run(async () => editPlan(index, { ...plan, photo: await photoData(file) }));
        }}/></label>
        {plan.photo && <button className="mr-3 underline" onClick={() => editPlan(index, { ...plan, photo: undefined })}>Убрать фото</button>}
        {index > 0 && <button className="underline" onClick={() => {
          const plans = [...draft.plans]; [plans[index - 1], plans[index]] = [plans[index], plans[index - 1]];
          edit({ ...draft, plans });
        }}>Поднять выше</button>}
      </article>)}
      <label>Текст для Threads<textarea className={field} rows={6} placeholder={caption} value={draft.caption} onChange={e => setDraft({ ...draft, caption: e.target.value })}/></label>
      <button className="underline" onClick={() => void run(async () => {
        await verify(draft); await navigator.clipboard.writeText(caption); setStatus("Текст скопирован.");
      })}>Скопировать текст</button>
      <label className="block">Секунд на сцену<select className={field} value={draft.seconds} onChange={e => edit({ ...draft, seconds: Number(e.target.value) })}>
        {[3, 4, 5, 6, 7].map(n => <option key={n}>{n}</option>)}
      </select></label>
      <div className="flex flex-wrap gap-3"><button className={action} onClick={() => void run(images)}>Собрать карусель</button>
      <button className={action} onClick={() => void run(video)}>Собрать Shorts</button></div>
      <label className="block">Заменить Shorts готовым вертикальным MP4<input className={field} type="file" accept="video/mp4" onChange={e => {
        const file = e.target.files?.[0];
        if (!file) return;
        void run(async () => {
          if (!file.name.toLowerCase().endsWith(".mp4") || file.size > 100_000_000) throw new Error("Нужен MP4 размером до 100 МБ");
          const url = URL.createObjectURL(file);
          try {
            const video = document.createElement("video");
            await new Promise<void>((resolve, reject) => {
              video.onloadedmetadata = () => resolve();
              video.onerror = () => reject(new Error("Не удалось прочитать MP4"));
              video.src = url;
            });
            if (video.videoWidth >= video.videoHeight || !Number.isFinite(video.duration) || video.duration <= 0 || video.duration > 180)
              throw new Error("Нужно вертикальное видео длительностью до 3 минут");
            setReplacement(file); setReplacementUrl(url);
          } catch (error) { URL.revokeObjectURL(url); throw error; }
        });
      }}/></label>
      {preview.length > 0 && <div className="flex gap-3 overflow-auto pb-2">{preview.map((url, index) =>
        <a key={url} href={url} download={String(index + 1).padStart(2, "0") + "-planbudet.jpg"} className="w-40 shrink-0 underline">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={url} alt={"Карточка " + (index + 1)}/><span>Скачать {index + 1}</span>
        </a>)}</div>}
      {(replacementUrl || short) && <div>
        <video controls src={replacementUrl || short} className="max-h-[480px] w-auto bg-slate-900"/>
        <button className="mt-2 underline" onClick={() => void run(async () => {
          await verify(draft);
          download(replacement ?? await (await fetch(short)).blob(), "planbudet-" + draft.day + ".mp4");
        })}>Скачать MP4</button>
      </div>}
    </fieldset>}
  </section>;
}
