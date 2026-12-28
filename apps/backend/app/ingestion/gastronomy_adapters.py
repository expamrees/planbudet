"""Public restaurant and cooking-studio schedules."""
import re
from datetime import date
from urllib.parse import urljoin
from xml.etree import ElementTree

from bs4 import BeautifulSoup

from app.ingestion.additional_adapters import checked
from app.ingestion.images import event_image
from app.normalization.parsing import MONTH_PATTERN, MONTHS, clean


WEEKDAYS = "понедельник вторник среда четверг пятница суббота воскресенье".split()
TEA_MONTHS = "январь февраль март апрель май июнь июль август сентябрь октябрь ноябрь декабрь".split()
ENGLISH_MONTHS = "January February March April May June July August September October November December".split()
CULINARYON_CONFIRMED_RESCHEDULES = {
    "/calendar/2026-10-29ispanskaia-fiesta-paelia-osminog-i-krema-katalana/": (date(2026, 11, 15), "18:00"),
    "/calendar/2026-11-08noc-v-parize-socnyi-steik-midii-po-francuzski-i-krem-briule/": (date(2026, 11, 18), "18:00"),
}
CHEFS_SLOTS = {
    "left": ("1733220582975", "1733220582979", "1733220582982", "1733220582987", "1733220582990", "1733220648712", "1733220582992"),
    "right": ("1738758471436", "1738758471421", "1738758471426", "1738758471460", "1738758471467", "1738758471471", "1738758471433"),
}
HOLIDAY_LAYOUTS = {
    "bali-new-year": ("https://newyear.balispb.ru/", "main#main", "#hero-title", ".kicker"),
    "claret": ("https://claretcafe.ru/new-year-2027", "#rec5151528101 .t396__artboard",
               '[data-elem-id="1781350781720"] > .tn-atom', '[field="tn_text_1781350804556000001"]'),
    "bayazet": ("https://bayazet.spb.ru/novogodnyaya_noch/", "main.container-list",
                ".element-347818027 h1", ".bm-over"),
    "admhotel": ("https://admhotel.ru/offers/novogodnyaya-noch/", ".ny-hero", "h1", ".ny-hero__date"),
    "domina-new-year": ("https://spb.dominarussia.com/?page_id=3262", "#main_content", "h1.the-title", ".content > p"),
    "shuvaloff-new-year": ("https://shuvaloff.academia-rest.ru/new-year-2027", "#rec3813227801 .t396__artboard",
                           '[data-elem-id="1789135561000"] > .tn-atom', '[data-elem-id="1789135561218"] > .tn-atom'),
}
HOLIDAY_DATES = {
    "bali-new-year": r"(31 декабря 20\d{2}) · (\d{2}:\d{2})[–—-]\d{2}:\d{2}",
    "claret": r"(31 декабря 20\d{2}) [–—-] 1 января 20\d{2} Начало в (\d{2}:\d{2})",
    "bayazet": r"(31 декабря) · Новогодняя ночь (20\d{2}) [–—-] 20\d{2}",
    "admhotel": r"(31 декабря 20\d{2}), (\d{2}:\d{2}) [–—-] \d{2}:\d{2}",
    "domina-new-year": r"(31 декабря 20\d{2}) \| Сбор гостей с (\d{2}:\d{2})",
    "shuvaloff-new-year": r"(31 декабря 20\d{2}) [I|] начало в (\d{2}:\d{2})",
}


def holiday_fields(slug, card):
    _, _, title_selector, time_selector = HOLIDAY_LAYOUTS[slug]
    titles = card.select(title_selector)
    slots = []
    for node in card.select(time_selector):
        match = re.fullmatch(HOLIDAY_DATES[slug], clean(node.get_text(" ", strip=True)), re.I)
        if match:
            slots.append((node, " ".join(match.groups())))
    if len(titles) != 1 or len(slots) != 1:
        return None
    title = clean(titles[0].get_text(" ", strip=True))
    if not re.search(r"новогодн\w* ночь|новый год", title, re.I):
        return None
    node, schedule = slots[0]
    return title, schedule, titles[0], node, ""


def chefs_field(card, index, field):
    return card.select_one(f'[field="tn_text_{CHEFS_SLOTS[index][field]}"]')


def maison_poster(card):
    poster = card.find_previous_sibling()
    identity = card.get("data-poster", "")
    if poster and re.fullmatch(r"\d+", identity) and "v2-ag3__shot" in poster.get("class", []) and poster.get("data-poster") == identity:
        return poster
    return None


