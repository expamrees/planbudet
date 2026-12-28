import { planTime, type Plan } from "./content-studio";

export type ReelScript = {
  scenes: { visual: string; caption: string }[];
  seconds: number[];
  shot_prompts?: string[];
  music_mood: "curious" | "warm" | "energetic";
  bpm: number;
};
export const defaultVideoStyle = {
  text: "#ffffff", accent: "#e58b68", date: "#e4c994", gradient: "#191919", caption_size: 45,
};
export type VideoStyle = typeof defaultVideoStyle;

const tracks = {
  curious: [48, 51, 55, 58],
  warm: [48, 52, 55, 59],
  energetic: [45, 48, 52, 55],
};

function playScore(audio: BaseAudioContext, output: AudioNode, script: ReelScript, duration: number) {
  const start = audio.currentTime + 0.06;
  const notes = tracks[script.music_mood];
  const beat = 60 / script.bpm;
  const tone = (note: number, at: number, length: number, volume: number, type: OscillatorType) => {
    const source = audio.createOscillator();
    const gain = audio.createGain();
    source.type = type;
    source.frequency.value = 440 * 2 ** ((note - 69) / 12);
    gain.gain.setValueAtTime(0.0001, at);
    gain.gain.exponentialRampToValueAtTime(volume, at + 0.035);
    gain.gain.exponentialRampToValueAtTime(0.0001, at + length);
    source.connect(gain).connect(output);
    source.start(at);
    source.stop(at + length);
  };
  for (let step = 0; step * beat < duration - 0.18; step++) {
    const at = start + step * beat;
    const root = notes[Math.floor(step / 4) % notes.length];
    if (step % 2 === 0) tone(root - 12, at, beat * 0.95, 0.20, "sine");
    tone(notes[(step + 2) % notes.length] + 12, at, beat * 0.7, step % 2 === 0 ? 0.11 : 0.065, "triangle");
    if (step % 4 === 0) tone(root + 12, at + beat * 0.48, beat * 0.65, 0.06, "sine");
  }
}

