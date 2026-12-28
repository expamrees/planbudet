"""Read the public calendar data embedded in Gelmino's HTML, without executing it."""
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from app.ingestion.additional_adapters import checked
from app.normalization.parsing import clean


MOSCOW = ZoneInfo("Europe/Moscow")


@dataclass(frozen=True)
class CalendarSlot:
    key: str
    title: str
    starts_at: datetime
    price_minor: int
    path: str
    summary: str
    locator: str
    photo: str | None

    @property
    def schedule(self):
        return self.starts_at.strftime("%d.%m.%Y %H:%M")


@lru_cache(maxsize=2)
def calendar_slots(html):
    from app.ingestion.adapters import LayoutChanged

    soup = BeautifulSoup(html, "html.parser")
    paths = {a["href"] for a in soup.select('a[href^="/master-klassy/"]')}
    lists = []
    for index, script in enumerate(soup.select("script"), start=1):
        match = re.fullmatch(r"self\.__next_f\.push\((.*)\)", script.string or "", re.S)
        if not match or '"sessions"' not in match[1].replace(r'\"', '"'):
            continue
        try:
            push = json.loads(match[1])
            if not isinstance(push, list) or len(push) != 2 or push[0] != 1 or not isinstance(push[1], str):
                continue
            marker = re.search(r'"sessions"\s*:\s*(?=\[)', push[1])
            if marker:
                rows, _ = json.JSONDecoder().raw_decode(push[1], marker.end())
                lists.append((index, rows))
        except ValueError:
            continue
    if len(lists) != 1:
        raise LayoutChanged("Expected one public Gelmino calendar")
    script_index, rows = lists[0]
    slots = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        key, title, slug = (row.get(field) for field in ("id", "title", "masterClassSlug"))
        day, clock = row.get("date"), row.get("time")
        capacity, booked, price = (row.get(field) for field in ("capacity", "bookedSeats", "priceMinor"))
        if not all(isinstance(value, str) for value in (key, title, slug, day, clock)):
            continue
        if not re.fullmatch(r"[a-z0-9]{8,40}", key) or not re.fullmatch(r"[a-z0-9-]+", slug):
            continue
        if not all(type(value) is int for value in (capacity, booked, price)) or not (0 <= booked < capacity and price >= 0):
            continue
        path = "/master-klassy/" + slug
        if path not in paths or not clean(title) or not re.fullmatch(r"20\d{2}-\d{2}-\d{2}T\d{2}:\d{2}", f"{day}T{clock}"):
            continue
        try:
            starts = datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=MOSCOW)
        except ValueError:
            continue
        summary = row.get("summary")
        photo = row.get("photo")
        photo = photo.get("src") if isinstance(photo, dict) else None
        if not isinstance(photo, str) or not re.fullmatch(r"/photos/[a-zA-Z0-9_/-]+\.(?:png|webp|jpe?g)", photo):
            photo = None
        if key in slots:
            raise LayoutChanged("Duplicate Gelmino session identity")
        locator = f"script[{script_index}].sessions[id={key}]"
        slots[key] = CalendarSlot(key, clean(title), starts, price, path, clean(summary) if isinstance(summary, str) else "", locator, photo)
    return slots


class GelminoAdapter:
    url = "https://master-klass.spb.ru/raspisanie"
    origin = "https://master-klass.spb.ru"
    version = "gelmino-public-calendar-v1"

    def extract(self, html, now=None):
        from app.ingestion.adapters import Observation

        now = now or datetime.now(MOSCOW)
        slots = sorted(calendar_slots(html).values(), key=lambda slot: (slot.starts_at, slot.key))
        upcoming = [slot for slot in slots if now <= slot.starts_at < now + timedelta(days=14)]
        return checked([
            Observation(source_key=slot.key, title_text=slot.title, schedule_text=slot.schedule,
                        detail_url=self.origin + slot.path, locators={
                            "title": slot.locator + ".title",
                            "schedule": slot.locator + ".date,.time",
                            "category_hint": "workshop",
                            **({"image_url": self.origin + slot.photo, "image": slot.locator + ".photo.src"} if slot.photo else {}),
                        })
            for slot in upcoming
        ]) if upcoming else []
