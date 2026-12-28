import { planTime, type Plan } from "./content-studio";

export type Slide = { title: string; body: string; photo?: string };

export function slidesFor(hook: string, plans: Plan[], cover?: string): Slide[] {
  return [
    { title: hook, body: "ПЛАН БУДЕТ! · САНКТ-ПЕТЕРБУРГ", photo: cover },
    ...plans.map(p => ({ title: p.title, body: [planTime(p.at), p.venue, p.address, p.note].filter(Boolean).join("\n"), photo: p.photo })),
    { title: "Какой план выбираете?", body: "Больше событий — в афише «План будет!»" },
  ];
}
function loadPhoto(url?: string): Promise<HTMLImageElement | null> {
  if (!url) return Promise.resolve(null);
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error("Не удалось открыть выбранное изображение"));
    image.src = url;
  });
}
export async function drawSlide(canvas: HTMLCanvasElement, slide: Slide, vertical: boolean) {
  canvas.width = 1080;
  canvas.height = vertical ? 1920 : 1350;
  const ctx = canvas.getContext("2d")!;
  const { width, height } = canvas;
  const image = await loadPhoto(slide.photo);
  ctx.fillStyle = "#14282b";
  ctx.fillRect(0, 0, width, height);
  if (image) {
    const scale = Math.max(width / image.width, height / image.height);
    const w = image.width * scale, h = image.height * scale;
    ctx.drawImage(image, (width - w) / 2, (height - h) / 2, w, h);
    ctx.fillStyle = "#0d1b1ee8";
    ctx.fillRect(0, height * 0.38, width, height * 0.62);
  }
  const lines: { text: string; font: string; color: string; step: number }[] = [];
  const add = (value: string, font: string, color: string, step: number) => {
    ctx.font = font;
    for (const paragraph of value.split("\n")) {
      let line = "";
      for (const word of paragraph.split(/\s+/)) {
        if (ctx.measureText(word).width > 880) throw new Error("В карточке есть слишком длинное слово");
        const next = line ? line + " " + word : word;
        if (line && ctx.measureText(next).width > 880) {
          lines.push({ text: line, font, color, step });
          line = word;
        } else line = next;
      }
      if (line) lines.push({ text: line, font, color, step });
    }
  };
  add(slide.title, "700 66px system-ui", "#ffffff", 77);
  add(slide.body, "400 42px system-ui", "#d9eee8", 57);
  const total = lines.reduce((sum, line) => sum + line.step, 0);
  const top = image ? Math.max(height * .44, height * .67 - total / 2) : height * .5 - total / 2;
  if (top < 100 || top + total > height - 120) throw new Error("Текст не помещается в карточку. Сократите его.");
  ctx.textBaseline = "top";
  ctx.fillStyle = "#bbf07e";
  ctx.font = "700 34px system-ui";
  ctx.fillText("ПЛАН БУДЕТ!", 90, 90);
  let y = top;
  for (const line of lines) {
    ctx.font = line.font;
    ctx.fillStyle = line.color;
    ctx.fillText(line.text, 90, y);
    y += line.step;
  }
}
export function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}
export async function recordShort(slides: Slide[], seconds: number, progress: (step: number) => void) {
  const type = ["video/mp4;codecs=avc1.420034", "video/mp4"].find(t => MediaRecorder.isTypeSupported(t));
  if (!type) throw new Error("Этот браузер не поддерживает запись MP4. Откройте редактор в актуальном Chrome или Edge.");
  const frames = await Promise.all(slides.map(async slide => {
    const frame = document.createElement("canvas");
    await drawSlide(frame, slide, true);
    return frame;
  }));
  const canvas = document.createElement("canvas");
  canvas.width = 1080;
  canvas.height = 1920;
  const context = canvas.getContext("2d")!;
  const stream = canvas.captureStream(30);
  try {
    const recorder = new MediaRecorder(stream, { mimeType: type, videoBitsPerSecond: 4_000_000 });
    const chunks: Blob[] = [];
    const result = new Promise<Blob>((resolve, reject) => {
      recorder.ondataavailable = event => { if (event.data.size) chunks.push(event.data); };
      recorder.onerror = () => reject(new Error("Не удалось записать MP4"));
      recorder.onstop = () => chunks.length
        ? resolve(new Blob(chunks, { type: "video/mp4" }))
        : reject(new Error("Браузер вернул пустое видео"));
    });
    const length = frames.length * seconds * 1000;
    let interval = 0;
    try {
      recorder.start();
      const start = performance.now();
      const paint = () => {
        const elapsed = performance.now() - start;
        if (elapsed >= length) {
          if (recorder.state === "recording") recorder.stop();
          return;
        }
        const index = Math.min(frames.length - 1, Math.floor(elapsed / (seconds * 1000)));
        context.drawImage(frames[index], 0, 0);
        progress(index + 1);
      };
      paint();
      interval = window.setInterval(paint, 33);
      return await result;
    } finally {
      window.clearInterval(interval);
    }
  } finally {
    for (const track of stream.getTracks()) track.stop();
  }
}