export async function renderReel(source: string, plan: Plan, script: ReelScript, signal: AbortSignal, style: VideoStyle): Promise<Blob> {
  const mimeType = ["video/mp4;codecs=avc1.420034,mp4a.40.2", "video/mp4"].find(type => MediaRecorder.isTypeSupported(type));
  if (!mimeType) throw new Error("Для экспорта MP4 откройте редактор в актуальном Chrome или Edge.");
  const AudioTrack = (globalThis as typeof globalThis & {
    MediaStreamTrackGenerator?: new (options: { kind: "audio" }) => MediaStreamTrack & { writable: WritableStream<AudioData> };
  }).MediaStreamTrackGenerator;
  if (!AudioTrack) throw new Error("Для автоматического монтажа со звуком откройте редактор в Chrome или Edge.");
  const video = document.createElement("video");
  video.muted = true;
  video.playsInline = true;
  video.preload = "auto";
  let objectUrl = "";
  let stream: MediaStream | undefined;
  let recorder: MediaRecorder | undefined;
  let stopPainting: (() => void) | undefined;
  let audioTrack: MediaStreamTrack | undefined;
  try {
    signal.throwIfAborted();
    const downloadTimeout = AbortSignal.timeout(90000);
    try {
      const response = await fetch(source, { signal: AbortSignal.any([signal, downloadTimeout]) });
      if (!response.ok) throw new Error("Не удалось загрузить исходное видео Kling.");
      objectUrl = URL.createObjectURL(await response.blob());
    } catch (error) {
      if (downloadTimeout.aborted && !signal.aborted) throw new Error("Истекло время загрузки исходного видео Kling.");
      throw error;
    }
    const ready = new Promise<void>((resolve, reject) => {
      video.onloadeddata = () => resolve();
      video.onerror = () => reject(new Error("Не удалось прочитать видео Kling."));
      const timeout = AbortSignal.any([signal, AbortSignal.timeout(25000)]);
      timeout.addEventListener("abort", () => reject(new Error("Браузер не успел открыть исходное видео Kling.")), { once: true });
    });
    video.src = objectUrl;
    await Promise.all([ready, document.fonts.load("900 48px Nunito")]);
    if (!Number.isFinite(video.duration) || video.duration <= 0) throw new Error("Kling вернул видео без длительности.");
    const sampleRate = 48000;
    const score = new OfflineAudioContext(1, Math.ceil(video.duration * sampleRate), sampleRate);
    playScore(score, score.destination, script, video.duration);
    const samples = (await score.startRendering()).getChannelData(0);
    signal.throwIfAborted();
    const soundtrack = new AudioTrack({ kind: "audio" });
    audioTrack = soundtrack;
    const audioWriter = soundtrack.writable.getWriter();
    const canvas = document.createElement("canvas");
    canvas.width = 720;
    canvas.height = 1280;
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("Браузер не поддерживает монтаж.");
    const duration = script.seconds.reduce((total, seconds) => total + seconds, 0);
    const boundaries = script.seconds.map((_, index) => script.seconds.slice(0, index).reduce((total, seconds) => total + seconds, 0));
    const scale = Math.max(canvas.width / video.videoWidth, canvas.height / video.videoHeight);
    const w = video.videoWidth * scale, h = video.videoHeight * scale;
    const gradient = ctx.createLinearGradient(0, 650, 0, 1230);
    gradient.addColorStop(0, style.gradient + "00");
    gradient.addColorStop(1, style.gradient);
    const lines = (text: string, font: string) => {
      ctx.font = font;
      const result: string[] = [];
      for (const word of text.split(/\s+/)) {
        const last = result.at(-1);
        if (last && ctx.measureText(last + " " + word).width <= 540) result[result.length - 1] += " " + word;
        else result.push(word);
      }
      return result;
    };
    const paint = () => {
      const time = Math.min(video.currentTime / video.duration * duration, duration - 0.001);
      const index = boundaries.findLastIndex(boundary => time >= boundary);
      const elapsed = time - boundaries[index];
      ctx.drawImage(video, (720 - w) / 2, (1280 - h) / 2, w, h);
      ctx.fillStyle = gradient;
      ctx.fillRect(0, 650, 720, 630);
      ctx.save();
      const entrance = Math.min(1, elapsed / 0.30);
      ctx.translate(0, (1 - entrance) * 24);
      ctx.globalAlpha = Math.max(0.12, entrance);
      ctx.textBaseline = "top";
      ctx.fillStyle = style.accent;
      ctx.fillRect(60, 772, 62, 5);
      ctx.fillStyle = style.text;
      const final = index === script.scenes.length - 1;
      const captionSize = final ? Math.round(style.caption_size * 0.8) : style.caption_size;
      const captionLines = lines(script.scenes[index].caption, `900 ${captionSize}px Nunito, sans-serif`);
      captionLines.forEach((line, i) => ctx.fillText(line, 60, 800 + i * (captionSize + 4), 540));
      if (final) {
        const top = 810 + captionLines.length * (captionSize + 4);
        let size = 29;
        let titleLines = lines(plan.title, `900 ${size}px Nunito, sans-serif`);
        const venueLines = lines(plan.venue, "700 23px Nunito, sans-serif");
        while (size > 15 && top + titleLines.length * (size + 4) + 36 + venueLines.length * 25 > 1165) {
          size -= 2;
          titleLines = lines(plan.title, `900 ${size}px Nunito, sans-serif`);
        }
        ctx.font = `900 ${size}px Nunito, sans-serif`;
        titleLines.forEach((line, i) => ctx.fillText(line, 60, top + i * (size + 4), 540));
        const schedule = top + titleLines.length * (size + 4) + 4;
        ctx.fillStyle = style.date;
        ctx.font = "800 25px Nunito, sans-serif";
        ctx.fillText(planTime(plan.at), 60, schedule, 540);
        ctx.fillStyle = style.text;
        ctx.font = "700 23px Nunito, sans-serif";
        venueLines.forEach((line, i) => ctx.fillText(line, 60, schedule + 32 + i * 25, 540));
      }
      ctx.restore();
    };
    paint();
    stream = canvas.captureStream(30);
    stream.addTrack(soundtrack);
    const writer = new MediaRecorder(stream, { mimeType, videoBitsPerSecond: 4_000_000 });
    recorder = writer;
    const output = new Promise<Blob>((resolve, reject) => {
      const chunks: Blob[] = [];
      writer.ondataavailable = event => { if (event.data.size) chunks.push(event.data); };
      writer.onerror = () => reject(new Error("Ошибка записи MP4."));
      writer.onstop = () => chunks.length ? resolve(new Blob(chunks, { type: writer.mimeType }))
        : reject(new Error("Браузер вернул пустое видео."));
    });
    const finish = () => { if (writer.state !== "inactive") writer.stop(); };
    const recordingTimeout = AbortSignal.timeout((video.duration * 2 + 20) * 1000);
    const abort = AbortSignal.any([signal, recordingTimeout]);
    abort.addEventListener("abort", finish, { once: true });
    video.onended = finish;
    let sample = 0;
    let startedAt = 0;
    const ticker = window.setInterval(() => {
      paint();
      if (!startedAt) return;
      const target = Math.min(samples.length, (performance.now() - startedAt + 25) * sampleRate / 1000);
      while (sample < target) {
        const end = Math.min(sample + 960, samples.length);
        const frame = new AudioData({
          format: "f32", sampleRate, numberOfFrames: end - sample, numberOfChannels: 1,
          timestamp: Math.round(sample * 1_000_000 / sampleRate), data: samples.slice(sample, end),
        });
        void audioWriter.write(frame).catch(() => {}).finally(() => frame.close());
        sample = end;
      }
    }, 1000 / 30);
    stopPainting = () => { window.clearInterval(ticker); abort.removeEventListener("abort", finish); };
    writer.start();
    await video.play();
    startedAt = performance.now();
    const result = await output;
    signal.throwIfAborted();
    if (recordingTimeout.aborted) throw new Error("Браузер не успел завершить запись MP4.");
    return result;
  } finally {
    stopPainting?.();
    if (recorder && recorder.state !== "inactive") recorder.stop();
    video.pause();
    video.removeAttribute("src");
    if (objectUrl) URL.revokeObjectURL(objectUrl);
    stream?.getTracks().forEach(track => track.stop());
    audioTrack?.stop();
  }
}
