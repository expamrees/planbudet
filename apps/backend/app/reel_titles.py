"""Render the editor's title layout as transparent layers for FFmpeg."""
import base64
from pathlib import Path

from playwright.sync_api import sync_playwright
from pydantic import Field
from app.schemas import StrictModel


FONT = Path(__file__).with_name("reel_assets") / "nunito-variable.ttf"
STYLE_KEY = "content:settings:video-style"


class VideoStyle(StrictModel):
    text: str = Field(default="#ffffff", pattern=r"^#[0-9a-fA-F]{6}$")
    accent: str = Field(default="#e58b68", pattern=r"^#[0-9a-fA-F]{6}$")
    date: str = Field(default="#e4c994", pattern=r"^#[0-9a-fA-F]{6}$")
    gradient: str = Field(default="#191919", pattern=r"^#[0-9a-fA-F]{6}$")
    caption_size: int = Field(default=45, ge=30, le=60)


def read_style(redis):
    raw = redis.get(STYLE_KEY)
    return VideoStyle.model_validate_json(raw) if raw else VideoStyle()

PAINT = r"""
async ({font, scenes, title, venue, schedule, style}) => {
  const face = new FontFace("Nunito", "url(data:font/ttf;base64," + font + ")", {weight: "200 1000"});
  document.fonts.add(await face.load());
  const canvas = document.createElement("canvas");
  canvas.width = 720;
  canvas.height = 1280;
  const ctx = canvas.getContext("2d");
  const gradient = ctx.createLinearGradient(0, 650, 0, 1230);
  gradient.addColorStop(0, style.gradient + "00");
  gradient.addColorStop(1, style.gradient);
  ctx.fillStyle = gradient;
  ctx.fillRect(0, 650, 720, 630);
  const layers = [canvas.toDataURL()];
  const lines = (text, font) => {
    ctx.font = font;
    const result = [];
    for (const word of text.trim().split(/\s+/)) {
      const last = result.at(-1);
      if (last && ctx.measureText(last + " " + word).width <= 540) result[result.length - 1] += " " + word;
      else result.push(word);
    }
    return result;
  };
  scenes.forEach(({caption}, index) => {
    ctx.clearRect(0, 0, 720, 1280);
    ctx.textBaseline = "top";
    ctx.fillStyle = style.accent;
    ctx.fillRect(60, 772, 62, 5);
    ctx.fillStyle = style.text;
    const final = index === scenes.length - 1;
    const captionSize = final ? Math.round(style.caption_size * 0.8) : style.caption_size;
    const captionLines = lines(caption, "900 " + captionSize + "px Nunito");
    captionLines.forEach((line, i) => ctx.fillText(line, 60, 800 + i * (captionSize + 4), 540));
    if (final) {
      const top = 810 + captionLines.length * (captionSize + 4);
      let size = 29;
      let titleLines = lines(title, "900 " + size + "px Nunito");
      const venueLines = lines(venue, "700 23px Nunito");
      while (size > 15 && top + titleLines.length * (size + 4) + 36 + venueLines.length * 25 > 1165) {
        size -= 2;
        titleLines = lines(title, "900 " + size + "px Nunito");
      }
      ctx.font = "900 " + size + "px Nunito";
      titleLines.forEach((line, i) => ctx.fillText(line, 60, top + i * (size + 4), 540));
      const dateTop = top + titleLines.length * (size + 4) + 4;
      ctx.fillStyle = style.date;
      ctx.font = "800 25px Nunito";
      ctx.fillText(schedule, 60, dateTop, 540);
      ctx.fillStyle = style.text;
      ctx.font = "700 23px Nunito";
      venueLines.forEach((line, i) => ctx.fillText(line, 60, dateTop + 32 + i * 25, 540));
    }
    layers.push(canvas.toDataURL());
  });
  return layers;
}
"""


def render_layers(folder, row, style):
    font = base64.b64encode(FONT.read_bytes()).decode("ascii")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path="/usr/bin/chromium", timeout=8000,
                                             args=["--renderer-process-limit=1"])
        try:
            layers = browser.new_page().evaluate(PAINT, {
                "font": font, "scenes": row["reel"]["scenes"], "title": row["title"],
                "venue": row["venue"], "schedule": row["schedule"], "style": style.model_dump(),
            })
        finally:
            browser.close()

    paths = [folder / f"layer{index}.png" for index in range(len(layers))]
    for path, layer in zip(paths, layers, strict=True):
        path.write_bytes(base64.b64decode(layer.split(",", 1)[1], validate=True))
    return paths
