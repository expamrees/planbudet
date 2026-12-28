"use client";
import { useEffect, useState } from "react";
import { ThreadsTomorrow } from "../../components/threads-tomorrow";
import { AnalyticsDashboard } from "../../components/analytics-dashboard";
import { FeedbackInbox, SourceMonitorPanel } from "../../components/editor-inbox";
type Pipeline = { source_reviews: {slug:string;enabled:boolean;expires_at:string|null;access_status:string}[]; collection_issues: {source_slug:string;status:string;code:string;occurred_at:string}[]; counts: Record<string,number>; enabled_sources: number; eligible_sources: number; jobs: {id:string;state:string;attempts:number;last_error:string|null}[] };
type Entry = { queue_state: "blocked"|"ready"|"rejected"; candidate_id: string; proposal: { title: string; sessions: { original_schedule: string | null }[] }; passed: boolean; issues: { code: string; field_path: string }[]; evidence: { field_path: string; excerpt: string; source_url: string; locator: string }[]; decisions: { decision: string; reason: string; reviewer: string }[] };
const policyLabels: Record<string,string> = {
  advertising_excluded_brand: "Исключено: реклама сервиса из списка исключений",
  advertising_app_promotion: "Исключено: предложение установить приложение",
  advertising_review_required: "Нужна проверка: реклама или партнёрское упоминание",
};
export default function Editor() {
  const [token, setToken] = useState(""); const [entries, setEntries] = useState<Entry[]>([]);
  const [pipeline, setPipeline] = useState<Pipeline|null>(null);
  const [tab, setTab] = useState<"moderation"|"analytics"|"feedback"|"monitor"|"content">("moderation");
  const [signedIn, setSignedIn] = useState(false); const [message, setMessage] = useState(""); const [busy, setBusy] = useState(false);
  const [checkingLocal, setCheckingLocal] = useState(true);
  const [localSession, setLocalSession] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    async function check() {
      try {
        const response = await fetch("/api/editor/me", { cache: "no-store", signal: controller.signal });
        if (!response.ok || !(await response.json()).local_session || controller.signal.aborted) return;
        setLocalSession(true);
        setSignedIn(true);
        const [queue, status] = await Promise.all(["candidates", "pipeline"].map(async path => {
          const result = await fetch(`/api/editor/${path}`, { cache: "no-store", signal: controller.signal });
          if (!result.ok) throw new Error("Не удалось загрузить очередь редактора.");
          return result.json();
        }));
        if (!controller.signal.aborted) {
          setEntries(queue);
          setPipeline(status);
        }
      } catch (error) {
        if (!controller.signal.aborted) setMessage(error instanceof Error ? error.message : "Ошибка редактора");
      } finally {
        if (!controller.signal.aborted) setCheckingLocal(false);
      }
    }
    void check();
    return () => controller.abort();
  }, []);
  async function request(path: string, body?: object) {
    const response = await fetch(`/api/editor/${path}`, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : { cache: "no-store" });
    const data = await response.json(); if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Не удалось выполнить действие"); return data;
  }
  async function load() { const [data, status] = await Promise.all([request("candidates"),request("pipeline")]); setEntries(data); setPipeline(status); setSignedIn(true); }
  useEffect(() => { if (!signedIn || tab !== "moderation") return; const timer = setInterval(() => {
    if (["INPUT","TEXTAREA"].includes(document.activeElement?.tagName ?? "")) return;
    void load().catch(() => setMessage("Не удалось обновить очередь. Попробуйте обновить её вручную."));
  },30000); return () => clearInterval(timer); },[signedIn,tab]);
  async function act(action: () => Promise<void>) { setBusy(true); setMessage(""); try { await action(); } catch (e) { setMessage(e instanceof Error ? e.message : "Ошибка"); } finally { setBusy(false); } }
  return <main className={`mx-auto space-y-6 px-3 py-6 sm:px-5 sm:py-10 ${tab === "content" ? "max-w-7xl" : "max-w-4xl"}`}>
    <h1 className="text-3xl font-semibold">Админка</h1>
    {message && <p role="alert" className="rounded border border-red-300 bg-red-50 p-3">{message}</p>}
    {checkingLocal && !signedIn ? <p role="status">Открываем редактор…</p> : !signedIn ? <form className="space-y-3 rounded-xl bg-white p-6" onSubmit={e => { e.preventDefault(); void act(async () => { await request("login", { token }); setToken(""); await load(); }); }}>
      <label className="block">Ключ редактора<input type="password" required autoComplete="current-password" value={token} onChange={e => setToken(e.target.value)} className="mt-2 block w-full rounded border p-3" /></label>
      <button disabled={busy} className="rounded bg-[#363876] px-5 py-3 text-white">Войти</button>
      <button type="button" disabled={busy} className="ml-4 underline" onClick={() => void act(load)}>Продолжить сессию</button>
    </form> : <>
      <div className="flex flex-wrap gap-5">
        <button type="button" aria-pressed={tab==="moderation"} onClick={() => setTab("moderation")} className={tab==="moderation"?"font-bold":"underline"}>Модерация</button>
        <button type="button" aria-pressed={tab==="analytics"} onClick={() => setTab("analytics")} className={tab==="analytics"?"font-bold":"underline"}>Аналитика</button>
        <button type="button" aria-pressed={tab==="feedback"} onClick={() => setTab("feedback")} className={tab==="feedback"?"font-bold":"underline"}>Обратная связь</button>
        <button type="button" aria-pressed={tab==="monitor"} onClick={() => setTab("monitor")} className={tab==="monitor"?"font-bold":"underline"}>Монитор площадок</button>
        <button type="button" aria-pressed={tab==="content"} onClick={() => setTab("content")} className={tab==="content"?"font-bold":"underline"}>Контент</button>
        {!localSession && <button disabled={busy} onClick={() => void act(async () => { await request("logout", {}); setEntries([]); setPipeline(null); setTab("moderation"); setSignedIn(false); })} className="ml-auto underline">Выйти</button>}
      </div>
      {tab==="content" ? <ThreadsTomorrow/> : tab==="analytics"? <AnalyticsDashboard/> : tab==="feedback" ? <FeedbackInbox/> : tab==="monitor" ? <SourceMonitorPanel/> : <>
      <p>Здесь афиши с подозрением на рекламу. Остальные анонсы площадок публикуются автоматически.</p>
      <button disabled={busy} onClick={() => void act(load)} className="underline">Обновить очередь</button>
      {pipeline && <section className="space-y-3 rounded-xl border bg-white p-5" aria-label="Состояние конвейера">
        <h2 className="text-xl font-semibold">Сбор и обработка</h2>
        <p>Источников с действующим допуском: {pipeline.eligible_sources} из {pipeline.enabled_sources} включённых.</p>
        <p>Ожидают: {pipeline.counts.pending ?? 0} · В обработке: {pipeline.counts.queued ?? 0} · Завершено заданий: {pipeline.counts.done ?? 0} · Ошибки: {pipeline.counts.failed ?? 0}</p>
        {pipeline.eligible_sources === 0 && <p className="text-amber-800">Для нового сбора требуется проверка допуска источников. Уже сохранённые данные продолжают обрабатываться.</p>}
        <details><summary className="cursor-pointer">Допуски источников</summary>{pipeline.source_reviews.map(source => <p key={source.slug} className="mt-2 text-sm">{source.slug}: {source.enabled ? "сбор включён" : "сбор выключен"} · допуск {source.expires_at ? `до ${new Date(source.expires_at).toLocaleString("ru-RU",{timeZone:"Europe/Moscow"})} (Москва)` : source.access_status === "reviewed" ? "до отключения оператором" : "не оформлен"}</p>)}<p className="mt-2 text-sm text-neutral-500">Сбор раз в сутки в 04:00 по Москве. Бессрочный допуск действует до отключения оператором; robots проверяется при каждом сборе.</p></details>
        {pipeline.collection_issues.length > 0 && <details><summary>Последние остановки и ошибки сбора</summary>{pipeline.collection_issues.map((issue,i) => <p key={i} className="mt-2 text-sm">{issue.source_slug}: {issue.code} · {new Date(issue.occurred_at).toLocaleString("ru-RU",{timeZone:"Europe/Moscow"})}</p>)}</details>}
        <p className="text-sm text-neutral-500">Очередь обновляется каждые 30 секунд; во время ввода текста обновление приостановлено.</p>
        {pipeline.jobs.filter(job => job.state === "failed").map(job => <div key={job.id} className="rounded border border-red-200 p-3"><p>Обработка остановлена: {job.last_error}. Попыток: {job.attempts}.</p><button className="underline" disabled={busy} onClick={() => void act(async () => { await request(`pipeline/${job.id}/retry`,{reason:"Повторный запуск из панели модерации"}); await load(); })}>Повторить обработку</button></div>)}
      </section>}
      {entries.length === 0 && <p>Подозрительных рекламных афиш нет. Остальные публикуются автоматически.</p>}
      {entries.map(entry => <article key={entry.candidate_id} className="space-y-4 rounded-xl border bg-white p-5">
        <h2 className="text-xl font-semibold">{entry.proposal.title}</h2>
        <p>{entry.proposal.sessions.map(s => s.original_schedule ?? "Расписание отсутствует").join("; ")}</p>
        <p>{entry.queue_state === "rejected" ? "Отклонён редактором" : entry.passed ? "Готов к редакторскому решению" : "Проверка возможной рекламы"}</p>
        <ul className="list-disc pl-5">{entry.issues.filter(issue => issue.code.startsWith("advertising_")).map((issue, i) => <li key={i}>{policyLabels[issue.code] ?? issue.code} · {issue.field_path}</li>)}</ul>
        <details><summary className="cursor-pointer">Доказательства ({entry.evidence.length})</summary>{entry.evidence.map((fact, i) => <blockquote key={i} className="my-3 border-l-2 pl-3"><p>{fact.excerpt}</p><a className="underline" href={fact.source_url} target="_blank" rel="noreferrer">Первоисточник</a><p className="break-all text-xs text-neutral-500">{fact.field_path} · {fact.locator}</p></blockquote>)}</details>
        <details><summary>История решений ({entry.decisions.length})</summary>{entry.decisions.map((d, i) => <p key={i}>{d.reviewer}: {d.decision} — {d.reason}</p>)}</details>
        <button disabled={busy} className="rounded bg-[#363876] px-5 py-3 text-white" onClick={() => void act(async () => { await request(`candidates/${entry.candidate_id}/publish`, {reason:"Редактор проверил упоминания брендов и разрешил публикацию"}); await load(); })}>Опубликовать после проверки</button>
        <button disabled={busy} className="underline" onClick={() => void act(async () => { await request(`candidates/${entry.candidate_id}/recheck`, {}); await load(); })}>Проверить повторно</button>
        <form className="flex flex-col gap-2 sm:flex-row" onSubmit={e => { e.preventDefault(); const form = e.currentTarget; const reason = String(new FormData(form).get("reason") ?? ""); void act(async () => { await request(`candidates/${entry.candidate_id}/reject`, { reason }); form.reset(); await load(); }); }}>
          <input aria-label="Причина отклонения" name="reason" required minLength={3} maxLength={2000} placeholder="Причина отклонения" className="min-w-0 flex-1 rounded border p-3" /><button disabled={busy} className="rounded border border-red-700 px-4 py-2 text-red-800">Отклонить</button>
        </form>
      </article>)}
      </>}
    </>}
  </main>;
}
