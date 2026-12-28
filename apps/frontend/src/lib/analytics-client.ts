import type { LinkPlacement } from "./utm";

const optOut = "planbudet-analytics-off";
let visitId: string | undefined;

export function analyticsDisabled() {
  try {
    const nav = navigator as Navigator & { globalPrivacyControl?: boolean };
    return nav.globalPrivacyControl === true || navigator.doNotTrack === "1" || localStorage.getItem(optOut) === "1";
  } catch { return true; }
}

export function setAnalyticsDisabled(disabled: boolean) {
  try {
    if (disabled) {
      localStorage.setItem(optOut, "1");
      sessionStorage.removeItem("planbudet-visit");
      sessionStorage.removeItem("planbudet-visit-campaign");
      visitId = undefined;
    } else localStorage.removeItem(optOut);
  } catch { /* analytics remains optional */ }
}

type Action =
  | { kind: "view"; page: string; source?: string; medium?: string; campaign?: string }
  | { kind: "outbound" | "favorite" | "unfavorite"; offer_id: string }
  | { kind: "venue_outbound" | "exclude_venue" | "restore_venue"; venue: string }
  | { kind: "category" | "day" | "time" | "admission" | "open_section"; detail: string }
  | { kind: "save_filters" | "reset_filters" | "search" };

export function track(action: Action, area: LinkPlacement) {
  if (analyticsDisabled()) return;
  try {
    if (action.kind === "view" && action.campaign) {
      const campaign = [action.source, action.medium, action.campaign].join("/");
      if (sessionStorage.getItem("planbudet-visit-campaign") !== campaign) {
        visitId = undefined;
        sessionStorage.removeItem("planbudet-visit");
        sessionStorage.setItem("planbudet-visit-campaign", campaign);
      }
    }
    if (!visitId) {
      visitId = sessionStorage.getItem("planbudet-visit") || crypto.randomUUID();
      sessionStorage.setItem("planbudet-visit", visitId);
    }
    const body = JSON.stringify({
      ...action, area, id: crypto.randomUUID(), visit_id: visitId,
      device: matchMedia("(max-width: 850px)").matches ? "mobile" : "desktop",
    });
    if (navigator.sendBeacon?.("/api/analytics", new Blob([body], { type: "application/json" }))) return;
    void fetch("/api/analytics", { method: "POST", headers: { "Content-Type": "application/json" }, body, keepalive: true })
      .catch(() => {});
  } catch { /* tracking never interrupts navigation */ }
}

export function attribution() {
  const query = new URLSearchParams(location.search);
  const token = (value: string | null) => {
    const text = value?.toLowerCase();
    return text && /^[a-z0-9][a-z0-9_.-]{0,59}$/.test(text) ? text : undefined;
  };
  let referrer: string | undefined;
  try {
    const url = new URL(document.referrer);
    if (url.host !== location.host) referrer = token(url.hostname);
  } catch { /* a direct visit has no referrer */ }
  return { source: token(query.get("utm_source")) ?? referrer, medium: token(query.get("utm_medium")), campaign: token(query.get("utm_campaign")) };
}
