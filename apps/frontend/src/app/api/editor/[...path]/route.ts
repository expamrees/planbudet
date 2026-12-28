import { randomUUID } from "node:crypto";
import { mkdir, readFile, rename, rm, writeFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { cookies } from "next/headers";
import { after, NextRequest, NextResponse } from "next/server";

const backend = process.env.API_INTERNAL_URL ?? "http://backend:8000";
function sameOrigin(req: NextRequest) {
  const origin = req.headers.get("origin");
  try { return !!origin && new URL(origin).host === req.headers.get("host"); }
  catch { return false; }
}
const videoLimit = 40 * 1024 * 1024;
const videoRoot = resolve(process.env.CONTENT_VIDEO_DIRECTORY || resolve(process.cwd(), "../../outputs/content-video"));
const videoHeaders = {
  "Content-Type": "video/mp4", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
};

async function diskVideo(path: string) {
  try {
    return new NextResponse(Uint8Array.from(await readFile(path)), { headers: videoHeaders });
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === "ENOENT") return null;
    throw error;
  }
}

async function saveVideo(path: string, bytes: Uint8Array) {
  const temporary = path + "." + randomUUID() + ".tmp";
  await mkdir(dirname(path), { recursive: true });
  try {
    await writeFile(temporary, bytes, { flag: "wx" });
    await rename(temporary, path);
  } finally {
    await rm(temporary, { force: true });
  }
}

async function readChunks(body: ReadableStream<Uint8Array>, limit: number) {
  const reader = body.getReader();
  const chunks: Uint8Array<ArrayBuffer>[] = [];
  let size = 0;
  while (true) {
    const { value, done } = await reader.read();
    if (done) return chunks;
    size += value.byteLength;
    if (size > limit) {
      await reader.cancel();
      return null;
    }
    chunks.push(Uint8Array.from(value));
  }
}

