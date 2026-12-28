"use client";

import { useCallback, useEffect, useState } from "react";
import { categoryLabel } from "../lib/catalog";
import { petersburgUrl } from "../lib/site";
import { targetPostUrl, updatePostCampaign } from "../lib/post-campaign";
import { defaultVideoStyle, renderReel, type ReelScript, type VideoStyle } from "../lib/reel-render";
import { PostMyPostPanel } from "./postmypost-panel";
import { ContentAutomation } from "./content-automation";
import { EditorialWeek } from "./editorial-week";
import { candidates, initialRule, issueDay, planTime, sameFacts, type Plan } from "../lib/content-studio";

const modelOptions = [
  { id: "gpt-5-6-sol", label: "OpenAI GPT-5.6 Sol", kind: "text" },
  { id: "gpt-image-2-text-to-image", label: "OpenAI GPT Image 2", kind: "image" },
  { id: "nano-banana-pro", label: "Google Nano Banana Pro", kind: "image" },
  { id: "kling-3.0/video", label: "Kling 3.0 · 3 сцены", kind: "video" },
  { id: "gemini-3-6-flash-openai", label: "Google Gemini 3.6 Flash", kind: "text" },
  { id: "gemini-3-8-flash-openai", label: "Google Gemini 3.8 Flash", kind: "text" },
  { id: "nano-banana-2", label: "Google Nano Banana 2", kind: "image" },
] as const;
type Model = typeof modelOptions[number];
type MediaKind = "image" | "video";
type TextModel = Extract<Model, { kind: "text" }>;
type Result = {
  plan: Plan; day: string; model?: Model; mediaModel?: Model;
  textError?: string; mediaError?: string; shotPrompts?: string[]; preparedReel?: ReelScript; research?: Research;
  text?: string; textFormat?: TextFormat; evidence?: { url: string; excerpt: string; story?: StoryEvidence; reviewMode?: Copy["review_mode"] };
  taskId?: string; url?: string; failed?: boolean; stopped?: boolean; reel?: ReelScript; reelCaptions?: string[];
};
type Workspace = { result?: Result; drafts?: Record<string, Result> };
type CatalogDay = { day: string; label: string; plans: Plan[] };
const planKey = (plan: Plan) => `${plan.id}:${plan.at}`;
const storageKey = "planbudet-single-event-v1";
const catalogRule = { ...initialRule, after: "00:00", count: 1 };
const button = "rounded-lg bg-[#18383b] px-4 py-2 text-white disabled:opacity-50";

class EditorRequestError extends Error {
  constructor(readonly status: number, message: string, readonly shotPrompts?: string[]) { super(message); }
}

async function readJson<T>(path: string, body?: object, signal?: AbortSignal): Promise<T> {
  const response = await fetch("/api/editor/" + path, {
    cache: "no-store", signal,
    ...(body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {}),
  });
  const data = await response.json();
  if (!response.ok) {
    const detail = data.detail;
    throw new EditorRequestError(response.status,
      typeof detail === "string" ? detail : detail?.message ?? "Редактор не получил результат.",
      Array.isArray(detail?.shot_prompts) ? detail.shot_prompts : undefined);
  }
  return data;
}

async function scan(day: string) {
  return candidates(await readJson<Parameters<typeof candidates>[0]>("content-catalog?day=" + encodeURIComponent(day)), day, catalogRule);
}

type Research = {
  research_id: string;
  source_url: string;
  status: "live" | "snapshot" | "catalog" | "expanded";
  excerpt: string;
  angle: string;
  page_sections?: { title?: string; page_text?: string; captured_text?: string; credits?: string[]; cast?: string[] };
};

type StoryEvidence = { setup: string; development: string; audience_detail: string };
const storyLabels = { setup: "Завязка", development: "Развитие", audience_detail: "Что ждёт зрителя" } as const;

type Copy = { body?: string; review_mode?: "reviewed" | "source_quote"; story_evidence?: StoryEvidence; hook: string; comment: string; quote: string; source_url: string; source_excerpt: string };

async function catalogCount(): Promise<number | undefined> {
  try {
    const response = await fetch("/api/editor/content-catalog?view=count", {
      cache: "no-store", signal: AbortSignal.timeout(14000),
    });
    if (!response.ok) return;
    const data = await response.json();
    if (typeof data.count === "number" && Number.isSafeInteger(data.count) && data.count >= 0) return data.count;
  } catch {
    // A failed lookup still allows a post with an unnumbered CTA.
  }
}

const socialSources = [
  ["threads", "Threads"], ["instagram", "Instagram"], ["telegram", "Telegram"],
  ["vk", "ВКонтакте"], ["youtube", "YouTube"], ["max", "MAX"], ["crosspost", "Кросспостинг"],
] as const;
type SocialSource = typeof socialSources[number][0];

function postDetails(plan: Plan, socialSource: SocialSource, count?: number) {
  const url = new URL("/afisha", petersburgUrl);
  url.searchParams.set("utm_source", socialSource);
  url.searchParams.set("utm_medium", "social");
  targetPostUrl(url, plan.at, plan.id);
  const total = count === undefined ? "" : new Intl.NumberFormat("ru-RU").format(count);
  const plural = count === undefined ? "many" : new Intl.PluralRules("ru-RU").select(count);
  const events = plural === "one" ? "событие" : plural === "few" ? "события" : "событий";
  const invitation = total
    ? `«План будет!» поможет найти повод выйти из дома. В афише ${total} ${events}.`
    : "«План будет!» поможет найти повод выйти из дома.";
  const ending = `${invitation}\nВыберите свой → ${url.href}`;
  const facts = [`«${plan.title}»`, `${planTime(plan.at)} · ${plan.venue}`].join("\n");
  return { facts, ending };
}

const textFormats = {
  universal: { label: "Универсальный", limit: 500, source: "crosspost", guidance: "Компактный анонс для разных площадок. Начни с детали, понятной без видео." },
  threads: { label: "Threads", limit: 500, source: "threads", guidance: "Разговорный пост с коротким заходом и компактными абзацами." },
  vk: { label: "ВКонтакте", limit: 2000, source: "vk", guidance: "Самостоятельный анонс для ленты VK. Покажи, что ждёт посетителя, и добавь подтверждённые детали программы." },
  youtube: { label: "YouTube Shorts", limit: 2000, source: "youtube", guidance: "Описание к короткому видео. В первых строках объясни, что за событие и чем оно интересно зрителю ролика." },
} as const;
type TextFormat = keyof typeof textFormats;

function TextFormatSelect({ value, onChange, disabled }: {
  value: TextFormat; onChange: (format: TextFormat) => void; disabled?: boolean;
}) {
  return <label className="block text-sm">Формат текста
    <select className="mt-1 block max-w-full rounded border p-2" value={value} disabled={disabled}
      onChange={event => onChange(event.target.value as TextFormat)}>
      {(Object.keys(textFormats) as TextFormat[]).map(format => <option key={format} value={format}>
        {textFormats[format].label} · до {textFormats[format].limit} знаков
      </option>)}
    </select>
  </label>;
}
const characterCount = (text: string) => Array.from(text).length;

function joinCrosspost(parts: string[]) {
  return parts.map(part => part.trim()).filter(Boolean).join("\n\n");
}