def grouped_day_schedule(card, *, group_selector, date_selector, weekday_selector, time_selector):
    """Read one event's time and its enclosing day header, with calendar validation."""
    group = card.find_parent(class_=group_selector)
    if group is None:
        return None
    dates, weekdays, times = group.select(date_selector), group.select(weekday_selector), card.select(time_selector)
    if any(len(nodes) != 1 for nodes in (dates, weekdays, times)):
        return None
    printed_date = clean(dates[0].get_text(" ", strip=True)).lower()
    slot = re.fullmatch(rf"(\d{{1,2}}) ({MONTH_PATTERN})(?: (20\d{{2}}))?", printed_date)
    start = clean(times[0].get_text(" ", strip=True))
    if not slot or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", start):
        return None
    day = date(int(slot[3] or 2026), MONTHS[slot[2]], int(slot[1]))
    if WEEKDAYS[day.weekday()] != clean(weekdays[0].get_text(" ", strip=True)).lower():
        return None
    return f"{printed_date} {start}", times[0], dates[0], weekdays[0]


DACHA_DAY_LAYOUT = {
    "group_selector": "dacha-afisha__day",
    "date_selector": ":scope > header .elementor-col-50:first-child .date-plate-text p",
    "weekday_selector": ":scope > header .elementor-col-50:nth-child(2) .date-plate-text p",
    "time_selector": ".event-time p",
}


