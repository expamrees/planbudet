"use client";

import { useEffect, useRef, useState, type ComponentPropsWithoutRef } from "react";
import { usePathname } from "next/navigation";
import { analyticsDisabled, attribution, setAnalyticsDisabled, track } from "../lib/analytics-client";
import { taggedOrganizerUrl, type LinkPlacement } from "../lib/utm";

export function AnalyticsPage() {
  const path = usePathname();
  const lastPath = useRef<string>(null);
  useEffect(() => {
    if (document.querySelector(".cities")) return;
    if (lastPath.current === path) return;
    lastPath.current = path;
    const area = path === "/" ? "home" : path === "/ploshchadki" ? "venues"
      : path.startsWith("/ploshchadki/") ? "venue_page"
      : path === "/afisha" || path.startsWith("/afisha/") ? "collection" : null;
    if (area && /^\/(?:$|(?:afisha|ploshchadki)(?:\/[a-z0-9-]+)?$)/.test(path)) track({ kind: "view", page: path, ...attribution() }, area);
  }, [path]);
  return null;
}

export function OrganizerLink({ href, placement, offerId, venue, ...props }: Omit<ComponentPropsWithoutRef<"a">, "href" | "onClick" | "onAuxClick"> & {
  href: string; placement: LinkPlacement; offerId?: string; venue?: string;
}) {
  function record() {
    if (offerId) track({ kind: "outbound", offer_id: offerId }, placement);
    else if (venue) track({ kind: "venue_outbound", venue }, placement);
  }
  return <a {...props} href={taggedOrganizerUrl(href, placement, offerId)}
    onClick={record} onAuxClick={event => { if (event.button === 1) record(); }} />;
}

export function AnalyticsOptOut() {
  const [disabled, setDisabled] = useState(false);
  useEffect(() => setDisabled(analyticsDisabled()), []);
  return <label className="mt-3 flex items-center gap-2">
    <input type="checkbox" checked={disabled} onChange={event => {
      setAnalyticsDisabled(event.target.checked);
      setDisabled(analyticsDisabled());
    }} />
    Не учитывать мои действия в статистике
  </label>;
}