function assembleText({ facts, ending }: ReturnType<typeof postDetails>, draft: Copy, crosspostLimit: number) {
  if (draft.body) {
    const body = draft.body.trim().split(/\n\s*\n/).map(paragraph => paragraph.replace(/\s+/g, " ").trim())
      .filter(Boolean).join("\n\n");
    if (body && characterCount(joinCrosspost([body, facts, ending])) <= crosspostLimit) return joinCrosspost([body, facts, ending]);
  }
  const quote = draft.quote ? `«${draft.quote}»` : "";
  const variants = [
    [draft.hook, quote, draft.comment, facts],
    [draft.hook, quote, facts],
    [quote, facts],
    [draft.hook, facts, draft.comment],
    [draft.hook, facts],
  ].map(parts => [...parts.filter(Boolean), ending].join("\n\n"));
  if (!quote) variants.splice(1, 2);
  return variants.find(text => characterCount(text) <= crosspostLimit) ?? joinCrosspost([facts, ending]);
}

async function postFromBrief(plan: Plan, research: Research, socialSource: SocialSource, format: TextFormat, evidence?: StoryEvidence): Promise<Partial<Result>> {
  const crosspostLimit = textFormats[format].limit;
  const { facts, ending } = postDetails(plan, socialSource, await catalogCount());
  const fragments = evidence ? Object.values(evidence).filter(value => value.trim()) : [];
  const paragraphs = fragments.length ? fragments : research.excerpt.split(/\n+/);
  const suffix = joinCrosspost([facts, ending]);
  if (characterCount(suffix) > crosspostLimit) throw new Error("Название, расписание и ссылка превышают лимит формата.");
  const segmenter = new Intl.Segmenter("ru", { granularity: "sentence" });
  const selected: string[] = [];
  for (const paragraph of paragraphs) {
    const sentences: string[] = [];
    for (const { segment } of segmenter.segment(paragraph.trim())) {
      const candidate = [...sentences, segment.trim()].join(" ");
      if (characterCount(joinCrosspost([...selected, candidate, suffix])) > crosspostLimit) break;
      sentences.push(segment.trim());
    }
    if (sentences.length) selected.push(sentences.join(" "));
  }
  return { text: joinCrosspost([...selected, suffix]), model: undefined, textError: undefined, textFormat: format,
    evidence: { url: research.source_url, excerpt: research.excerpt, story: evidence } };
}

async function generatePost(plan: Plan, research: Research, editorialPrompt: string, textModel: TextModel, socialSource: SocialSource, format: TextFormat): Promise<Partial<Result>> {
  const details = postDetails(plan, socialSource, await catalogCount());
  const crosspostLimit = textFormats[format].limit;
  const limit = crosspostLimit - characterCount(joinCrosspost([details.facts, details.ending])) - 2;
  if (limit < 80) throw new EditorRequestError(400, "Название и место занимают слишком много места для выбранного формата.");
  const draft = await readJson<Copy>("threads-copy", {
    offer_id: plan.id, research_id: research.research_id, kie_model: textModel.id,
    editorial_prompt: [editorialPrompt, textFormats[format].guidance].filter(Boolean).join("\n"), body_limit: Math.min(limit, 1800),
  });
  return {
    model: textModel, text: assembleText(details, draft, crosspostLimit), textError: undefined, textFormat: format,
    evidence: { url: draft.source_url, excerpt: draft.source_excerpt, story: draft.story_evidence, reviewMode: draft.review_mode },
  };
}

async function generateReviewedPost(plan: Plan, research: Research, prompt: string, model: TextModel, socialSource: SocialSource, format: TextFormat) {
  try {
    return { draft: await generatePost(plan, research, prompt, model, socialSource, format), research };
  } catch (error) {
    if (!(error instanceof EditorRequestError) || error.status !== 422) throw error;
    const expanded = await readJson<Research>("content-research", { offer_id: plan.id, starts_at: plan.at, deep: true });
    if (expanded.excerpt === research.excerpt) throw error;
    return { draft: await generatePost(plan, expanded, prompt, model, socialSource, format), research: expanded };
  }
}