def read_card(slug, card, index=None):
    """Read the exact same fields during ingestion and evidence validation."""
    if slug in HOLIDAY_LAYOUTS:
        return holiday_fields(slug, card)
    if slug == "palkin":
        body, slots = palkin_slots(card)
        if body is None or index not in {str(n) for n in range(len(slots))}:
            return None
        title, schedule, _ = slots[int(index)]
        return title, schedule, body, body, ""
    if slug == "aiki":
        title = card.select_one("h3")
        schedule = card.select_one("time[datetime]")
        if not title or not schedule or not re.fullmatch(r"20\d{2}-\d{2}-\d{2}", schedule["datetime"]):
            return None
        day = date.fromisoformat(schedule["datetime"])
        printed = clean(schedule.get_text(" ", strip=True)).lower()
        name = clean(title.get_text(" ", strip=True))
        span = re.fullmatch(rf"(\d{{1,2}}) ({MONTH_PATTERN}) [–—-] (\d{{1,2}}) ({MONTH_PATTERN})", printed)
        if span and (day.day, day.month) == (int(span[1]), MONTHS[span[2]]):
            end = date(day.year, MONTHS[span[4]], int(span[3]))
            if end >= day:
                return name, f"{day:%d.%m.%Y} — {end:%d.%m.%Y}", title, schedule, "#events"
        slot = re.fullmatch(rf"(\d{{1,2}}) ({MONTH_PATTERN}) (\d{{2}}:\d{{2}})[–—-](\d{{2}}:\d{{2}})", printed)
        if not slot or (day.day, day.month) != (int(slot[1]), MONTHS[slot[2].lower()]):
            return None
        return name, f"{day:%d.%m.%Y} {slot[3]} - {slot[4]}", title, schedule, "#events"
    if slug == "dacha-shalyapina":
        title = card.select_one('.event-description h4 a[href]')
        details = card.select_one('a.more-info-button[href]')
        timing = grouped_day_schedule(card, **DACHA_DAY_LAYOUT)
        if not title or not details or not timing or title["href"] != details["href"]:
            return None
        if not re.fullmatch(r"/[a-z0-9_-]+/", details["href"]):
            return None
        return clean(title.get_text(" ", strip=True)), timing[0], title, timing[1], details["href"]
    if slug == "metropole-events":
        title = card.select_one(".t-card__title a.t-card__link[href]")
        schedule = card.select_one(".t-card__uptitle")
        if not title or not schedule or not re.fullmatch(r"/[a-z0-9-]+", title["href"]):
            return None
        name = clean(title.get_text(" ", strip=True))
        slot = clean(schedule.get_text(" ", strip=True))
        if not re.fullmatch(rf"\d{{1,2}} {MONTH_PATTERN}(?: 20\d{{2}})?(?: \d{{2}}:\d{{2}})?", slot):
            return None
        return name, slot, title, schedule, title["href"]
    if slug == "jurgens":
        labels = card.select(":scope > time")
        if len(labels) < 2:
            return None
        title, schedule = labels[:2]
        name = clean(title.get_text(" ", strip=True))
        if not re.match(r"Дуэт\s+[А-ЯЁ]", name):
            return None
        slot = clean(schedule.get_text(" ", strip=True))
        if re.fullmatch(rf"\d{{1,2}} {MONTH_PATTERN}", slot) and len(labels) > 2:
            slot += " " + clean(labels[2].get_text(" ", strip=True))
        if not re.fullmatch(rf"\d{{1,2}} {MONTH_PATTERN} \d{{2}}:\d{{2}} - \d{{2}}:\d{{2}}", slot):
            return None
        return name, slot, title, schedule, ""
    if slug == "katyusha":
        title = card.select_one('.slider__title > a[href^="/spb/event/"]')
        schedule = card.select_one(".slider__subtitle")
        if not title or not schedule or not re.fullmatch(r"/spb/event/\d+", title["href"]):
            return None
        slot = re.fullmatch(r"(\d{1,2}) ([A-Za-z]+) (20\d{2}) в (\d{2}:\d{2})",
                            clean(schedule.get_text(" ", strip=True)))
        if not slot or slot[2] not in ENGLISH_MONTHS:
            return None
        day = date(int(slot[3]), ENGLISH_MONTHS.index(slot[2]) + 1, int(slot[1]))
        return clean(title.get_text(" ", strip=True)), f"{day:%d.%m.%Y} {slot[4]}", title, schedule, title["href"]
    if slug == "tea-studio":
        title = card.select_one(".f__h2")
        schedule = card.select_one("time[itemprop=startDate]")
        heading = card.parent.select_one("h1")
        booking = card.select_one('a[href^="https://n1257634.yclients.ru/company/1149802/activity/info/"]')
        if not all((title, schedule, heading, booking)):
            return None
        name = clean(title.get_text(" ", strip=True))
        if not re.match(r"чайный каппинг\b|дегустация\b|пуэр и габа$", name, re.I):
            return None
        month = re.fullmatch(r"([а-яё]+) (20\d{2})", clean(heading.get_text(" ", strip=True)).lower())
        slot = re.fullmatch(rf"(\d{{1,2}}) ({MONTH_PATTERN}), (ПН|ВТ|СР|ЧТ|ПТ|СБ|ВС) (\d{{2}}:\d{{2}})",
                            clean(schedule.get_text(" ", strip=True)))
        if not month or not slot or month[1] not in TEA_MONTHS or TEA_MONTHS.index(month[1]) + 1 != MONTHS[slot[2]]:
            return None
        day = date(int(month[2]), MONTHS[slot[2]], int(slot[1]))
        if "ПН ВТ СР ЧТ ПТ СБ ВС".split()[day.weekday()] != slot[3]:
            return None
        return name, f"{day:%d.%m.%Y} {slot[4]}", title, schedule, ""
    if slug == "brusnitsyn-chocolate":
        title = card.select_one(".t270__title")
        dates = [
            node for node in card.select(".t497__name")
            if re.fullmatch(r"28\s*[–—-]\s*29 ноября 12:00[–—-]21:00", clean(node.get_text(" ", strip=True)))
        ]
        if not title or len(dates) != 1 or not card.select_one('a[href="https://chocodays.com/"]'):
            return None
        if clean(title.get_text(" ", strip=True)).casefold() != "праздник шоколада":
            return None
        return "Праздник шоколада", "28 ноября — 29 ноября", title, dates[0], ""
    if slug == "maison-rouge":
        title_node = card.select_one(".v2-ag3__n")
        time_node = card.select_one(".v2-ag3__date")
        poster = maison_poster(card)
        if not title_node or not time_node or not poster:
            return None
        title = clean(title_node.get_text(" ", strip=True))
        if not re.search(r"\b(?:гастроужин|гастрономический ужин|гастрономический бранч)\b", title, re.I):
            return None
        slot = re.fullmatch(rf"(\d{{1,2}}) ({MONTH_PATTERN}), ([а-яё]+), (\d{{2}}:\d{{2}})", clean(time_node.get_text(" ", strip=True)), re.I)
        iso = poster.get("data-date", "")
        if not slot or not re.fullmatch(r"20\d{2}-\d{2}-\d{2}", iso) or poster.get("data-time") != slot[4]:
            return None
        day = date.fromisoformat(iso)
        if (day.day, day.month, WEEKDAYS[day.weekday()]) != (int(slot[1]), MONTHS[slot[2].lower()], slot[3].lower()):
            return None
        return title, f"{day:%d.%m.%Y} {slot[4]}", title_node, time_node, "#zh07"

    if slug == "wine-dine":
        if card.get("data-active") != "true" or re.search(r"display\s*:\s*none", card.get("style", ""), re.I):
            return None
        title_node = card.select_one(".afp-card__name")
        time_node = card.select_one(".afp-card__date")
        price = card.select_one(".afp-card__price")
        details = card.select_one(".afp-card__link[href]")
        booking = card.select_one(".afp-card__buy[href]")
        if any(node is None for node in (title_node, time_node, price, details, booking)):
            return None
        href = details["href"]
        if not re.fullmatch(r"https://wineanddine\.group/[a-z0-9-]+", href) or booking["href"] != href:
            return None
        title = clean(title_node.get_text(" ", strip=True))
        if re.search(r"\b(?:виски|коньяк\w*|рома)\b", title, re.I):
            return None
        if not re.fullmatch(r"[\d ]+ ₽", clean(price.get_text(" ", strip=True))):
            return None
        schedule = clean(time_node.get_text(" ", strip=True))
        if not re.fullmatch(rf"\d{{1,2}} {MONTH_PATTERN} 20\d{{2}} \d{{2}}:\d{{2}}", schedule, re.I):
            return None
        return title, schedule, title_node, time_node, href

    if slug == "la-vue":
        title_node = card.select_one(".popup__item-title")
        time_node = card.select_one(".popup__meta")
        details = card.select_one("a[href]")
        if not title_node or not time_node or not details:
            return None
        href = details["href"]
        title = clean(title_node.get_text(" ", strip=True))
        # This shared dinner has a published chef menu and booking for set dates.
        if href != "https://la-vue.ru/sales/novogodnij-korporativ" or title != "Сборный новогодний корпоратив":
            return None
        tags = card.get("class", [])
        days = [value for value in tags if re.fullmatch(r"20\d{2}-\d{2}-\d{2}", value)]
        slot = re.fullmatch(rf"(\d{{1,2}}) ({MONTH_PATTERN}) (\d{{2}}:\d{{2}})", clean(time_node.get_text(" ", strip=True)), re.I)
        if len(days) != 1 or not slot or "is-hidden" in tags or f"{slot[3]}:00" not in tags:
            return None
        day = date.fromisoformat(days[0])
        if (day.day, day.month) != (int(slot[1]), MONTHS[slot[2].lower()]):
            return None
        return title, f"{day:%d.%m.%Y} {slot[3]}", title_node, time_node, href

    if slug == "chefs-eatertainment":
        if index not in CHEFS_SLOTS:
            return None
        title_node, day_node, time_node, seats = (chefs_field(card, index, field) for field in range(4))
        details, booking = (
            card.select_one(f'[data-elem-id="{CHEFS_SLOTS[index][field]}"] > a[href]')
            for field in (5, 6)
        )
        if any(node is None for node in (title_node, day_node, time_node, seats, details, booking)):
            return None
        href = details["href"]
        if not re.fullmatch(r"/[a-z0-9-]+", href) or booking["href"] != "#popup:" + href[1:]:
            return None
        if booking.get_text(" ", strip=True).lower() != "купить билет" or not re.fullmatch(r"[1-9]\d*", seats.get_text(strip=True)):
            return None
        day = re.fullmatch(rf"(\d{{1,2}}) ({MONTH_PATTERN}), ([а-яё]+)", clean(day_node.get_text(" ", strip=True)), re.I)
        clock = clean(time_node.get_text(" ", strip=True))
        if not day or not re.fullmatch(r"\d{2}:\d{2}", clock):
            return None
        if WEEKDAYS[date(2026, MONTHS[day[2].lower()], int(day[1])).weekday()] != day[3].lower():
            return None
        return clean(title_node.get_text(" ", strip=True)), f"{day[1]} {day[2]} {clock}", title_node, time_node, href

    if slug == "borsch":
        title_node = card.select_one(".t760__title.js-product-name")
        time_node = card.select_one(".js-product-sku")
        button = card.select_one(".t760__btn")
        if not title_node or not time_node or not button:
            return None
        if clean(button.get_text(" ", strip=True)).lower() not in {"записаться", "купить билет"}:
            return None
        title = clean(title_node.get_text(" ", strip=True))
        if re.search(r"\b(?:курс\w*|абонемент\w*|сертификат\w*)\b", title, re.I):
            return None
        slot = re.fullmatch(rf"(\d{{1,2}} {MONTH_PATTERN}(?: 20\d{{2}})?), (\d{{2}}:\d{{2}})", clean(time_node.get_text(" ", strip=True)), re.I)
        if not slot:
            return None
        return title, f"{slot[1]} {slot[2]}", title_node, time_node, ""

    if slug == "eliseev":
        title_node = card.select_one(".top > .name")
        time_node = card.select_one(".top > .date")
        if not title_node or not time_node:
            return None
        href = card.get("href", "")
        title = clean(title_node.get_text(" ", strip=True))
        if not re.fullmatch(r"https://eliseevyhrest\.ru/events/[a-z0-9-]+", href):
            return None
        if not re.search(r"эновечер|гастроужин|гастрономический ужин", title, re.I) and not href.endswith("/novogodnyaya-noch-2027-3-32915"):
            return None
        raw = clean(" ".join(time_node.find_all(string=True, recursive=False)))
        slot = re.fullmatch(rf"(\d{{1,2}} {MONTH_PATTERN} 20\d{{2}}) с (\d{{2}}:\d{{2}}) до \d{{2}}:\d{{2}}", raw, re.I)
        if not slot:
            return None
        return title, f"{slot[1]} {slot[2]}", title_node, time_node, href

    if slug == "noisy-river":
        title_node = card.select_one("a.nr-n-home-calendar-artist[href]")
        day_node = card.select_one("time[datetime][aria-label]")
        time_node = card.select_one(".nr-n-home-calendar-time")
        if not title_node or not day_node or not time_node:
            return None
        href = title_node["href"]
        if not re.fullmatch(r"https://noisyriver\.ru/afisha/[a-z0-9-]+/", href):
            return None
        day = date.fromisoformat(day_node["datetime"])
        label = re.fullmatch(rf"(\d{{1,2}}) ({MONTH_PATTERN}) (20\d{{2}})", day_node["aria-label"], re.I)
        clock = clean(time_node.get_text(" ", strip=True))
        if not label or not re.fullmatch(r"\d{2}:\d{2}", clock):
            return None
        if day != date(int(label[3]), MONTHS[label[2].lower()], int(label[1])):
            return None
        if day_node.get_text(strip=True) != day.strftime("%d.%m"):
            return None
        return clean(title_node.get_text(" ", strip=True)), f"{day:%d.%m.%Y} {clock}", title_node, time_node, href

    if slug == "cookforia":
        title_node = card.select_one("a.item-programs__title[href]")
        time_node = card.select_one(".item-programs__benefit:not(.item-events-card__benefit_pin) > span")
        if not title_node or not time_node:
            return None
        title = clean(title_node.get_text(" ", strip=True))
        href = title_node["href"]
        if not re.fullmatch(r"/events/[a-z0-9-]+/", href) or not re.match(r"кулинарный (?:бранч|мастер-класс)|гастроужин", title, re.I):
            return None
        slot = re.fullmatch(rf"(\d{{1,2}} {MONTH_PATTERN})(?: (20\d{{2}}))? в (\d{{1,2}}:\d{{2}})", clean(time_node.get_text(" ", strip=True)), re.I)
        if not slot:
            return None
        schedule = " ".join(part for part in slot.groups() if part)
        return title, schedule, title_node, time_node, href

    if slug == "culinaryon":
        title_node = card.select_one(".classes-list-item-info-title")
        time_node = card.select_one(".classes-list-item-info-head")
        href = card.get("href", "")
        link = re.fullmatch(r"/calendar/(20\d\d-\d\d-\d\d)[a-z0-9-]+/", href)
        if not title_node or not time_node or not link:
            return None
        title = clean(title_node.get_text(" ", strip=True))
        raw = clean(time_node.get_text(" ", strip=True))
        slot = re.fullmatch(rf"(\d{{1,2}}) ({MONTH_PATTERN}) ([а-яё]+) (\d{{1,2}}:\d{{2}}) .+", raw, re.I)
        if not slot or re.search(r"барная вечеринка|мест нет|отмен", card.get_text(" ", strip=True), re.I):
            return None
        printed_day = date.fromisoformat(link[1])
        if (printed_day.day, printed_day.month) != (int(slot[1]), MONTHS[slot[2].lower()]):
            # These two detail pages explicitly confirm the new date despite the older slug.
            confirmed = CULINARYON_CONFIRMED_RESCHEDULES.get(href)
            if not confirmed:
                return None
            printed_day, start = confirmed
            if (printed_day.day, printed_day.month, WEEKDAYS[printed_day.weekday()], start) != (
                int(slot[1]), MONTHS[slot[2].lower()], slot[3].lower(), slot[4]
            ):
                return None
        year = str(printed_day.year)
        schedule = f"{slot[1]} {slot[2]} {year} {slot[4]}"
        return title, schedule, title_node, time_node, href

    if slug == "igra-stolov":
        node = card.select_one(".js-product-name")
        link = card.select_one("a.js-product-link[href]")
        if not node or not link or not re.fullmatch(r"https://events\.ezbooks\.ru/e/[\w-]+", link["href"]):
            return None
        raw = clean(node.get_text(" ", strip=True))
        slot = re.fullmatch(rf"(.+?) (\d{{1,2}}) ({MONTH_PATTERN}) \(([а-яё]+)\) в (\d{{1,2}}:\d{{2}})", raw, re.I)
        if not slot or re.search(r"\b(?:курс\w*|абонемент\w*|мест нет|отмен\w*)\b", raw, re.I):
            return None
        # Where the card omits the year, apply the operator's 2026 rule only
        # when the published weekday agrees.
        day = date(2026, MONTHS[slot[3].lower()], int(slot[2]))
        if WEEKDAYS[day.weekday()] != slot[4].lower():
            return None
        return slot[1], f"{slot[2]} {slot[3]} {slot[5]}", node, node, ""

    title_node = card.select_one(".js-product-name")
    time_node = card.select_one(".t776__descr")
    if not title_node or not time_node:
        return None
    title = clean(title_node.get_text(" ", strip=True))
    if not re.match(r"исторический ужин\b", title, re.I):
        return None
    raw = clean(time_node.get_text(" ", strip=True))
    slot = re.fullmatch(rf"(\d{{1,2}} {MONTH_PATTERN})(?: (20\d{{2}}))? в (\d{{1,2}})[.:](\d{{2}}) .+", raw, re.I)
    if not slot:
        return None
    day = " ".join(part for part in (slot[1], slot[2]) if part)
    return title, f"{day} {slot[3]}:{slot[4]}", title_node, time_node, "#afisha"