async function generatedFile(result: { state?: string; url?: string }, video: boolean, savePath?: string) {
  const url = result.url ? new URL(result.url) : null;
  if (result.state !== "success" || !url || url.origin !== "https://tempfile.aiquickdraw.com" ||
      url.username || url.password) {
    return NextResponse.json({ detail: "Иллюстрация недоступна" }, { status: 404 });
  }
  const image = await fetch(url, { cache: "no-store", redirect: "error", signal: AbortSignal.timeout(video ? 60000 : 15000) });
  const type = image.headers.get("content-type")?.split(";")[0];
  const limit = video ? videoLimit : 12 * 1024 * 1024;
  const accepted = video ? ["video/mp4"] : ["image/png", "image/jpeg", "image/webp"];
  if (!image.ok || !image.body || !type || !accepted.includes(type) ||
      Number(image.headers.get("content-length")) > limit) {
    await image.body?.cancel();
    return NextResponse.json({ detail: "Kie не вернул подходящий медиафайл" }, { status: 502 });
  }
  const chunks = await readChunks(image.body, limit);
  if (!chunks) return NextResponse.json({ detail: "Медиафайл слишком большой" }, { status: 502 });
  const file = new Blob(chunks, { type });
  if (savePath) await saveVideo(savePath, new Uint8Array(await file.arrayBuffer()));
  return new NextResponse(file, { headers: {
    "Content-Type": type, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
  } });
}
async function handler(req: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  const action = path.join("/");
  const analytics = action === "analytics" && req.method === "GET";
  if (req.method !== "GET" && !sameOrigin(req)) return NextResponse.json({ detail: "Запрос отклонён" }, { status: 403 });
  const jar = await cookies();
  if (action === "logout" && req.method === "POST") {
    jar.set("editor_session", "", { path: "/api/editor", maxAge: 0, httpOnly: true, sameSite: "strict" }); return NextResponse.json({ ok: true });
  }
  const localToken = process.env.NODE_ENV === "development" &&
    /^(?:127\.0\.0\.1|localhost):3102$/.test(req.headers.get("host") ?? "")
    ? process.env.EDITOR_LOCAL_PROXY_TOKEN : undefined;
  const login = action === "login" && req.method === "POST";
  let token = localToken || jar.get("editor_session")?.value;
  if (login) {
    try { const body = await req.json(); token = typeof body.token === "string" ? body.token : undefined; }
    catch { return NextResponse.json({ detail: "Некорректный запрос" }, { status: 400 }); }
  }
  if (!token || token.length > 512) return NextResponse.json({ detail: "Требуется вход" }, { status: 401 });
  const feedback = action === "feedback" && req.method === "GET";
  const monitor = action === "source-monitor" && req.method === "GET";
  const threadsCopy = action === "threads-copy" && req.method === "POST";
  const textPrompts = ["threads-copy/prompts", "content-media/prompts"].includes(action) && (req.method === "GET" || req.method === "POST");
  const research = action === "content-research" && req.method === "POST";
  const mediaFile = /^content-media\/[A-Za-z0-9_-]{1,160}\/(image|video)$/.test(action) && req.method === "GET";
  const archiveEnabled = Boolean(localToken || process.env.CONTENT_VIDEO_DIRECTORY);
  const storedVideo = archiveEnabled ? action.match(/^content-media\/([A-Za-z0-9_-]{1,160})\/edited\/([a-f0-9]{64})$/) : null;
  const originalVideo = archiveEnabled ? action.match(/^content-media\/([A-Za-z0-9_-]{1,160})\/video$/) : null;
  const mediaStatus = archiveEnabled && req.method === "GET" && req.nextUrl.searchParams.get("archive") === "video" ? action.match(/^content-media\/([A-Za-z0-9_-]{1,160})$/) : null;
  const startMedia = action === "content-media" && req.method === "POST";
  const stopMedia = /^content-media\/[A-Za-z0-9_-]{1,160}\/stop-waiting$/.test(action) && req.method === "POST";
  const media = mediaFile || startMedia || stopMedia ||
    (/^content-media\/[A-Za-z0-9_-]{1,160}$/.test(action) && req.method === "GET");
  const publish = action === "postmypost/publish" && req.method === "POST";
  const postmypost = publish || (action === "postmypost/destinations" && req.method === "GET");
  const auto = (action === "content-auto" && ["GET", "POST"].includes(req.method)) ||
    (action === "content-auto/video-style" && ["GET", "POST"].includes(req.method)) ||
    (action === "content-auto/prepare" && req.method === "POST") ||
    (action === "content-auto/restore-venue" && req.method === "POST") ||
    (/^content-auto\/slots\/[0-4](?:\/publish-now)?$/.test(action) && req.method === "POST");
  const weekPreview = /^editorial-week\/(?:preview-)?slots\/\d{4}-\d{2}-\d{2}\/[0-2]\/(image|video)$/.test(action) && req.method === "GET";
  const week = weekPreview || (action === "editorial-week" && ["GET", "POST"].includes(req.method)) ||
    (req.method === "POST" && (action === "editorial-week/prepare" || /^editorial-week\/slots\/\d{4}-\d{2}-\d{2}\/[0-2]$/.test(action)));
  const allowed = week || auto || storedVideo || postmypost || research || media || threadsCopy || textPrompts || analytics || feedback || monitor || action === "me" || action === "pipeline" || action === "candidates" || /^candidates\/[0-9a-f-]{36}\/(reject|recheck|publish)$/.test(action) || /^pipeline\/[0-9a-f-]{36}\/retry$/.test(action);
  if (!login && !allowed) return NextResponse.json({ detail: "Неизвестная операция" }, { status: 404 });
  try {
    if ((storedVideo || originalVideo || mediaStatus) && !localToken) {
      const session = await fetch(`${backend}/editor/me`, {
        cache: "no-store", signal: AbortSignal.timeout(10000), headers: { Authorization: `Bearer ${token}` },
      });
      if (!session.ok) return NextResponse.json({ detail: "Требуется вход в редактор" }, { status: session.status });
    }
    if (storedVideo) {
      const savedPath = resolve(videoRoot, storedVideo[1], "edited-" + storedVideo[2] + ".mp4");
      if (req.method === "GET") return await diskVideo(savedPath) ?? new NextResponse(null, { status: 204 });
      if (req.method !== "PUT") return new NextResponse(null, { status: 405 });
      if (req.headers.get("content-type")?.split(";")[0] !== "video/mp4" || !req.body) {
        return NextResponse.json({ detail: "Ожидается файл MP4" }, { status: 415 });
      }
      if (Number(req.headers.get("content-length")) > videoLimit) return new NextResponse(null, { status: 413 });
      const chunks = await readChunks(req.body, videoLimit);
      if (!chunks) return new NextResponse(null, { status: 413 });
      const bytes = new Uint8Array(await new Blob(chunks).arrayBuffer());
      if (bytes.length < 12 || String.fromCharCode(...bytes.subarray(4, 8)) !== "ftyp") {
        return NextResponse.json({ detail: "Файл не похож на MP4" }, { status: 415 });
      }
      await saveVideo(savedPath, bytes);
      return new NextResponse(null, { status: 204 });
    }
    const originalPath = originalVideo && resolve(videoRoot, originalVideo[1], "original.mp4");
    if (originalPath && mediaFile) {
      const saved = await diskVideo(originalPath);
      if (saved) return saved;
    }
    const chainVideo = mediaFile && /^content-media\/chain-[a-f0-9]{32}\/video$/.test(action);
    const target = new URL(`${backend}/editor/${login ? "me" : chainVideo ? action.slice(0, -6) + "/assembled" : mediaFile ? action.slice(0, -6) : action}`);
    const days = req.nextUrl.searchParams.get("days");
    if (analytics && days) target.searchParams.set("days", days);
    const offset = req.nextUrl.searchParams.get("offset");
    if (feedback && offset) target.searchParams.set("offset", offset);
    const contentType = req.headers.get("content-type") ?? "";
    if (publish && !contentType.startsWith("multipart/form-data;")) {
      return NextResponse.json({ detail: "Некорректный запрос публикации" }, { status: 415 });
    }
    if (publish && Number(req.headers.get("content-length")) > 40 * 1024 * 1024 + 65536) {
      return NextResponse.json({ detail: "Файл превышает 40 МБ." }, { status: 413 });
    }
    const body = publish ? await req.arrayBuffer() : !login && req.method === "POST" ? await req.text() : undefined;
    if (body instanceof ArrayBuffer && body.byteLength > 40 * 1024 * 1024 + 65536) {
      return NextResponse.json({ detail: "Файл превышает 40 МБ." }, { status: 413 });
    }
    const response = await fetch(target, {
      method: login ? "GET" : req.method, cache: "no-store", signal: AbortSignal.timeout(publish ? 195000 : postmypost ? 45000 : research ? 120000 : threadsCopy ? 265000 : startMedia ? 55000 : /^content-media\/chain-[a-f0-9]{32}$/.test(action) ? 150000 : mediaFile ? 25000 : 15000),
      headers: { Authorization: `Bearer ${token}`, "Content-Type": publish ? contentType : "application/json" },
      body,
    });
    if (login && response.ok) jar.set("editor_session", token, { httpOnly: true, sameSite: "strict", secure: process.env.EDITOR_COOKIE_SECURE === "true" || req.nextUrl.protocol === "https:", maxAge: 28800, path: "/api/editor" });
    if (action === "me" && localToken && response.ok) {
      return NextResponse.json({ ...await response.json(), local_session: true }, { headers: { "Cache-Control": "no-store" } });
    }
    if (chainVideo && response.ok) {
      const bytes = await response.arrayBuffer();
      if (originalPath) await saveVideo(originalPath, new Uint8Array(bytes));
      return new NextResponse(bytes, { headers: videoHeaders });
    }
    if (weekPreview && response.ok) {
      const headers = action.endsWith("/video") ? videoHeaders : {
        "Content-Type": "image/jpeg", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
      };
      return new NextResponse(response.body, { headers });
    }
    const data = await response.json();
    if (mediaFile && response.ok) return await generatedFile(data, action.endsWith("/video"), originalPath || undefined);
    if (mediaStatus && response.ok && data.state === "success" && !mediaStatus[1].startsWith("chain-")) {
      const savedPath = resolve(videoRoot, mediaStatus[1], "original.mp4");
      after(async () => {
        try {
          if (!await diskVideo(savedPath)) await generatedFile(data, true, savedPath);
        } catch (error) {
          console.error("Could not archive original video", mediaStatus[1], error);
        }
      });
    }
    return NextResponse.json(data, { status: response.status, headers: { "Cache-Control": "no-store" } });
  } catch { return NextResponse.json({ detail: "Редакторский сервис временно недоступен" }, { status: 503 }); }
}
export { handler as GET, handler as POST, handler as PUT };
