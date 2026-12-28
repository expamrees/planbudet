"use client";

import { useId, useRef, useState } from "react";
import { sendFreeFeedback } from "../app/feedback-action";

type FeedbackKind = "free_place" | "free_search";

export function FreeEventFeedback() {
  const id = useId();
  const submission = useRef<string | null>(null);
  const [kind, setKind] = useState<FeedbackKind>();
  const [pending, setPending] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState("");

  function choose(next: FeedbackKind) {
    setKind(kind === next ? undefined : next);
    setSent(false);
    setError("");
    submission.current = null;
  }

  return <aside className="g-free-feedback" aria-labelledby={id}>
    <h3 id={id}>Знаете, куда сходить бесплатно?</h3>
    <p>В этой подборке только события с подтверждённым бесплатным входом. Возможно, мы ещё нашли не все площадки. Подскажите, где искать.</p>
    <div className="g-free-feedback-actions">
      <button type="button" disabled={pending} aria-expanded={kind === "free_place"} onClick={() => choose("free_place")}>Предложить площадку</button>
      <button type="button" disabled={pending} aria-expanded={kind === "free_search"} onClick={() => choose("free_search")}>Оставить отзыв</button>
    </div>
    {sent && <p role="status">Спасибо! Сообщение отправлено редакции.</p>}
    {kind && <form key={kind} onSubmit={async event => {
      event.preventDefault();
      if (pending) return;
      const data = new FormData(event.currentTarget);
      submission.current ??= crypto.randomUUID();
      setPending(true);
      setError("");
      try {
        const failure = await sendFreeFeedback(data, submission.current);
        if (failure) setError(failure);
        else { setSent(true); setKind(undefined); submission.current = null; }
      } catch {
        setError("Не удалось отправить сообщение. Попробуйте ещё раз.");
      } finally {
        setPending(false);
      }
    }}>
      <input type="hidden" name="kind" value={kind} />
      {kind === "free_place" && <label>Название площадки или организатора
        <input name="venue" maxLength={160} required disabled={pending} />
      </label>}
      <label>{kind === "free_place" ? "Ссылка на афишу или подробности" : "Чего не хватило в подборке?"}
        <textarea name="message" maxLength={800} rows={3} required={kind === "free_search"} disabled={pending} />
      </label>
      {error && <p role="alert">{error}</p>}
      <button type="submit" disabled={pending}>{pending ? "Отправляем…" : "Отправить редакции"}</button>
    </form>}
  </aside>;
}
