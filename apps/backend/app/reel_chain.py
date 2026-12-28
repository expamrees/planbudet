import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
from uuid import uuid4

import httpx
from fastapi import HTTPException


def start_chain(redis, market, shots):
    job = "chain-" + uuid4().hex
    state = {"shots": shots, "ids": [], "started": time()}
    key = f"content:chain:{job}"
    submit_scene(market, state, None)
    redis.set(key, json.dumps(state))
    return job


def submit_scene(market, state, frame):
    shot = state["shots"][len(state["ids"])]
    inputs = {"prompt": shot["prompt"], "duration": str(shot["duration"]),
              "aspect_ratio": "9:16", "mode": "std", "sound": False, "multi_shots": False}
    if frame:
        inputs["image_urls"] = [frame]
    task = market("POST", "createTask", json={"model": "kling-3.0/video", "input": inputs}).get("taskId")
    if not isinstance(task, str) or not task:
        raise HTTPException(502, "Kling не вернул номер сцены.")
    state["ids"].append(task)


def fetch_clip(url, target):
    if not isinstance(url, str) or not url.startswith("https://tempfile.aiquickdraw.com/"):
        raise ValueError("Неизвестный адрес видео Kling.")
    with httpx.stream("GET", url, timeout=20, follow_redirects=False, trust_env=False) as response:
        response.raise_for_status()
        size = 0
        with target.open("wb") as output:
            for chunk in response.iter_bytes():
                size += len(chunk)
                if size > 40 * 1024 * 1024:
                    raise ValueError("Файл сцены слишком большой.")
                output.write(chunk)


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", *map(str, args)],
                   check=True, timeout=35, capture_output=True)


def upload_frame(frame, token):
    with frame.open("rb") as source:
        response = httpx.post("https://kieai.redpandaai.co/api/file-stream-upload",
                              headers={"Authorization": f"Bearer {token}"},
                              data={"uploadPath": "images/reel-frames", "fileName": uuid4().hex + ".png"},
                              files={"file": ("frame.png", source, "image/png")}, timeout=20, trust_env=False)
    response.raise_for_status()
    payload = response.json()
    if payload.get("code") != 200:
        raise ValueError("Kie отклонил загрузку кадра.")
    url = payload["data"]["downloadUrl"]
    if not isinstance(url, str) or not url.startswith("https://"):
        raise ValueError("Kie не вернул ссылку на кадр.")
    return url


def last_frame(clip, frame):
    # Reverse decoded frames so the first output is the actual last frame.
    ffmpeg("-threads", "1", "-sseof", "-0.5", "-i", clip,
           "-threads", "1", "-update", 1, frame)


def chain_status(redis, job, market, token):
    key = f"content:chain:{job}"
    with redis.lock(key + ":lock", timeout=180, blocking_timeout=0):
        raw = redis.get(key)
        if not raw:
            raise HTTPException(404, "Задача не найдена.")
        state = json.loads(raw)
        index = len(state["ids"])
        if state.get("error"):
            return {"state": "fail", "error": state["error"]}
        if state.get("done"):
            return {"state": "success", "url": f"/api/editor/content-media/{job}/video"}
        record = market("GET", "recordInfo", params={"taskId": state["ids"][-1]})
        if record.get("state") == "fail":
            state["error"] = f"Сцена {index}: {str(record.get('failMsg') or 'Kling отклонил задачу.')[:250]}"
        elif record.get("state") == "success":
            try:
                url = json.loads(record["resultJson"])["resultUrls"][0]
                state.setdefault("clips", []).append(url)
                with TemporaryDirectory() as folder:
                    root = Path(folder)
                    if index < len(state["shots"]):
                        clip, frame = root / "clip.mp4", root / "frame.png"
                        fetch_clip(url, clip)
                        last_frame(clip, frame)
                        submit_scene(market, state, upload_frame(frame, token))
                    else:
                        for n, clip_url in enumerate(state["clips"]):
                            fetch_clip(clip_url, root / f"{n}.mp4")
                        manifest = root / "clips.txt"
                        manifest.write_text("".join(f"file '{n}.mp4'\n" for n in range(index)))
                        result = root / "result.mp4"
                        ffmpeg("-threads", "1", "-f", "concat", "-safe", "1", "-i", manifest, "-c:v", "libx264", "-threads", "1",
                               "-pix_fmt", "yuv420p", "-an", "-movflags", "+faststart", result)
                        redis.set(f"{key}:mp4", result.read_bytes())
                        state["done"] = True
            except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, OSError,
                    subprocess.SubprocessError, HTTPException) as error:
                detail = error.detail if isinstance(error, HTTPException) else "не удалось обработать видео или передать стартовый кадр."
                state["error"] = f"Сцена {index}: {detail}"
        redis.set(key, json.dumps(state))
        if state.get("error"):
            return {"state": "fail", "error": state["error"]}
        if state.get("done"):
            return {"state": "success", "url": f"/api/editor/content-media/{job}/video"}
        return {"state": "generating", "scene": len(state["ids"]), "delayed": time() - state["started"] >= 300}
