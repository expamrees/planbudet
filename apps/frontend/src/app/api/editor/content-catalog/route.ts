import { NextRequest, NextResponse } from "next/server";
import { GET as editor } from "../[...path]/route";
import { visibleOffers } from "../../../../lib/age-preference";
import { petersburgUrl } from "../../../../lib/site";

export async function GET(request: NextRequest) {
  const auth = await editor(request, { params: Promise.resolve({ path: ["me"] }) });
  if (!auth.ok) return auth;
  if (request.nextUrl.searchParams.get("view") === "count") {
    try {
      const response = await fetch(new URL("/api/events?when=all&view=home", petersburgUrl), {
        cache: "no-store", signal: AbortSignal.timeout(12000),
      });
      if (!response.ok) throw new Error("Public catalog unavailable");
      const { count } = await response.json();
      if (typeof count !== "number" || !Number.isSafeInteger(count) || count < 0) {
        throw new Error("Invalid catalog count");
      }
      return NextResponse.json({ count }, { headers: { "Cache-Control": "no-store" } });
    } catch {
      return NextResponse.json({ detail: "Счётчик публичной афиши временно недоступен" }, { status: 503 });
    }
  }
  const day = request.nextUrl.searchParams.get("day");
  if (!day || !/^\d{4}-\d{2}-\d{2}$/.test(day)) return NextResponse.json({ detail: "Укажите дату" }, { status: 400 });
  const query = new URLSearchParams({ when: "date", on: day });
  try {
    const response = await fetch(new URL("/api/events?" + query, petersburgUrl), {
      cache: "no-store", signal: AbortSignal.timeout(20000),
    });
    const body = await response.json();
    if (!response.ok || !Array.isArray(body)) throw new Error("Unexpected catalog response");
    return NextResponse.json(visibleOffers(body), { headers: { "Cache-Control": "no-store" } });
  } catch {
    return NextResponse.json({ detail: "Каталог временно недоступен" }, { status: 503 });
  }
}
