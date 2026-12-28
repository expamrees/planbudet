export const categories = [
 ["all","Все события"],["children","Для детей"],["workshop","Мастер-классы"],["gastronomy","Гастрономия"],["business","Развитие бизнеса"],
 ["quiz","Квизы"],["lecture","Лекции"],["exhibition","Выставки"],["cinema","Кино"],
 ["music","Музыка"],["dance","Танцы"],["humor","Юмор"],["theatre","Спектакли"],["tour","Экскурсии"],
 ["sport","Спорт"],["boardgames","Настольные игры"],["show","Цирк и шоу"],
 ["meeting","Встречи"],["festival","Фестивали"],
] as const;
const months = ["января","февраля","марта","апреля","мая","июня","июля","августа","сентября","октября","ноября","декабря"];
export function cardSchedule(value: string | null): string {
 if (!value) return "";
 const slash=value.match(/^(\d{1,2}\s+[а-яё]+(?:\s+20\d{2})?)\s*\/\s*(\d{1,2}:\d{2})$/i);
 if(slash) value=`${slash[1]}, ${slash[2]}`;
 const hall=value.match(/^(\d{1,2}\s+[а-яё]+\s+20\d{2})\s*[—–-]\s*(\d{1,2})\s*:\s*(\d{2}),\s*(?:большой зал|малый зал|два зала)$/i);
 if(hall) value=`${hall[1]}, ${hall[2]}:${hall[3]}`;
 // Display only the schedule from reviewed prose/badges; keep the full quote in evidence.
 const night=value.match(/^В ночь с (\d{1,2}) на (\d{1,2}) ([а-яё]+) (20\d{2}) года, с (\d{1,2}:\d{2}) до (\d{1,2}:\d{2})/i);
 if(night) value=`${night[1]} ${night[3]}, ${night[5]} — ${night[2]} ${night[3]}, ${night[6]}`;
 const badge=value.match(/^(\d{1,2})\s+([а-яё]+)\s*\/\s*20\d{2}\s+(?:СПБ|Санкт-Петербург)\s*•\s*[^•]+\s*•\s*(\d{1,2}:\d{2})\s+(?:\d+ ТАНЦПОЛА?\s*•\s*\d+\+|FORMAT \d+°)$/i);
 if(badge) value=`${badge[1]} ${badge[2].toLowerCase()}, ${badge[3]}`;
 const shared=value.match(/^С (\d{1,2}) по (\d{1,2}) ([а-яё]+) 20\d{2} года(?=\s|$)/i);
 if(shared) value=`${shared[1]}–${shared[2]} ${shared[3]}`;
 return value.replace(/\s*Публичная программа\s*$/i, "").replace(/\b(\d{2})\.(\d{2})\.(20\d{2})\b/g, (_,day,month)=>`${Number(day)} ${months[Number(month)-1] ?? month}`)
  .replace(/\b20\d{2}(?:\s*г(?:ода|\.)?)?(?![\d:])/g, "")
  .replace(/\s+([,;])/g,"$1").replace(/\s+/g," ").trim();
}
export function categoryLabel(code: string): string {
 return categories.find(([id])=>id===code)?.[1] ?? "";
}

const eventCountFormat = new Intl.NumberFormat("ru-RU");
const eventCountPlural = new Intl.PluralRules("ru-RU");

export function eventCountLabel(count: number): string {
 const plural = eventCountPlural.select(count);
 const noun = plural === "one" ? "повод" : plural === "few" ? "повода" : "поводов";
 return `${eventCountFormat.format(count)} ${noun}`;
}