class GastronomyAdapter:
    def __init__(self, slug, url, selector):
        self.slug = slug
        self.url = url
        self.selector = selector
        self.version = f"{slug}-public-listing-v1"

    def extract(self, html, page_url=None):
        from app.ingestion.adapters import Observation
        from app.normalization.engine import relative_selector

        soup = BeautifulSoup(html, "html.parser")
        items = []
        cards = soup.select(self.selector)
        indexes = CHEFS_SLOTS if self.slug == "chefs-eatertainment" else (None,)
        for card, index in ((card, index) for card in cards for index in indexes):
            try:
                fields = read_card(self.slug, card, index)
            except ValueError:
                continue
            if fields is None:
                continue
            title, schedule, title_node, time_node, href = fields
            detail = urljoin(page_url or self.url, href)
            identity = card.get("data-product-lid", detail)
            if self.slug in {"maison-rouge", "jurgens", "aiki"}:
                identity = title
            image = card.select_one(".item-programs__image") if self.slug == "cookforia" else card
            if self.slug == "maison-rouge":
                image = maison_poster(card)
            items.append(Observation(
                source_key=f"{identity}|{schedule}",
                title_text=title,
                schedule_text=schedule,
                detail_url=detail,
                locators={
                    "scope": relative_selector(soup, card),
                    "title": relative_selector(soup, title_node),
                    "schedule": relative_selector(soup, time_node),
                    **({"slot_index": index} if index else {}),
                    "category_hint": "gastronomy" if self.slug in HOLIDAY_LAYOUTS else {"istorii-za-stolom": "other", "eliseev": "other", "noisy-river": "music",
                                      "wine-dine": "gastronomy", "la-vue": "gastronomy",
                                      "maison-rouge": "gastronomy", "brusnitsyn-chocolate": "gastronomy",
                                      "tea-studio": "gastronomy", "metropole-events": "gastronomy",
                                      "jurgens": "music", "katyusha": "music", "dacha-shalyapina": "theatre",
                                      "aiki": "exhibition" if self.slug == "aiki" and "выставка" in card.get_text(" ", strip=True).lower() else "music"}.get(self.slug, "workshop"),
                    **(event_image(image, self.url) if image is not None else {}),
                },
            ))
        return checked(items)


