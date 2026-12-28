"use server";

import { catalogBackend } from "../lib/server-catalog";

export async function sendFreeFeedback(form: FormData, id: string) {
  const kind = form.get("kind");
  const venue = form.get("venue");
  const message = form.get("message");
  if ((kind !== "free_place" && kind !== "free_search") ||
      (kind === "free_place" && (typeof venue !== "string" || !venue.trim() || venue.length > 160)) ||
      typeof message !== "string" || message.length > 800 || (kind === "free_search" && !message.trim())) {
    return "Заполните обязательные поля.";
  }
  try {
    const response = await fetch(`${catalogBackend}/feedback`, {
      method: "POST", cache: "no-store", signal: AbortSignal.timeout(5000),
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id, kind, venue: kind === "free_place" ? venue : null, message }),
    });
    if (response.ok) return null;
    if (response.status === 429) return "Слишком много сообщений. Попробуйте через минуту.";
  } catch {
    // The form keeps the draft and its submission ID for retry.
  }
  return "Не удалось отправить сообщение. Попробуйте ещё раз.";
}