function EventPoster({ plan, taskId, original, onMedia }: {
  plan: Plan; taskId: string; original: string; onMedia: (taskId: string, blob: Blob) => void;
}) {
  const [poster, setPoster] = useState("");
  const [error, setError] = useState(false);
  const [extension, setExtension] = useState("png");
  useEffect(() => {
    let active = true;
    let objectUrl = "";
    void fetch("/api/editor/content-media/" + encodeURIComponent(taskId) + "/image")
      .then(response => {
        if (!response.ok) throw new Error("Не удалось загрузить постер");
        return response.blob();
      })
      .then(blob => {
        if (!active) return;
        objectUrl = URL.createObjectURL(blob);
        setExtension(blob.type === "image/jpeg" ? "jpg" : blob.type === "image/webp" ? "webp" : "png");
        setPoster(objectUrl);
        onMedia(taskId, blob);
      })
      .catch(() => { if (active) setError(true); });
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [taskId, onMedia]);
  return <div className="space-y-2">
    {poster && <>
      <img className="max-h-96 max-w-full rounded-lg" alt={`${plan.title} · ${planTime(plan.at)} · ${plan.venue}`} src={poster}/>
      <a className="underline" href={poster} download={"plan-budet-event." + extension}>Скачать постер</a>
    </>}
    {error && <>
      <p role="status">Не удалось загрузить файл постера.</p>
      <img className="max-h-96 max-w-full rounded-lg" alt="Иллюстрация события" src={original}/>
    </>}
    {!poster && !error && <p role="status">Загружаем постер…</p>}
  </div>;
}

const promptFields = [
  ["research", "Исследователь карточки", "Извлекает факты из текста страницы площадки."],
  ["search", "Поиск источников", "Ищет дополнительную страницу события."],
  ["author", "Автор поста", "Содержание, структура и интонация текста."],
  ["review", "Проверка поста", "Сверяет черновик с описанием и возвращает замечания."],
  ["poster", "Иллюстрация", "Композиция и стиль изображения."],
  ["screenwriter", "Сценарист видео", "История, действия и титры для трёх сцен."],
  ["kling", "Kling", "Общая визуальная инструкция, которая добавляется к каждой сцене."],
] as const;
type PromptKey = typeof promptFields[number][0];

function PromptField({ promptKey, title, description }: { promptKey: PromptKey; title: string; description: string }) {
  const [value, setValue] = useState("");
  const [saved, setSaved] = useState<string>();
  const [continuity, setContinuity] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const path = promptKey === "author" ? "threads-copy/prompts" : "content-media/prompts";

  async function sync(input?: string | null) {
    setBusy(true);
    setStatus("");
    try {
      const request = input === undefined ? undefined :
        promptKey === "author" ? { author: input } : { key: promptKey, value: input };
      const data = await readJson<Record<PromptKey, string> & { continuity?: string }>(path, request);
      setSaved(data[promptKey]);
      if (promptKey === "screenwriter") setContinuity(data.continuity ?? "");
      setValue(data[promptKey]);
      if (input !== undefined) setStatus(input === null ? "Восстановлен стандартный промпт." : "Сохранено для следующей генерации.");
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Не удалось обновить промпт.");
    } finally {
      setBusy(false);
    }
  }

  return <details className="rounded-lg border bg-white p-3" onToggle={event => {
    if (event.currentTarget.open && saved === undefined && !busy) void sync();
  }}>
    <summary className="cursor-pointer font-semibold">{title}</summary>
    <p className="my-2 text-sm text-neutral-600">{description}</p>
    {saved !== undefined && <>
      <textarea aria-label={title} rows={promptKey === "kling" ? 3 : 9} maxLength={promptKey === "kling" ? 179 : 12000}
        className="block w-full rounded border p-2 text-sm" value={value} disabled={busy}
        onChange={event => setValue(event.target.value)}/>
      <div className="mt-2 flex flex-wrap gap-3">
        <button type="button" className={button} disabled={busy || !value.trim() || value.trim() === saved}
          onClick={() => void sync(value)}>Сохранить</button>
        <button type="button" className="underline" disabled={busy} onClick={() => void sync(null)}>Вернуть стандартный</button>
      </div>
    </>}
    {continuity && <details className="mt-2 text-sm"><summary>Дополнение для связанных сцен</summary>
      <p className="mt-1 whitespace-pre-wrap">{continuity}</p></details>}
    {busy && <p role="status">Загрузка…</p>}
    {status && <p role="status" className="mt-2 text-sm">{status}</p>}
    {saved === undefined && status && <button type="button" className="underline" onClick={() => void sync()}>Повторить загрузку</button>}
  </details>;
}

function ReelComposer({ taskId, plan, original, script, captions, onCaption, onMedia, style }: {
  style: VideoStyle;
  taskId: string; plan: Plan; original: string; script: ReelScript;
  captions?: string[]; onCaption: (taskId: string, index: number, value: string) => void;
  onMedia: (taskId: string, blob?: Blob) => void;
}) {
  const captionsKey = JSON.stringify(captions ?? script.scenes.map(scene => scene.caption));
  const source = "/api/editor/content-media/" + encodeURIComponent(taskId) + "/video";
  const [file, setFile] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [waitingForTab, setWaitingForTab] = useState(false);
  const [saveWarning, setSaveWarning] = useState("");

  useEffect(() => () => { if (file) URL.revokeObjectURL(file); }, [file]);
  useEffect(() => {
    setFile("");
    setError("");
    setSaveWarning("");
    onMedia(taskId);
    const values: string[] = JSON.parse(captionsKey);
    setBusy(false);
    const controller = new AbortController();
    const onVisibility = () => {
      if (document.visibilityState === "hidden") {
        controller.abort();
        setBusy(false);
        setWaitingForTab(true);
      } else if (controller.signal.aborted) {
        setWaitingForTab(false);
        setAttempt(previous => previous + 1);
      }
    };
    const timer = window.setTimeout(async () => {
      const signal = controller.signal;
      try {
        const key = JSON.stringify([plan.title, plan.at, plan.venue, values, script.seconds, script.music_mood, script.bpm, style]);
        const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(key));
        const id = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
        const archive = "/api/editor/content-media/" + encodeURIComponent(taskId) + "/edited/" + id;
        const stored = await fetch(archive, { cache: "no-store", signal });
        if (stored.status === 200) {
          const blob = await stored.blob();
          if (signal.aborted) return;
          setFile(URL.createObjectURL(blob));
          onMedia(taskId, blob);
          return;
        }
        if (values.some(caption => !caption.trim())) return;
        document.addEventListener("visibilitychange", onVisibility);
        if (document.visibilityState === "hidden") {
          onVisibility();
          return;
        }
        setWaitingForTab(false);
        setBusy(true);
        const edited = { ...script, scenes: script.scenes.map((scene, i) => ({ ...scene, caption: values[i] })) };
        const blob = await renderReel(source, plan, edited, signal, style);
        if (signal.aborted) return;
        document.removeEventListener("visibilitychange", onVisibility);
        setFile(URL.createObjectURL(blob));
        onMedia(taskId, blob);
        if (stored.status !== 404) {
          try {
            const saved = await fetch(archive, { method: "PUT", body: blob });
            if (!saved.ok) throw new Error("Save failed");
          } catch {
            if (!signal.aborted) setSaveWarning("Не удалось сохранить MP4 на диске. Скачайте готовый файл.");
          }
        }
      } catch (error) {
        if (!controller.signal.aborted) setError(error instanceof Error ? error.message : "Монтаж не удался.");
      } finally {
        if (!controller.signal.aborted) setBusy(false);
      }
    }, 450);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
      controller.abort();
    };
  }, [attempt, captionsKey, onMedia, plan, script, source, style, taskId]);

  return <div className="space-y-3">
    <details>
      <summary>Сценарий и титры</summary>
      <ol className="space-y-2">
        {script.scenes.map((scene, i) => <li key={i}>
          <label className="block">Сцена {i + 1} · {script.seconds[i]} с
            <input className="block w-full rounded border p-2" maxLength={54} value={captions?.[i] ?? scene.caption}
              onChange={event => onCaption(taskId, i, event.target.value)}/>
          </label>
          <details className="text-sm">
            <summary>Описание кадра</summary>
            <p className="whitespace-pre-wrap">{scene.visual}</p>
          </details>
        </li>)}
      </ol>
      <p className="text-sm">Инструментальная дорожка · {script.music_mood} · {script.bpm} BPM</p>
    </details>
    {file && <>
      <video className="max-h-96" controls playsInline src={file}/>
      <a className="underline" href={file} download="plan-budet-reel.mp4">Скачать MP4</a>
    </>}
    {busy && <p role="status">Монтируем титры и музыку…</p>}
    {waitingForTab && <p role="status">Откройте эту вкладку, чтобы продолжить монтаж.</p>}
    {error && <div className="space-y-1">
      <p role="status">{error}</p>
      <button type="button" className="underline" onClick={() => setAttempt(previous => previous + 1)}>Повторить монтаж</button>
    </div>}
    {saveWarning && <p role="status">{saveWarning}</p>}
    <a className="block underline" href={source} download="kling-original.mp4">Скачать исходник</a>
    <a className="block underline" href={original} target="_blank" rel="noreferrer">Открыть исходное видео Kling</a>
  </div>;
}

