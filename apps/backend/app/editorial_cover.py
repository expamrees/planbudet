"""Draw the weekly edition's cover without running Chromium or a video model."""
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from textwrap import wrap

from app.reel_titles import FONT


def cover_media(label, events, *, animated):
    with TemporaryDirectory() as temporary:
        directory = Path(temporary)
        shutil.copyfile(FONT, directory / "font.ttf")
        filters = ["drawgrid=w=60:h=60:t=1:c=0x284447"]
        filters.append("drawbox=x=48:y=52:w=52:h=7:c=0xFFC497:t=fill")
        filters.append("drawbox=x=48:y=252:w=624:h=2:c=0x597274:t=fill")
        filters.append("drawbox=x=48:y=838:w=624:h=2:c=0x597274:t=fill")

        def draw(text, x, y, size, color, *, strong=False):
            name = f"line{len(filters)}.txt"
            (directory / name).write_text(text, encoding="utf-8")
            filters.append(f"drawtext=fontfile=font.ttf:textfile={name}:expansion=none:"
                           f"x={x}:y={y}:fontsize={size}:fontcolor={color}"
                           + (f":borderw=1:bordercolor={color}" if strong else ""))

        draw("ПЛАН БУДЕТ!  /  ПЕТЕРБУРГ", 48, 80, 23, "0xFFC497")
        for index, line in enumerate(wrap(label, 27)[:2]):
            draw(line, 48, 126 + index * 53, 45, "white", strong=True)
        detailed = len(events) <= 4
        spacing = 125 if detailed else 76
        if len(events) == 1:
            draw("СОБЫТИЕ КРУПНЫМ ПЛАНОМ", 48, 672, 27, "0xFFC497", strong=True)
        for index, event in enumerate(events):
            y = 292 + index * spacing
            stamp = datetime.fromisoformat(event["event_at"]).strftime("%d.%m  /  %H:%M")
            draw(stamp, 48, y + 3, 19, "0xFFC497")
            lines = wrap(event["title"], 29)
            for number, line in enumerate(lines[:2]):
                if number == 1 and len(lines) > 2:
                    line = line[:27].rstrip() + "…"
                draw(line, 215, y + number * 30, 25, "white", strong=True)
            if detailed and event.get("venue"):
                place = event["venue"]
                draw(place if len(place) <= 43 else place[:41].rstrip() + "…",
                     215, y + min(len(lines), 2) * 30 + 6, 19, "0xC0DEDA")
        draw("AFISHA  /  PLANBUDET.RU", 48, 855, 20, "0xC0DEDA")

        def encode(*args):
            subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y",
                            "-filter_threads", "1", *args],
                           cwd=directory, check=True, timeout=30, capture_output=True)

        encode("-f", "lavfi", "-i", "color=c=0x18383B:s=720x900", "-vf", ",".join(filters),
               "-frames:v", "1", "-threads", "1", "-q:v", "3", "cover.jpg")
        image = (directory / "cover.jpg").read_bytes()
        if not animated:
            return image, None
        encode("-i", "cover.jpg", "-vf",
               "scale=2160:2700:flags=lanczos,zoompan=z='1+0.025*(1-cos(2*PI*on/120))':x='iw/2-iw/zoom/2':"
               "y='ih/2-ih/zoom/2':d=120:s=720x900:fps=24,pad=720:1280:0:190:color=0x18383B",
               "-frames:v", "120", "-threads", "1", "-c:v", "libx264", "-preset", "veryfast",
               "-pix_fmt", "yuv420p", "-movflags", "+faststart", "loop.mp4")
        return image, (directory / "loop.mp4").read_bytes()
