import { moscowToday } from "./discovery";

export type Offer = {
  id: string; title: string; venue: string; source_url: string; categories: string[];
  adult_only?: boolean;
  proposal: { sessions: { starts_on: string | null; starts_at?: string | null; address?: string | null }[] };
};
export type Rule = { name: string; days: number; after: string; categories: string; count: number; hook: string; version: number };
export type Plan = { id: string; title: string; venue: string; address?: string | null; at: string; source: string; note: string; category?: string; photo?: string };
export const initialRule: Rule = {
  name: "После работы", days: 1, after: "18:30", categories: "", count: 2,
  hook: "Два плана на вечер в Петербурге", version: 1,
};
const timeFormat = new Intl.DateTimeFormat("ru-RU", { timeZone: "Europe/Moscow", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const dateFormat = new Intl.DateTimeFormat("ru-RU", { timeZone: "Europe/Moscow", day: "numeric", month: "long" });
export function issueDay(days: number, now = new Date()) {
  const date = new Date(moscowToday(now) + "T00:00:00Z");
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}
export function planTime(at: string) {
  const date = new Date(at);
  return dateFormat.format(date) + " · " + timeFormat.format(date);
}
export function candidates(offers: Offer[], day: string, rule: Rule, now = new Date()) {
  const categories = rule.categories.split(",").map(x => x.trim()).filter(Boolean);
  return offers.flatMap(offer => {
    if (offer.adult_only || (categories.length && !offer.categories.some(c => categories.includes(c)))) return [];
    const sessions = offer.proposal.sessions.filter(session => {
      const at = session.starts_at;
      if (!at || !/(?:Z|[+-]\d{2}:\d{2})$/i.test(at) || !(Date.parse(at) > now.getTime())) return false;
      const date = new Date(at);
      return session.starts_on === day && moscowToday(date) === day && timeFormat.format(date) >= rule.after;
    }).sort((a, b) => Date.parse(a.starts_at!) - Date.parse(b.starts_at!));
    return sessions.map(session => ({
      id: offer.id, title: offer.title, venue: offer.venue, address: session.address,
      at: session.starts_at!, source: offer.source_url, note: "", category: offer.categories.find(category => category !== "children"),
    }));
  }).sort((a, b) => Date.parse(a.at) - Date.parse(b.at) || a.title.localeCompare(b.title, "ru"));
}
export function choose(pool: Plan[], count: number) {
  const selected: Plan[] = [];
  for (const plan of pool) {
    if (selected.length >= count) break;
    if (selected.some(p => p.id === plan.id || p.venue === plan.venue || p.title === plan.title)) continue;
    selected.push(plan);
  }
  return selected;
}
export function sameFacts(a: Plan, b: Plan) {
  return a.id === b.id && a.at === b.at && a.title === b.title &&
    a.venue === b.venue && a.address === b.address && a.source === b.source;
}

const threadsAngles: Record<string, string> = {
  exhibition: "У меня к выставкам простой вопрос: есть ли там на что смотреть дольше минуты? По теме этой я бы дал себе время.",
  music: "Я бы на один вечер поменял наушники на живую музыку. Вот куда посмотрел бы в первую очередь.",
  theatre: "Предлагаю поменяться ролями с телефоном: пусть он полежит в кармане, а мы посмотрим, что происходит на сцене.",
  tour: "Люблю планы, после которых привычное место в городе хочется рассмотреть ещё раз. Вот что присмотрел на завтра.",
  cinema: "Если опять полчаса выбирать, что смотреть, я бы вообще вышел из дома и пошёл на показ.",
  lecture: "Вот за что люблю городские лекции: приходишь с одним вопросом, а уходишь с тремя новыми. Тема здесь уже цепляет.",
  workshop: "Я бы пошёл ради самого процесса. Обычно смотришь, что получилось у других, а здесь можно попробовать самому.",
  humor: "Если хочется, чтобы сегодня шутил кто-то другой, у меня есть кандидат на завтра.",
  quiz: "Люблю формат, где бесполезный факт из головы внезапно становится вашим главным активом.",
};
const openings = [
  "Тречане, я полез в афишу за планом на завтра и зацепился за это название.",
  "Питер, я сейчас попробую переманить вас из дома одним названием.",
  "Тречане, если завтра рука опять потянется открыть ленту, у меня есть встречное предложение.",
];
export function threadsPost(plan: Plan, position: number) {
  const facts = [`«${plan.title}»`, `${planTime(plan.at)} · ${plan.venue}`].join("\n");
  const opening = openings[position % openings.length];
  const angle = threadsAngles[plan.category ?? ""] ?? "Я бы сохранил этот вариант на тот случай, когда хочется выбраться из дома и попробовать что-то непривычное.";
  const full = [opening, facts, angle].join("\n\n");
  return Array.from(full).length <= 500 ? full : [opening, facts].join("\n\n");
}