export function ThreadsTomorrow() {
  const [style, setStyle] = useState(defaultVideoStyle);
  const [styleDraft, setStyleDraft] = useState(defaultVideoStyle);
  const [styleNotice, setStyleNotice] = useState("");
  const [styleReady, setStyleReady] = useState(false);
  const [savingStyle, setSavingStyle] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    void readJson<VideoStyle>("content-auto/video-style", undefined, controller.signal).then(value => {
      setStyle(value);
      setStyleDraft(value);
      setStyleReady(true);
    }).catch(error => { if (!controller.signal.aborted) setStyleNotice(error.message); });
    return () => controller.abort();
  }, []);
  const [mode, setMode] = useState<"manual" | "automatic" | "week">("manual");
  const [chainScenes, setChainScenes] = useState(false);
  const [withText, setWithText] = useState(true);
  const [textFormat, setTextFormat] = useState<TextFormat>("universal");
  const [socialSource, setSocialSource] = useState<SocialSource>("crosspost");
  function chooseTextFormat(format: TextFormat) {
    setTextFormat(format);
    setSocialSource(textFormats[format].source);
  }
  const [textModel, setTextModel] = useState<TextModel>(modelOptions[0]);
  const [mediaKind, setMediaKind] = useState<MediaKind | "none">("video");
  const [imageModel, setImageModel] = useState<Model>(modelOptions[1]);
  const [workspace, setWorkspace] = useState<Workspace>({});
  const [catalog, setCatalog] = useState<CatalogDay[]>([]);
  const [catalogLoading, setCatalogLoading] = useState(false);
  const [catalogError, setCatalogError] = useState("");
  const [queue, setQueue] = useState<"today" | "tomorrow" | "drafts">("tomorrow");
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [draftStatus, setDraftStatus] = useState("");
  const [selection, setSelection] = useState<{ plan: Plan; day: string }>();
  const [mobileCard, setMobileCard] = useState(false);
  const [cardClosed, setCardClosed] = useState(false);
  const [refreshingSource, setRefreshingSource] = useState(false);
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [retrying, setRetrying] = useState<"text" | "media" | "prompts">();
  const [researching, setResearching] = useState(false);
  const [notice, setNotice] = useState("");
  const [preparationFailure, setPreparationFailure] = useState<{ key: string; message: string }>();
  const result = workspace.result;
  const [publicationMedia, setPublicationMedia] = useState<{ taskId: string; blob: Blob }>();
  const onPublicationMedia = useCallback((taskId: string, blob?: Blob) => {
    setPublicationMedia(previous => blob ? { taskId, blob } : previous?.taskId === taskId ? undefined : previous);
  }, []);
  const onReelCaption = useCallback((taskId: string, index: number, value: string) => {
    setWorkspace(previous => {
      const result = previous.result;
      if (result?.taskId !== taskId || !result.reel) return previous;
      const captions = [...(result.reelCaptions ?? result.reel.scenes.map(scene => scene.caption))];
      captions[index] = value;
      return { ...previous, result: { ...result, reelCaptions: captions } };
    });
  }, []);
  const pending = Boolean(result?.taskId && !result.url && !result.failed && !result.stopped);
  const [chainProgress, setChainProgress] = useState<{ taskId: string; scene: number }>();
  const [delayedTaskId, setDelayedTaskId] = useState<string>();
  const delayed = pending && delayedTaskId === result?.taskId;

  async function stopMediaWaiting(taskId: string) {
    try {
      await readJson("content-media/" + encodeURIComponent(taskId) + "/stop-waiting", {});
      setWorkspace(previous => previous.result?.taskId === taskId
        ? { ...previous, result: { ...previous.result!, stopped: true } } : previous);
      setNotice("");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Не удалось остановить ожидание.");
    }
  }

  useEffect(() => {
    try {
      const saved = localStorage.getItem(storageKey);
      if (saved) {
        const previous: Workspace = JSON.parse(saved);
        function restoreDraft(draft: Result) {
          return draft.text === undefined ? draft : { ...draft, text: updatePostCampaign(draft.text, draft.plan.at, draft.plan.id) };
        }
        setWorkspace({
          result: previous.result && restoreDraft(previous.result),
          drafts: previous.drafts && Object.fromEntries(Object.entries(previous.drafts)
            .map(([key, draft]) => [key, restoreDraft(draft)])),
        });
      }
      const savedFormats = localStorage.getItem(storageKey + ":formats");
      if (savedFormats) {
        const saved = JSON.parse(savedFormats);
        if (typeof saved.chainScenes === "boolean") setChainScenes(saved.chainScenes);
        if (typeof saved.withText === "boolean") setWithText(saved.withText);
        if (saved.mediaKind === "none" || saved.mediaKind === "image" || saved.mediaKind === "video") setMediaKind(saved.mediaKind);
        const text = modelOptions.find(option => option.kind === "text" && option.id === saved.textModel);
        const image = modelOptions.find(option => option.kind === "image" && option.id === saved.imageModel);
        if (text?.kind === "text") setTextModel(text);
        if (image?.kind === "image") setImageModel(image);
      }
    } catch {
      setNotice("Не удалось восстановить предыдущий результат.");
    }
    setReady(true);
  }, []);

  useEffect(() => {
    if (!ready) return;
    try { localStorage.setItem(storageKey, JSON.stringify(workspace)); }
    catch { setNotice("Браузер не смог сохранить результат."); }
  }, [ready, workspace]);

  useEffect(() => {
    if (!ready) return;
    try {
      localStorage.setItem(storageKey + ":formats", JSON.stringify({
        withText, chainScenes, mediaKind, textModel: textModel.id, imageModel: imageModel.id,
      }));
    } catch { setNotice("Браузер не смог сохранить настройки формата."); }
  }, [ready, withText, chainScenes, mediaKind, textModel, imageModel]);

  useEffect(() => {
    const taskId = result?.taskId;
    if (!pending || !taskId) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let delay = 3500;
    async function poll() {
      try {
        const response = await readJson<{ state: string; url?: string; error?: string; delayed?: boolean; scene?: number }>(
          "content-media/" + encodeURIComponent(taskId!) + (result?.mediaModel?.kind === "video" ? "?archive=video" : ""), undefined, controller.signal);
        if (controller.signal.aborted) return;
        if (response.state === "success" || response.state === "fail" || response.state === "stopped") {
          setWorkspace(previous => previous.result?.taskId === taskId
            ? { ...previous, result: { ...previous.result!, url: response.url, failed: response.state === "fail", stopped: response.state === "stopped", mediaError: response.error } }
            : previous);
          setNotice("");
          return;
        }
        if (response.scene && taskId) setChainProgress({ taskId, scene: response.scene });
        if (response.delayed) setDelayedTaskId(taskId);
        setNotice("");
      } catch {
        if (controller.signal.aborted) return;
        setNotice("Не удалось проверить статус. Редактор повторит проверку задачи.");
      }
      delay = Math.min(delay * 1.4, 20000);
      timer = setTimeout(poll, delay);
    }
    timer = setTimeout(poll, delay);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [pending, result?.taskId, result?.mediaModel?.kind]);

  useEffect(() => {
    const taskId = result?.taskId;
    if (!result?.failed || result.mediaError || !taskId) return;
    const controller = new AbortController();
    void readJson<{ error?: string }>("content-media/" + encodeURIComponent(taskId), undefined, controller.signal)
      .then(response => {
        if (controller.signal.aborted || !response.error) return;
        setWorkspace(previous => previous.result?.taskId === taskId
          ? { ...previous, result: { ...previous.result, mediaError: response.error } } : previous);
      })
      .catch(() => {});
    return () => controller.abort();
  }, [result?.failed, result?.taskId, result?.mediaError]);

  const loadCatalog = useCallback(async () => {
    setCatalogLoading(true);
    setCatalogError("");
    try {
      const days = await Promise.all([0, 1].map(async offset => {
        const day = issueDay(offset);
        return { day, label: offset ? "Завтра" : "Сегодня", plans: await scan(day) };
      }));
      setCatalog(days);
    } catch (error) {
      setCatalogError(error instanceof Error ? error.message : "Не удалось обновить каталог.");
    } finally {
      setCatalogLoading(false);
    }
  }, []);

  useEffect(() => { void loadCatalog(); }, [loadCatalog]);

  function showResult(next: Result) {
    setWorkspace(previous => {
      const drafts = { ...previous.drafts };
      if (previous.result) drafts[planKey(previous.result.plan)] = previous.result;
      delete drafts[planKey(next.plan)];
      return { result: next, drafts };
    });
  }

  async function generate(plan: Plan, day: string, textMode: "brief" | "author" | "none") {
    const key = planKey(plan);
    const existing = result && planKey(result.plan) === key ? result : workspace.drafts?.[key];
    if (existing?.taskId && !existing.url && !existing.failed && !existing.stopped) {
      if (existing !== result) showResult(existing);
      return;
    }
    setBusy(true);
    setNotice("");
    setPreparationFailure(undefined);
    try {
      const currentPlans = await scan(day);
      if (!currentPlans.some(item => sameFacts(item, plan))) {
        throw new Error("Событие изменилось или уже началось. Обновите каталог.");
      }
      const mediaModel = mediaKind === "image" ? imageModel : mediaKind === "video" ? modelOptions[3] : undefined;
      setResearching(true);
      let research = await readJson<Research>("content-research", { offer_id: plan.id, starts_at: plan.at });
      setResearching(false);
      let draft: Partial<Result> = {};
      if (textMode !== "none") {
        try {
          if (textMode === "brief") draft = await postFromBrief(plan, research, socialSource, textFormat);
          else ({ draft, research } = await generateReviewedPost(plan, research, "", textModel, socialSource, textFormat));
        } catch (error) {
          draft = { model: textModel, textError: error instanceof Error ? error.message : "Текст не готов." };
        }
      }
      showResult({ plan, day, research, ...draft });
      if (mediaModel && mediaKind !== "none") {
        let media: Partial<Result>;
        try {
          const task = await readJson<{ task_id: string; reel?: ReelScript; shot_prompts?: string[] }>("content-media", {
            offer_id: plan.id, research_id: research.research_id, model: mediaModel.id,
            scripted: mediaKind === "video", chained: mediaKind === "video" && chainScenes,
            post_text: draft.text?.slice(0, 2000) ?? "", category: plan.category ?? "",
            schedule_label: planTime(plan.at), venue_label: plan.venue,
          });
          media = { taskId: task.task_id, reel: task.reel, shotPrompts: task.shot_prompts, mediaModel };
        } catch (error) {
          media = { mediaModel, shotPrompts: error instanceof EditorRequestError ? error.shotPrompts : undefined, mediaError: error instanceof Error ? error.message : "Медиа не готово." };
        }
        setWorkspace(previous => previous.result && planKey(previous.result.plan) === planKey(plan)
          ? { ...previous, result: { ...previous.result, ...media } } : previous);
      }
    } catch (error) {
      setPreparationFailure({ key: planKey(plan), message: error instanceof Error ? error.message : "Генерация не удалась." });
    } finally {
      setResearching(false);
      setBusy(false);
    }
  }

  async function retry(kind: "text" | "media" | "prompts", useBrief = false) {
    if (!result || retrying || (kind !== "text" && pending)) return;
    const { plan, day } = result;
    const mediaModel = result.mediaModel?.kind === "video" || (!result.mediaModel && mediaKind === "video")
      ? modelOptions[3] : imageModel;
    setRetrying(kind);
    function update(patch: Partial<Result>) {
      setWorkspace(previous => previous.result && planKey(previous.result.plan) === planKey(plan)
        ? { ...previous, result: { ...previous.result, ...patch } }
        : previous);
    }
    try {
      if (!(await scan(day)).some(item => sameFacts(item, plan)))
        throw new Error("Событие изменилось. Подготовьте новый пост.");
      let research = result.research;
      async function request(current: Research): Promise<Partial<Result>> {
        if (kind === "text") {
          if (useBrief) return postFromBrief(plan, current, socialSource, textFormat, result?.evidence?.story);
          const reviewed = await generateReviewedPost(plan, current, "", textModel, socialSource, textFormat);
          return { ...reviewed.draft, research: reviewed.research };
        }
        const task = await readJson<{ task_id?: string; reel?: ReelScript; shot_prompts?: string[] }>("content-media", {
          offer_id: plan.id, research_id: current.research_id, model: mediaModel.id, scripted: mediaModel.kind === "video", chained: mediaModel.kind === "video" && chainScenes,
          post_text: result?.text?.slice(0, 2000) ?? "", category: plan.category ?? "",
          schedule_label: planTime(plan.at), venue_label: plan.venue,
          ...(kind === "prompts" ? { prompts_only: true,
            previous_prompts: result?.preparedReel?.shot_prompts ?? result?.shotPrompts ?? result?.reel?.shot_prompts ?? [] }
            : { prepared_reel: result?.preparedReel }),
        });
        if (kind === "prompts") {
          if (!task.reel) throw new Error("Сценарист не вернул новые промпты.");
          return { preparedReel: task.reel };
        }
        return { taskId: task.task_id, reel: task.reel, shotPrompts: task.shot_prompts, preparedReel: undefined,
          reelCaptions: undefined, mediaModel, failed: false, stopped: false, mediaError: undefined, url: undefined };
      }
      if (!research?.research_id) research = await readJson<Research>("content-research", { offer_id: plan.id, starts_at: plan.at });
      let patch: Partial<Result>;
      try {
        patch = await request(research);
      } catch (error) {
        if (!(error instanceof EditorRequestError) || error.status !== 409) throw error;
        research = await readJson<Research>("content-research", { offer_id: plan.id, starts_at: plan.at });
        patch = await request(research);
      }
      update({ research, ...patch });
    } catch (error) {
      const message = error instanceof Error ? error.message : "Не удалось повторить генерацию.";
      if (kind === "prompts") setNotice(message);
      else update(kind === "text" ? { textError: message, model: textModel } : { mediaError: message, shotPrompts: error instanceof EditorRequestError ? error.shotPrompts : undefined });
    } finally {
      setRetrying(undefined);
    }
  }

  async function copy() {
    if (!result?.text) return;
    setBusy(true);
    try {
      if (!(await scan(result.day)).some(plan => sameFacts(plan, result.plan)))
        throw new Error("Событие изменилось. Подготовьте новый пост.");
      await navigator.clipboard.writeText(updatePostCampaign(result.text, result.plan.at, result.plan.id));
      setNotice("Пост скопирован.");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Не удалось скопировать пост.");
    } finally {
      setResearching(false);
      setBusy(false);
    }
  }

  const crosspostLimit = textFormats[result?.textFormat ?? "universal"].limit;
  const length = Array.from(result?.text ?? "").length;
  const locked = !ready || busy || !!retrying || refreshingSource;
  const selected = cardClosed ? undefined : selection ?? result;
  const drafts = { ...workspace.drafts, ...(result ? { [planKey(result.plan)]: result } : {}) };
  const group = catalog[queue === "today" ? 0 : 1];
  const queueItems = queue === "drafts" ? Object.values(drafts) : (group?.plans ?? []).map(plan => ({
    plan, day: group.day,
  }));
  function statusOf(draft?: Result) {
    if (!draft) return "Новое";
    if (draft.mediaError || draft.textError || draft.failed) return "Нужна проверка";
    if (draft.stopped) return "Ожидание остановлено";
    if (draft.taskId && !draft.url) return "Kie готовит файл";
    if (draft.url || draft.text !== undefined) return "Черновик";
    return "В работе";
  }
  const categories = [...new Set(queueItems.map(item => item.plan.category).filter(Boolean))] as string[];
  const visibleQueue = queueItems.filter(({ plan }) => {
    const normalized = query.trim().toLocaleLowerCase("ru");
    return (!category || plan.category === category)
      && (!draftStatus || statusOf(drafts[planKey(plan)]) === draftStatus)
      && (!normalized || (plan.title + " " + plan.venue).toLocaleLowerCase("ru").includes(normalized));
  });

  function selectEvent(plan: Plan, day: string) {
    const key = planKey(plan);
    const existing = drafts[key];
    setSelection({ plan, day });
    setMobileCard(true);
    setCardClosed(false);
    setNotice("");
    if (existing) {
      if (existing !== result) showResult(existing);
    } else if (result) {
      setWorkspace(previous => ({
        drafts: { ...previous.drafts, [planKey(result.plan)]: result },
      }));
    }
  }

  async function rereadSource() {
    if (!result || locked) return;
    const { plan } = result;
    setRefreshingSource(true);
    setNotice("");
    try {
      const research = await readJson<Research>("content-research", { offer_id: plan.id, starts_at: plan.at });
      setWorkspace(previous => previous.result && planKey(previous.result.plan) === planKey(plan)
        ? { ...previous, result: { ...previous.result, research } } : previous);
      setNotice("Источник обновлён.");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Не удалось перечитать источник.");
    } finally {
      setRefreshingSource(false);
    }
  }

  const block = "min-w-0 scroll-mt-6 space-y-3 rounded-xl border border-[#dedbd3] bg-white p-4 sm:p-5";
  const control = "rounded-lg border border-[#dedbd3] bg-white px-3 py-2 text-sm";
  return <section className="space-y-4 rounded-2xl border border-[#dedbd3] bg-[#f5f4f0] p-3 sm:p-5">
    <header className="flex flex-wrap items-center justify-between gap-3">
      <h2 className="text-2xl font-black tracking-tight sm:text-3xl">Контент-завод</h2>
      <details className="w-full rounded-xl border bg-[#f5f4f0] p-3">
        <summary className="cursor-pointer font-semibold">Настройки промптов</summary>
        <div className="mt-3 grid gap-3">
          {promptFields.map(([key, title, description]) =>
            <PromptField key={key} promptKey={key} title={title} description={description}/>)}
        </div>
      </details>
      <details className="w-full rounded-xl border bg-white p-3">
        <summary className="cursor-pointer font-semibold">Оформление видео</summary>
        <p className="my-2 text-sm">Общие настройки титров для ручного и автоматического монтажа.</p>
        <fieldset disabled={!styleReady || savingStyle} className="flex flex-wrap items-center gap-3">
          {([["text", "Текст"], ["accent", "Акцент"], ["date", "Дата и время"], ["gradient", "Затемнение"]] as const).map(([key, label]) =>
            <label key={key} className="flex items-center gap-2">{label}
              <input type="color" value={styleDraft[key]} onChange={event => setStyleDraft({ ...styleDraft, [key]: event.target.value })}/>
            </label>)}
          <label>Размер титров <input type="number" min={30} max={60} value={styleDraft.caption_size}
            onChange={event => setStyleDraft({ ...styleDraft, caption_size: Number(event.target.value) })}/></label>
          <button type="button" className="rounded border px-2 py-1" onClick={() => setStyleDraft(defaultVideoStyle)}>Вернуть фирменные настройки</button>
          <button type="button" className="rounded border px-2 py-1" onClick={async () => {
            setSavingStyle(true);
            try {
              const saved = await readJson<VideoStyle>("content-auto/video-style", styleDraft);
              setStyle(saved);
              setStyleDraft(saved);
              setStyleNotice("Оформление сохранено.");
            } catch (error) {
              setStyleNotice(error instanceof Error ? error.message : "Не удалось сохранить оформление.");
            } finally { setSavingStyle(false); }
          }}>Сохранить оформление</button>
        </fieldset>
        {styleNotice && <p role="status">{styleNotice}</p>}
      </details>
    </header>
    <nav aria-label="Режим контент-завода" className="flex gap-2">
      <button type="button" className="rounded border px-3 py-2" aria-pressed={mode === "manual"} onClick={() => setMode("manual")}>Вручную</button>
      <button type="button" className="rounded border px-3 py-2" aria-pressed={mode === "automatic"} onClick={() => setMode("automatic")}>Автоматически</button>
      <button type="button" className="rounded border px-3 py-2" aria-pressed={mode === "week"} onClick={() => setMode("week")}>Недельный план</button>
    </nav>
    {mode === "automatic" && <ContentAutomation />}
    {mode === "week" && <EditorialWeek />}
    <div hidden={mode !== "manual"} className={mode !== "manual" ? "hidden" : "grid min-w-0 gap-4 lg:grid-cols-[minmax(16rem,21rem)_minmax(0,1fr)]"}>
      <aside aria-label="Очередь событий" className={block + (mobileCard ? " hidden lg:block" : "")}>
        <div className="flex items-center justify-between gap-2">
          <h3 className="font-bold">Очередь</h3>
          <button type="button" className="text-sm underline disabled:opacity-50" disabled={catalogLoading}
            onClick={() => void loadCatalog()}>Обновить каталог</button>
        </div>
        <div className="flex flex-wrap gap-1" role="group" aria-label="Список событий">
          {([["today", "Сегодня"], ["tomorrow", "Завтра"], ["drafts", "Черновики"]] as const).map(([key, label]) =>
            <button type="button" key={key} aria-pressed={queue === key}
              className={queue === key ? "rounded-lg bg-[#18383b] px-3 py-2 text-sm text-white" : control}
              onClick={() => { setQueue(key); setCategory(""); setDraftStatus(""); }}>{label}</button>)}
        </div>
        <input type="search" aria-label="Поиск по названию или площадке" placeholder="Название или площадка"
          className={control + " w-full"} value={query} onChange={event => setQuery(event.target.value)}/>
        <div className="flex flex-wrap gap-2">
          <select aria-label="Категория" className={control + " min-w-0 max-w-full"} value={category} onChange={event => setCategory(event.target.value)}>
            <option value="">Все категории</option>
            {categories.map(code => <option key={code} value={code}>{categoryLabel(code)}</option>)}
          </select>
          <select aria-label="Статус" className={control + " min-w-0 max-w-full"} value={draftStatus} onChange={event => setDraftStatus(event.target.value)}>
            <option value="">Все статусы</option>
            {["Новое", "В работе", "Черновик", "Kie готовит файл", "Нужна проверка", "Ожидание остановлено"].map(status =>
              <option key={status}>{status}</option>)}
          </select>
        </div>
        {catalogLoading && queue !== "drafts" && <p role="status" className="text-sm">Загружаем афишу…</p>}
        {catalogError && queue !== "drafts" && <p role="status" className="text-sm text-red-800">{catalogError}</p>}
        <ul className="max-h-[65vh] divide-y overflow-auto">
          {visibleQueue.map(({ plan, day }) => {
            const key = planKey(plan);
            const active = selected && planKey(selected.plan) === key;
            return <li key={key}>
              <button type="button" aria-pressed={!!active} disabled={locked}
                className={"block w-full rounded-lg px-3 py-3 text-left hover:bg-[#f5f4f0] disabled:opacity-60 " +
                  (active ? "bg-[#e6efeb] ring-1 ring-inset ring-[#a6bcb1]" : "")}
                onClick={() => selectEvent(plan, day)}>
                <span className="block break-words font-semibold">{plan.title}</span>
                <span className="block text-sm text-neutral-600">{planTime(plan.at)} · {plan.venue}</span>
                <span className="mt-1 block text-xs font-medium text-[#18383b]">{statusOf(drafts[key])}</span>
              </button>
            </li>;
          })}
        </ul>
        {!visibleQueue.length && (queue === "drafts" || (!catalogLoading && !catalogError)) && <p className="text-sm text-neutral-600">
          {query || category || draftStatus ? "По этим фильтрам ничего не найдено." : queue === "drafts" ? "Черновиков пока нет." : "Нет предстоящих событий с подтверждённым временем."}
        </p>}
      </aside>
      <div className={"min-w-0 space-y-4 " + (mobileCard ? "" : "hidden lg:block")}>
        {!selected && <div className={block}><p>Выберите событие в очереди, чтобы подготовить материал.</p></div>}
        {selected && <>
          <button type="button" className="text-sm font-semibold underline" onClick={() => { setCardClosed(true); setMobileCard(false); }}>Закрыть карточку</button>
          <header className={block}>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <h3 className="break-words text-xl font-black sm:text-2xl">{selected.plan.title}</h3>
                <p className="mt-1 text-sm text-neutral-700">{planTime(selected.plan.at)} · {selected.plan.venue}</p>
              </div>
              {/^https?:\/\//.test(selected.plan.source) && <a className={control} href={selected.plan.source}
                target="_blank" rel="noreferrer">Открыть анонс</a>}
            </div>
            {!result && <>
    <fieldset disabled={busy} className="grid gap-3 sm:grid-cols-2">
      <legend className="mb-2 font-bold">Что подготовить</legend>
      <label className="flex items-center gap-2">
        <input type="checkbox" checked={withText} onChange={event => setWithText(event.target.checked)}/>
        Текст поста
      </label>
      {withText && <TextFormatSelect value={textFormat} onChange={chooseTextFormat}/>}
      {withText && <label className="block">Соцсеть для ссылки
        <select className="ml-2 rounded border p-2" value={socialSource} onChange={event => {
          const source = socialSources.find(([id]) => id === event.target.value);
          if (source) setSocialSource(source[0]);
        }}>
          {socialSources.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
        </select>
      </label>}
      {withText && <label className="block">Модель для анонса с нуля
        <select className="ml-2 rounded-lg border bg-white p-2" value={textModel.id}
          onChange={event => {
            const selected = modelOptions.find(option => option.kind === "text" && option.id === event.target.value);
            if (selected?.kind === "text") setTextModel(selected);
          }}>
          {modelOptions.filter(option => option.kind === "text").map(option =>
            <option key={option.id} value={option.id}>{option.label}</option>)}
        </select>
      </label>}
      <div className="flex flex-wrap gap-4 sm:col-span-2">
        {([["none", "Без медиа"], ["image", "Постер"], ["video", "Видео"]] as const).map(([kind, label]) =>
          <label className="flex items-center gap-2" key={kind}>
            <input type="radio" name="event-media" checked={mediaKind === kind} onChange={() => setMediaKind(kind)}/>
            {label}
          </label>)}
      </div>
      {mediaKind === "image" && <label className="block">Модель изображения · 16:9
        <select className="ml-2 rounded-lg border bg-white p-2" value={imageModel.id}
          onChange={event => {
            const selected = modelOptions.find(option => option.id === event.target.value && option.kind === "image");
            if (selected) setImageModel(selected);
          }}>
          {modelOptions.filter(option => option.kind === "image").map(option =>
            <option key={option.id} value={option.id}>{option.label}</option>)}
        </select>
      </label>}
      {mediaKind === "video" && <label className="flex gap-2 text-sm"><input type="checkbox" checked={chainScenes} onChange={event => setChainScenes(event.target.checked)}/> Продолжать с последнего кадра · 3 задачи Kling</label>}
              </fieldset>
              {withText ? <div className="grid gap-2 sm:grid-cols-2">
                <button type="button" className={button} disabled={locked}
                  onClick={() => void generate(selected.plan, selected.day, "author")}>Написать анонс с нуля</button>
                <button type="button" className={button} disabled={locked}
                  onClick={() => void generate(selected.plan, selected.day, "brief")}>Собрать анонс из брифа</button>
              </div> : <button type="button" className={button} disabled={locked || mediaKind === "none"}
                onClick={() => void generate(selected.plan, selected.day, "none")}>Подготовить медиа</button>}
            </>}
            {result && <nav aria-label="Этапы подготовки" className="flex flex-wrap gap-2">
              {[
                ["source", "Источник", result.research ? "Прочитан" : "Нет данных"],
                ["text", "Текст", result.textError ? "Ошибка" : result.text !== undefined ? "Готов" : "Не выбран"],
                ["media", "Медиа", pending ? "В работе" : result.mediaError || result.failed ? "Ошибка" : result.stopped ? "Остановлено" : result.url ? "Получено" : result.mediaModel ? "В работе" : "Не выбрано"],
                ["publish", "Публикация", "PostMyPost"],
              ].map(([id, label, status]) => <a key={id} href={"#studio-" + id} className={control + " hover:bg-[#f5f4f0]"}>
                <span className="font-semibold">{label}</span><span className="block text-xs text-neutral-600">{status}</span>
              </a>)}
            </nav>}
            {(researching || busy || refreshingSource) && <p role="status" className="text-sm">
              {researching || refreshingSource ? "Читаем анонс…" : "Готовим материал…"}
            </p>}
            {preparationFailure?.key === planKey(selected.plan) && <p role="status" className="text-sm text-red-800">{preparationFailure.message}</p>}
            {notice && <p role="status" className="text-sm">{notice}</p>}
          </header>
        </>}
        {!cardClosed && result && <article className="space-y-4">
          <section id="studio-source" className={block}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h4 className="text-lg font-bold">Источник</h4>
              <button type="button" className={control} disabled={locked} onClick={() => void rereadSource()}>Перечитать источник</button>
            </div>
            {result.research && !result.research.excerpt && <p className="text-sm text-neutral-600">В черновике пока нет деталей программы.</p>}
      {result?.evidence?.reviewMode === "source_quote" && <p role="status" className="text-sm">
        Kie не завершил проверку. В черновике использована цитата из источника.
      </p>}
      {result?.evidence?.story && <details className="text-sm">
        <summary>Исследовательский бриф</summary>
        <dl className="my-2 space-y-2">
          {(Object.keys(storyLabels) as (keyof StoryEvidence)[]).map(role => {
            const quote = result?.evidence?.story?.[role];
            return quote && <div key={role}><dt className="font-semibold">{storyLabels[role]}</dt><dd>{quote}</dd></div>;
          })}
        </dl>
        {/^https?:\/\//.test(result?.evidence.url) && <a className="underline" href={result?.evidence.url}
          target="_blank" rel="noreferrer">Открыть первоисточник</a>}
      </details>}
      {result?.research?.page_sections?.captured_text && <details className="text-sm">
        <summary>Текст страницы до обработки ИИ</summary>
        <pre className="max-h-72 overflow-auto whitespace-pre-wrap rounded bg-neutral-100 p-2">
          {result?.research.page_sections.captured_text}
        </pre>
      </details>}
      {result?.research?.page_sections?.page_text && <details className="text-sm">
        <summary>Содержимое карточки источника</summary>
        {([["credits", "Творческая группа"], ["cast", "Действующие лица и исполнители"]] as const).map(([key, label]) =>
          !!result?.research?.page_sections?.[key]?.length && <section key={key} className="my-2">
            <h4 className="font-semibold">{label}</h4>
            <ul>{result?.research.page_sections[key]!.map(item => <li key={item}>{item}</li>)}</ul>
          </section>)}
        <pre className="max-h-72 overflow-auto whitespace-pre-wrap rounded bg-neutral-100 p-2">{result?.research.page_sections.page_text}</pre>
      </details>}
      {result?.research && <details className="text-sm">
        <summary>{{
          live: "Факты со страницы события",
          snapshot: "Факты из сохранённого анонса",
          catalog: "Данные из афиши",
          expanded: "Факты с дополнительной страницы организатора",
        }[result?.research.status]}</summary>
        {result?.research.excerpt && <blockquote className="my-2 border-l-2 pl-3">{result?.research.excerpt}</blockquote>}
        <p className="my-2">{result?.research.angle}</p>
        {/^https?:\/\//.test(result?.research.source_url) && <a className="underline" href={result?.research.source_url}
          target="_blank" rel="noreferrer">Открыть источник</a>}
      </details>}
      {!result?.research && result?.evidence?.excerpt && <details className="text-sm">
        <summary>Фрагмент первоисточника</summary>
        <blockquote className="my-2 border-l-2 pl-3">{result?.evidence.excerpt}</blockquote>
      </details>}
          </section>
          <section id="studio-text" className={block}>
            <h4 className="text-lg font-bold">Текст</h4>
            <TextFormatSelect value={textFormat} onChange={chooseTextFormat} disabled={locked}/>
            <button type="button" className={button} disabled={locked} onClick={() => void retry("text")}>Написать анонс</button>
            <button type="button" className="underline disabled:opacity-50" disabled={locked || !result.research}
              onClick={() => void retry("text", true)}>Использовать бриф</button>
            <label className="block text-sm">Модель для нового текста
              <select className={control + " mt-1 block max-w-full"} value={textModel.id} disabled={busy || !!retrying}
                onChange={event => {
                  const model = modelOptions.find(option => option.id === event.target.value);
                  if (model?.kind === "text") setTextModel(model);
                }}>
                {modelOptions.filter(option => option.kind === "text").map(option =>
                  <option key={option.id} value={option.id}>{option.label}</option>)}
              </select>
            </label>
            {result.model && <p className="text-sm text-neutral-600">Последняя попытка · {result.model.label}</p>}
            {result.text === undefined && !result.textError && <p className="text-sm text-neutral-600">Текст не выбран для этого материала.</p>}
      {result.textError && <div className="space-y-1">
          <p role="status" className="text-red-800">Текст: {result.textError}</p>


      </div>}
      {result.text !== undefined && <>
        <label className="block">Текст поста
          <textarea rows={14} className="mt-1 block w-full rounded-lg border p-2" value={result.text} disabled={busy}
            onChange={event => {
              const text = event.target.value;
              setWorkspace(previous => previous.result ? { ...previous, result: { ...previous.result, text } } : previous);
            }}/>
        </label>
        <p className={"text-sm " + (length > crosspostLimit ? "text-red-800" : "text-neutral-600")}>
          {length} / {crosspostLimit} знаков · {textFormats[result.textFormat ?? "universal"].label}
        </p>
        {length > crosspostLimit && <p className="text-sm text-red-800">
          Сократи на {length - crosspostLimit} знаков или заново собери текст из брифа.
        </p>}
        <button className="underline disabled:opacity-50" disabled={busy || !result.text.trim()}
          onClick={() => void copy()}>Скопировать пост</button>

      </>}
          </section>
          <section id="studio-media" className={block}>
            <h4 className="text-lg font-bold">{result.mediaModel?.kind === "video" ? "Видео" : result.mediaModel?.kind === "image" ? "Постер" : "Медиа"}</h4>
            {result.mediaModel && <p className="text-sm text-neutral-600">{result.mediaModel.label}</p>}
            {result.mediaModel?.kind === "video" && <details open={!!result.mediaError || result.failed || !!result.preparedReel}>
              <summary className="cursor-pointer font-semibold">Промпты запроса Kling</summary>
              <ol className="mt-2 space-y-2">
                {(result.preparedReel?.shot_prompts ?? result.shotPrompts ?? result.reel?.shot_prompts)?.map((prompt, index) => <li key={index}>
                  <span className="text-sm font-semibold">Сцена {index + 1} · {Array.from(prompt).length} знаков</span>
                  <pre className="whitespace-pre-wrap break-words rounded bg-neutral-100 p-2 text-sm">{prompt}</pre>
                </li>)}
              </ol>
              {result.preparedReel && <p className="text-sm">Новые промпты подготовлены. Видео по ним ещё не запущено.</p>}
              <div className="mt-2 flex flex-wrap gap-3">
                <button type="button" className="underline disabled:opacity-50" disabled={locked || pending}
                  onClick={() => void retry("prompts")}>{retrying === "prompts" ? "Переписываем…" : "Переписать промпты сцен"}</button>
                {result.preparedReel && <button type="button" className={button} disabled={locked || pending}
                  onClick={() => void retry("media")}>Создать видео по этим промптам</button>}
              </div>
            </details>}
            {result.mediaModel?.kind === "video" && <label className="flex gap-2 text-sm"><input type="checkbox" checked={chainScenes} onChange={event => setChainScenes(event.target.checked)}/> Продолжать с последнего кадра · 3 задачи Kling</label>}
            {pending && <p role="status" className="text-sm">{delayed ? "Kie обрабатывает файл больше 5 минут. Можно работать с другими черновиками." : result.taskId?.startsWith("chain-") ? `Kling готовит сцену ${chainProgress?.taskId === result.taskId ? chainProgress?.scene : 1} из 3…` : "Kie готовит файл…"}</p>}
            {!result.mediaModel && !result.taskId && !result.url && <p className="text-sm text-neutral-600">Медиа не выбрано для этого материала.</p>}
      {pending && result.taskId && <button className="underline"
        onClick={() => void stopMediaWaiting(result.taskId!)}>Прекратить ожидание</button>}
      {result.stopped && <p role="status">Ожидание остановлено в редакторе. Kie может продолжить обработку.</p>}
      {(result.mediaError || result.failed || result.stopped) && <div className="space-y-1">
        {!result.stopped && <p role="status" className="text-red-800">Медиа: {result.mediaError ?? "Kie не смог создать файл."}</p>}
        <button className="underline disabled:opacity-50" disabled={busy || !!retrying || pending}
          onClick={() => void retry("media")}>{retrying === "media" ? "Повторяем медиа…" : "Повторить только медиа"}</button>
      </div>}
      {result.url && ((result.mediaModel ?? result.model)?.kind === "video" ? result.reel && result.taskId
        ? <ReelComposer key={result.taskId} taskId={result.taskId} plan={result.plan} original={result.url} script={result.reel} captions={result.reelCaptions} onCaption={onReelCaption} onMedia={onPublicationMedia} style={style}/>
        : <>
        <video className="max-h-96" controls src={result.url}/>
        <a className="underline" href={result.url} target="_blank" rel="noreferrer">Открыть видео</a>
      </> : result.taskId ? <EventPoster key={result.taskId} taskId={result.taskId} plan={result.plan} original={result.url} onMedia={onPublicationMedia}/>
        : <img className="max-h-96 max-w-full rounded-lg" alt="Иллюстрация события" src={result.url}/>)}
      {result.url && result.mediaModel && !result.mediaError && <button
        className="underline disabled:opacity-50" disabled={busy || !!retrying || pending}
        onClick={() => void retry("media")}>
        {retrying === "media" ? "Готовим медиа…" : result.mediaModel.kind === "video" ? "Перегенерировать видео" : "Перегенерировать постер"}
      </button>}
          </section>
          <section id="studio-publish" className={block}>
            <h4 className="text-lg font-bold">Публикация</h4>
      <PostMyPostPanel key={planKey(result.plan)} title={result.plan.title} text={result.text ?? ""} startsAt={result.plan.at} offerId={result.plan.id}
        expectsMedia={!!result.mediaModel || !!result.taskId}
        generated={publicationMedia && publicationMedia.taskId === result.taskId ? publicationMedia.blob : undefined}/>
          </section>
        </article>}
      </div>
    </div>
  </section>;
}