class BorschAdapter(GastronomyAdapter):
    xml_index = True
    additional_allowed_urls = ("https://borsch-studio.ru/",)

    def extra_urls(self, xml):
        from app.ingestion.adapters import LayoutChanged

        namespace = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
        if "<!" in xml:
            raise LayoutChanged("Unexpected declarations in the store sitemap")
        try:
            root = ElementTree.fromstring(xml)
        except ElementTree.ParseError as error:
            raise LayoutChanged("Invalid store sitemap") from error
        if root.tag != namespace + "urlset":
            raise LayoutChanged("Unexpected store sitemap format")
        urls = []
        for entry in root.findall(f"{namespace}url/{namespace}loc"):
            url = (entry.text or "").strip()
            if re.fullmatch(r"https://borsch-studio\.ru/[a-z0-9_-]+/?", url) and url not in urls:
                urls.append(url)
        return urls[:10]

    def extract_page(self, html, url):
        if url == self.url:
            return []
        from app.ingestion.adapters import LayoutChanged

        try:
            return self.extract(html, page_url=url)
        except LayoutChanged:
            if not BeautifulSoup(html, "html.parser").select_one(".t760"):
                raise
            return []


class AikiAdapter(GastronomyAdapter):
    allow_missing_robots = True


def palkin_slots(card):
    heading = card.select_one("h1[itemprop=headline]")
    body = card.select_one("[itemprop=articleBody] .t-redactor__text")
    if not heading or not body:
        return None, []
    month = re.fullmatch(r"Афиша на ([а-яё]+)", clean(heading.get_text(" ", strip=True)), re.I)
    if not month or month[1].lower() not in TEA_MONTHS:
        return None, []
    month_number = TEA_MONTHS.index(month[1].lower()) + 1
    day = ""
    slots = []
    lines = [clean(line) for line in body.stripped_strings]
    for index, line in enumerate(lines):
        header = re.fullmatch(rf"(\d{{1,2}}) ({MONTH_PATTERN})(?: (20\d{{2}}))?", line, re.I)
        if header:
            day = line.lower() if MONTHS[header[2].lower()] == month_number else ""
            continue
        event = re.fullmatch(r"•?\s*((?:[01]\d|2[0-3]):[0-5]\d) [—–-] (.+)", line)
        if day and event:
            # These partner dinners already have their own organizer feed.
            if re.search(r'от проекта [«"]Истории за столом[»"]$', event[2], re.I):
                continue
            next_line = lines[index + 1] if index + 1 < len(lines) else ""
            price = next_line if re.fullmatch(r"Стоимость: [\d ]+ ₽", next_line) else None
            slots.append((event[2], f"{day} {event[1]}", price))
    return body, slots


