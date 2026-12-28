import { petersburgUrl } from "./site";
import { moscowToday } from "./discovery";

const eventDate = new Intl.DateTimeFormat("ru-RU", {
  timeZone: "Europe/Moscow", day: "2-digit", month: "2-digit", year: "2-digit",
});

export function postCampaign(startsAt: string) {
  return eventDate.format(new Date(startsAt)).replace(/\D/g, "");
}

export function targetPostUrl(url: URL, startsAt: string, offerId: string) {
  url.searchParams.set("utm_campaign", postCampaign(startsAt));
  url.searchParams.set("on", moscowToday(new Date(startsAt)));
  url.searchParams.set("event", offerId);
  url.searchParams.set("at", new Date(startsAt).toISOString());
  url.hash = offerId;
}

export function updatePostCampaign(text: string, startsAt: string, offerId: string) {
  return text.replace(/https:\/\/[^\s<>]+/g, link => {
    try {
      const url = new URL(link);
      if (url.origin !== new URL(petersburgUrl).origin || !["/afisha", "/"].includes(url.pathname) ||
          url.searchParams.get("utm_medium") !== "social" || !url.searchParams.has("utm_campaign")) return link;
      targetPostUrl(url, startsAt, offerId);
      return url.href;
    } catch {
      return link;
    }
  });
}
