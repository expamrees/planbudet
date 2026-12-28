"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { updatePostCampaign } from "../lib/post-campaign";

type Destination = { id: number; name: string; platform: string; label: string };
type Targets = { project: { id: number; name: string } | null; accounts: Destination[]; reason?: string };
type Receipt = { id: number; status?: number; account: string; scheduled_at?: string | null };

export function PostMyPostPanel({ title, text, startsAt, offerId, generated, expectsMedia }: {
  title: string; text: string; startsAt: string; offerId: string; generated?: Blob; expectsMedia: boolean;
}) {
  const [targets, setTargets] = useState<Targets>();
  const [accountIds, setAccountIds] = useState<number[]>([]);
  const [shortTitle, setShortTitle] = useState(() => Array.from(title).slice(0, 100).join(""));
  const [when, setWhen] = useState<"now" | "later">("now");
  const [scheduled, setScheduled] = useState("");
  const [includeMedia, setIncludeMedia] = useState(expectsMedia);
  const [upload, setUpload] = useState<File>();
  const [loading, setLoading] = useState(false);
  const [open, setOpen] = useState(false);
  const loadingRef = useRef(false);
  const [publishing, setPublishing] = useState(false);
  const [error, setError] = useState("");
  const [receipt, setReceipt] = useState<Receipt>();
  const media = upload ?? (includeMedia ? generated : undefined);
  const selected = targets?.accounts.filter(account => accountIds.includes(account.id)) ?? [];
  const youtubeSelected = selected.some(account => account.platform === "youtube");
  const needsVideo = selected.some(account => account.platform === "youtube" || account.platform === "instagram");
  const publicationText = updatePostCampaign(text, startsAt, offerId);
  const threadsTooLong = selected.some(account => account.platform === "threads") && Array.from(publicationText.trim()).length > 500;
  const postAt = when === "later" && scheduled ? scheduled + ":00+03:00" : undefined;
  const invalidTime = when === "later" && (!postAt || !(Date.parse(postAt) > Date.now()));
  const video = media?.type.split(";")[0] === "video/mp4";
  const waitingForMedia = includeMedia && !media;

  const load = useCallback(async (background = false) => {
    if (loadingRef.current || publishing) return;
    loadingRef.current = true;
    setLoading(true);
    if (!background) setError("");
    try {
      const response = await fetch("/api/editor/postmypost/destinations", { cache: "no-store" });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail ?? "Не удалось открыть PostMyPost.");
      setTargets(data);
      setAccountIds(previous => previous.filter(id => data.accounts.some((item: Destination) => item.id === id)));
    } catch (error) {
      if (!background) setError(error instanceof Error ? error.message : "Не удалось открыть PostMyPost.");
    } finally {
      setLoading(false);
      loadingRef.current = false;
    }
  }, [publishing]);

  useEffect(() => {
    if (!open) return;
    void load();
    const refresh = () => void load(true);
    const timer = setInterval(refresh, 60000);
    window.addEventListener("focus", refresh);
    return () => { clearInterval(timer); window.removeEventListener("focus", refresh); };
  }, [open, load]);

  async function publish() {
    if (!targets?.project || !selected.length || publishing || invalidTime || (youtubeSelected && !shortTitle.trim())) return;
    setPublishing(true);
    setError("");
    setReceipt(undefined);
    try {
      const data = new FormData();
      data.set("project_id", String(targets.project.id));
      for (const account of selected) data.append("account_ids", String(account.id));
      if (postAt) data.set("post_at", postAt);
      data.set("title", youtubeSelected ? shortTitle.trim() : Array.from(title).slice(0, 100).join(""));
      data.set("content", publicationText);
      if (media) {
        if (media.size > 40 * 1024 * 1024) throw new Error("Файл превышает 40 МБ.");
        data.set("media", media, video ? "plan-budet.mp4" : media.type === "image/jpeg" ? "plan-budet.jpg" : "plan-budet.png");
      }
      const response = await fetch("/api/editor/postmypost/publish", { method: "POST", body: data });
      const reply = await response.json();
      if (!response.ok) throw new Error(reply.detail ?? "PostMyPost не подтвердил отправку.");
      setReceipt(reply);
    } catch (error) {
      setError(error instanceof Error ? error.message : "PostMyPost не подтвердил отправку.");
    } finally {
      setPublishing(false);
    }
  }

  return <details className="rounded-lg border p-3" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary className="cursor-pointer font-medium">Публикация через PostMyPost</summary>
    <div className="mt-2 space-y-3">
      {loading && <p role="status">Проверяем проект и аккаунты…</p>}
      {targets?.reason && <p role="status">{targets.reason}</p>}
      {targets?.project && targets.accounts.length > 0 && <>
        <fieldset className="space-y-2" disabled={publishing}>
          <legend className="mb-2 font-semibold">Площадки · {targets.project.name}</legend>
          {targets.accounts.map(account => <label key={account.id} className="flex items-start gap-2">
            <input type="checkbox" className="mt-1" checked={accountIds.includes(account.id)}
              onChange={event => {
                const checked = event.target.checked;
                setAccountIds(previous => checked ? [...previous, account.id] : previous.filter(id => id !== account.id));
                setReceipt(undefined);
              }}/>
            <span>{account.label} · {account.name}</span>
          </label>)}
        </fieldset>
        {youtubeSelected && <label className="block text-sm">
          Название YouTube Shorts
          <input type="text" maxLength={100} className="mt-1 block w-full rounded border p-2"
            value={shortTitle} disabled={publishing}
            onChange={event => { setShortTitle(event.target.value); setReceipt(undefined); }}/>
          <span className="mt-1 block text-neutral-600">Публичный ролик. Текст поста станет описанием.</span>
        </label>}
        <fieldset className="space-y-2" disabled={publishing}>
          <legend className="mb-2 font-semibold">Когда опубликовать</legend>
          <div className="flex flex-wrap gap-4">
            <label className="flex gap-2"><input type="radio" name="publication-timing" checked={when === "now"}
              onChange={() => { setWhen("now"); setReceipt(undefined); }}/> Сейчас</label>
            <label className="flex gap-2"><input type="radio" name="publication-timing" checked={when === "later"}
              onChange={() => { setWhen("later"); setReceipt(undefined); }}/> В конкретное время</label>
          </div>
          {when === "later" && <label className="block text-sm">
            Дата и время по Москве
            <input type="datetime-local" className="mt-1 block max-w-full rounded border p-2" value={scheduled}
              onChange={event => { setScheduled(event.target.value); setReceipt(undefined); }}/>
          </label>}
          {when === "later" && scheduled && invalidTime && <p className="text-sm text-red-800">Выбери будущее время.</p>}
        </fieldset>
        {expectsMedia && <label className="flex gap-2">
          <input type="checkbox" checked={includeMedia} disabled={publishing} onChange={event => {
            setIncludeMedia(event.target.checked); setReceipt(undefined);
          }}/> Прикрепить готовую обложку или смонтированный ролик
        </label>}
        <label className="block text-sm">Загрузить готовый PNG, JPEG или MP4
          <input type="file" className="block max-w-full" accept="image/png,image/jpeg,video/mp4" disabled={publishing}
            onChange={event => { setUpload(event.target.files?.[0]); setReceipt(undefined); }}/>
        </label>
        {waitingForMedia && <p className="text-sm">Дождитесь готового файла или снимите галочку вложения.</p>}
        {needsVideo && !video && <p className="text-sm">Для Reels и Shorts нужен готовый MP4.</p>}
        {threadsTooLong && <p className="text-sm">Для Threads сократи текст до 500 знаков.</p>}
        <button type="button" className="rounded bg-[#18383b] px-3 py-2 text-white disabled:opacity-50"
          disabled={!selected.length || publishing || invalidTime || waitingForMedia || (needsVideo && !video) ||
            (!text.trim() && !media) || threadsTooLong || (youtubeSelected && !shortTitle.trim())}
          onClick={() => void publish()}>{publishing ? "Отправляем…" : when === "later" ? "Запланировать публикацию" : "Опубликовать сейчас"}</button>
      </>}
      {error && <p role="status" className="text-red-800">{error}</p>}
      {receipt && <p role="status">
        {receipt.scheduled_at ? "PostMyPost принял расписание" : receipt.status === 1 ? "PostMyPost подтвердил публикацию" : receipt.status === 3 ? "PostMyPost вернул ошибку публикации" : "PostMyPost принял публикацию"}
        {" · "}{receipt.account} · № {receipt.id}
        {receipt.scheduled_at && " · " + new Intl.DateTimeFormat("ru-RU", {
          dateStyle: "medium", timeStyle: "short", timeZone: "Europe/Moscow",
        }).format(new Date(receipt.scheduled_at)) + " мск"}
      </p>}
      <button type="button" className="text-sm underline disabled:opacity-50" disabled={loading || publishing}
        onClick={() => void load()}>Обновить аккаунты</button>
    </div>
  </details>;
}
