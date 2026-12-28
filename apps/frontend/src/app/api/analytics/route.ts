import type { NextRequest } from "next/server";
import { catalogBackend } from "../../../lib/server-catalog";

export async function POST(request: NextRequest) {
  const origin = request.headers.get("origin");
  try {
    if (!origin || new URL(origin).host !== request.headers.get("host")) return new Response(null, { status: 403 });
  } catch { return new Response(null, { status: 403 }); }
  if (!request.headers.get("content-type")?.startsWith("application/json") || !request.body) {
    return new Response(null, { status: 415 });
  }
  const reader = request.body.getReader();
  try {
    const body = new Uint8Array(2048);
    let size = 0;
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      if (size + value.length > body.length) {
        await reader.cancel();
        return new Response(null, { status: 413 });
      }
      body.set(value, size);
      size += value.length;
    }
    const result = await fetch(`${catalogBackend}/analytics/actions`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: body.slice(0, size), signal: AbortSignal.timeout(4000), cache: "no-store",
    });
    return new Response(null, { status: result.status });
  } catch {
    return new Response(null, { status: 503 });
  } finally {
    reader.releaseLock();
  }
}