class PalkinAdapter(GastronomyAdapter):
    xml_index = True
    additional_allowed_urls = ("https://www.palkin.ru/tpost/", "https://www.palkin.ru/news-palkin")

    def extract_page(self, html, url):
        return [] if url == self.url else self.extract(html, page_url=url)

    def extra_urls(self, xml):
        from app.ingestion.adapters import LayoutChanged
        if "<!" in xml:
            raise LayoutChanged("Unexpected declarations in the edition sitemap")
        try:
            root = ElementTree.fromstring(xml)
        except ElementTree.ParseError as error:
            raise LayoutChanged("Invalid edition sitemap") from error
        ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
        if root.tag != ns + "urlset":
            raise LayoutChanged("Unexpected edition sitemap format")
        editions = []
        for entry in root.findall(ns + "url"):
            url = entry.findtext(ns + "loc", "")
            updated = entry.findtext(ns + "lastmod", "")
            if re.fullmatch(r"https://palkin\.ru/tpost/[a-z0-9]+-afisha-na-[a-z-]+", url) and re.match(r"20\d{2}-\d{2}-\d{2}T", updated):
                editions.append((updated, url.replace("https://palkin.ru/", "https://www.palkin.ru/", 1)))
        return list(dict.fromkeys(url for _, url in sorted(editions, reverse=True)))[:1]

    def extract(self, html, page_url=None):
        from app.ingestion.adapters import Observation
        from app.normalization.engine import relative_selector
        soup = BeautifulSoup(html, "html.parser")
        card = soup.select_one(self.selector)
        if card is None:
            return checked([])
        body, slots = palkin_slots(card)
        if body is None:
            return checked([])
        locator = relative_selector(soup, body)
        return checked([
            Observation(source_key=f"{title}|{schedule}", title_text=title, schedule_text=schedule,
                        detail_url=page_url or self.url, locators={
                            "scope": relative_selector(soup, card), "title": locator, "schedule": locator,
                            "slot_index": str(index), "category_hint": "tour" if title.startswith("Экскурсия") else "gastronomy",
                        })
            for index, (title, schedule, _) in enumerate(slots)
        ])


GASTRONOMY_ADAPTERS = {
    "palkin": PalkinAdapter("palkin", "https://www.palkin.ru/sitemap-feed-539534659091.xml", ".t-feed__post-popup__content-wrapper"),
    "aiki": AikiAdapter("aiki", "https://aikiterrasa.ru/", ".agenda-modal__list > li"),
    "dacha-shalyapina": GastronomyAdapter(
        "dacha-shalyapina", "https://dachashalyapina.ru/afisha-dlya-vzroslih/",
        ".dacha-afisha__day > .dacha-afisha__events > article.dacha-afisha__event",
    ),
    "metropole-events": GastronomyAdapter("metropole-events", "https://www.metropole-spb.ru/", "li.t688__col"),
    "jurgens": GastronomyAdapter("jurgens", "https://jurgens-spb.ru/events/", ".element-text.text-style-title:has(> time)"),
    "katyusha": GastronomyAdapter("katyusha", "https://ginza.ru/spb/restaurant/katyusha",
                                  '.slider__item:has(a[href^="/spb/event/"])'),
    "tea-studio": GastronomyAdapter("tea-studio", "https://chastudio.ru/teatime", ".row:has(time[itemprop=startDate])"),
    "brusnitsyn-chocolate": GastronomyAdapter(
        "brusnitsyn-chocolate", "https://brusnitsyn.spb.ru/chokolatefest", "#allrecords",
    ),
    **{slug: GastronomyAdapter(slug, url, scope) for slug, (url, scope, _, _) in HOLIDAY_LAYOUTS.items()},
    "maison-rouge": GastronomyAdapter("maison-rouge", "https://maison-rouge.ru/", "#zh07 .v2-ag3__item[data-poster]"),
    "la-vue": GastronomyAdapter("la-vue", "https://la-vue.ru/afisha-events", ".popup__list_in > .popup__item:not(.is-hidden)"),
    "wine-dine": GastronomyAdapter(
        "wine-dine", "https://wineanddine.group/events",
        '.afp-block:not(.afp-block--music) .afp-card[data-active="true"]:is([data-type="tasting"],[data-type="dinner"],[data-type="brunch"])',
    ),
    "culinaryon": GastronomyAdapter("culinaryon", "https://culinaryon.spb.ru/calendar/", "a.classes-list-item[href]"),
    "igra-stolov": GastronomyAdapter("igra-stolov", "https://igra-stolov.ru/kulinarnyemasterklassy", ".t778__col[data-product-lid]"),
    "istorii-za-stolom": GastronomyAdapter("istorii-za-stolom", "https://izastolom.ru/", ".t776__col[data-product-lid]"),
    "cookforia": GastronomyAdapter("cookforia", "https://cookforia.ru/events/", ".events-board__item.item-events-card"),
    "noisy-river": GastronomyAdapter("noisy-river", "https://noisyriver.ru/", ".nr-n-home-calendar-list > li[data-nr-event-id]"),
    "eliseev": GastronomyAdapter("eliseev", "https://eliseevyhrest.ru/", ".event_new > a[href]"),
    "borsch": BorschAdapter("borsch", "https://borsch-studio.ru/sitemap-store.xml", ".t760"),
    "chefs-eatertainment": GastronomyAdapter("chefs-eatertainment", "https://chefs-eatertainment.ru/kulinarnye-master-klassy",
                                           '.t396__artboard:has([field="tn_text_1733220582979"])'),
}
