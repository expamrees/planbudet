"""Public, dated events with evidence scoped to one listing card."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import re
from typing import TYPE_CHECKING
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from app.ingestion.images import event_image
from app.normalization.parsing import MONTHS, MONTH_PATTERN, ParseBlocked, clean, parse_schedule

if TYPE_CHECKING:
    from app.ingestion.adapters import Observation

LPM_DUPLICATE_PATHS = frozenset({
    '/barkamp_pitch_2026',  # Published with the time and registration by Tочка кипения.
    '/ai-instrument',  # Its registration leads to tboil.spb.ru/events/actual/255959/.
})
JACOBSON_LOCAL_VENUES = frozenset({
    'Александринский театр',
    'Большой драматический театр имени Г.А. Товстоногова',
})
JACOBSON_MONTH = re.compile(r"activeTab === '(20\d{2})-(\d{2})'")


def jacobson_month(node):
    for parent in node.parents:
        match = JACOBSON_MONTH.search(parent.get(':class', ''))
        if match:
            return parent, match
    return None, None


def jacobson_schedule(node, value: str) -> str:
    _, tab = jacobson_month(node)
    date_time = re.fullmatch(rf'(\d{{1,2}}) ({MONTH_PATTERN}) (\d{{1,2}}:\d{{2}})', value, re.I)
    if not tab or not date_time or MONTHS[date_time[2].lower()] != int(tab[2]):
        return ''
    return f'{date_time[1]} {date_time[2]} {tab[1]} {date_time[3]}'


def business_schedule(value: str) -> str:
    value = clean(value)
    value = re.sub(r'\s+года\s+Начало концерта:\s*', ' ', value, flags=re.I)
    value = re.sub(r'(?:,|\s+в)\s+(?=\d{1,2}:\d{2})', ' ', value)
    value = re.sub(r'(?<=:\d\d)\s*[-–—]\s*(?=\d{1,2}:\d{2}$)', ' - ', value)
    value = re.sub(r'\s+·\s+Санкт-Петербург$', '', value, flags=re.I)
    value = re.sub(r'^(?:понедельник|вторник|среда|четверг|пятница|суббота|воскресенье) ', '', value, flags=re.I)
    shared = re.fullmatch(rf'(\d{{1,2}})\s*[-–—]\s*(\d{{1,2}})\s+({MONTH_PATTERN}\s+20\d{{2}})(?: г\.?)?', value, re.I)
    if shared:
        return f'{shared[1]} {shared[3]} — {shared[2]} {shared[3]}'
    return value


def listing_fields(slug: str, title: str, schedule: str, date_hint: str = '') -> tuple[str, str]:
    if slug == 'summertime-swing':
        name, separator, date_text = schedule.rpartition(' | ')
        if separator and re.fullmatch(r'\d{2}\.\d{2}\.20\d{2}', date_text):
            return name, date_text
        return title, ''
    if slug == 'lets-dance':
        parts = schedule.split(' · ')
        if len(parts) == 3 and re.fullmatch(rf'\d{{1,2}} {MONTH_PATTERN}(?: 20\d{{2}})?', parts[1], re.I):
            clock = re.fullmatch(r'(\d{1,2}:\d{2})\s*[-–—]\s*(\d{1,2}:\d{2})', parts[2])
            if clock:
                return parts[0], f'{parts[1]} {clock[1]} — {parts[1]} {clock[2]}'
        return title, ''
    if slug == 'myasnikov-mansion':
        category, _, timing = schedule.partition(' — ')
        match = re.fullmatch(rf'(\d{{1,2}} {MONTH_PATTERN}) в (\d{{1,2}}:\d{{2}})', timing, re.I)
        if category != 'Балет' or not match or not re.fullmatch(r'20\d{2}-\d{2}-\d{2}', date_hint):
            return title, ''
        normalized = f'{match[1]} {date_hint[:4]} {match[2]}'
        try:
            if parse_schedule(normalized)['starts_on'].isoformat() == date_hint:
                return title, normalized
        except ParseBlocked:
            pass
        return title, ''
    return title, schedule


@dataclass(frozen=True)
class BusinessAdapter:
    url: str
    cards: str
    title: str
    schedule: str
    link: str | None = None
    time: str | None = None
    require_spb: bool = False
    filter_topics: bool = False
    category_hint: str | None = 'business'
    current_only: bool = False
    slug: str = ''
    city_selector: str | None = None
    allow_missing_robots: bool = False
    version = 'business-public-cards-v2'

    def extract(self, html: str) -> list[Observation]:
        from app.ingestion.adapters import LayoutChanged, Observation
        from app.normalization.engine import relative_selector

        soup = BeautifulSoup(html, 'html.parser')
        cards = soup.select(self.cards)
        if not cards:
            if self.slug == 'summertime-swing' and soup.select_one(
                '[data-block="future"] p:-soup-contains("Ожидайте анонса")'
            ):
                return []
            raise LayoutChanged('No supported business event cards')
        items = []
        seen = set()
        today = datetime.now(ZoneInfo('Europe/Moscow')).date()
        for card in cards:
            titles, schedules = card.select(self.title), card.select(self.schedule)
            if len(titles) != 1 or len(schedules) != 1:
                continue
            title, schedule = titles[0], schedules[0]
            title_text = clean(title.get_text(' ', strip=True))
            schedule_text = clean(schedule.get_text(' ', strip=True))
            time_nodes = card.select(self.time) if self.time else []
            time_evidence = {}
            if self.time:
                if len(time_nodes) != 1:
                    continue
                schedule_text += ' ' + clean(time_nodes[0].get_text(' ', strip=True))
                time_evidence['schedule_time'] = relative_selector(soup, time_nodes[0])
            if self.require_spb and 'санкт-петербург' not in card.get_text(' ', strip=True).casefold():
                continue
            if self.city_selector:
                city = card.select_one(self.city_selector)
                allowed = JACOBSON_LOCAL_VENUES if self.slug == 'jacobson-ballet' else {'Россия, Санкт-Петербург'}
                if not city or clean(city.get_text(' ', strip=True)) not in allowed:
                    continue
            if self.slug == 'jacobson-ballet':
                schedule_text = jacobson_schedule(schedule, schedule_text)
            if self.slug == 'eifman-ballet':
                if 'юный хореограф' in title_text.casefold():
                    continue  # The Academy publishes this same gala as the host venue.
                schedule_text = eifman_schedule(schedule)
            if self.filter_topics and not re.search(r'баркемп|стартап|питч|сколково|инвестиционная упаковка', title_text, re.I):
                continue
            if not title_text or re.search(r'металл[\s‑–-]*экспо', title_text, re.I):
                continue
            title_text, schedule_text = listing_fields(self.slug, title_text, schedule_text, card.get('data-date', ''))
            if not title_text or not schedule_text:
                continue
            try:
                dates = parse_schedule(business_schedule(schedule_text), default_year=2026)
            except ParseBlocked:
                continue
            if self.current_only and (dates['ends_on'] or dates['starts_on']) < today:
                continue
            link = card.select_one(self.link) if self.link else card
            detail = urljoin(self.url, link.get('href', self.url)) if link else self.url
            if urlsplit(detail).netloc != urlsplit(self.url).netloc or urlsplit(detail).scheme != 'https':
                continue
            if self.filter_topics and urlsplit(detail).path in LPM_DUPLICATE_PATHS:
                continue
            key = f'{detail}|{schedule_text}' if self.slug == 'myasnikov-mansion' else detail
            if detail == self.url:
                key = f'{detail}|{schedule_text}'
                if self.current_only:
                    key += f'|{title_text}'
            if key in seen:
                continue
            seen.add(key)
            items.append(Observation(source_key=key, title_text=title_text, schedule_text=schedule_text,
                detail_url=detail, locators={'scope': relative_selector(soup, card), 'title': relative_selector(soup, title),
                    'schedule': relative_selector(soup, schedule),
                    **({'category_hint': self.category_hint} if self.category_hint else {}),
                    **time_evidence, **event_image(card, self.url)}))
        return items


BUSINESS_ADAPTERS = {
    'lpm-business': BusinessAdapter('https://lpmtech.ru/', 'a.swiper-slide.event', '.title-event', '.date-publish', filter_topics=True),
    'infostart-events': BusinessAdapter('https://infostart.ru/event/about/', 'section.wrapper', 'h2.display-4',
        'div:has(> h4:-soup-contains("Дата проведения")) > p.mb-0', 'a[href*="/event/"]', require_spb=True),
    'business-proryv': BusinessAdapter('https://sreda.biz-day.ru/', 'section.hero-bill', 'h1',
        'dl > div:has(> dt:-soup-contains("Когда")) > dd'),
    'dp-pr': BusinessAdapter('https://pr.dp.ru/', '#rec4492633701', '[field="tn_text_175801836555589000"]',
        '[field="tn_text_1791200155626000002"]', time='[field="tn_text_1791200145730"]'),
    'travel-hub': BusinessAdapter('https://spbth.ru/', '#rec3586676401', '[field="tn_text_1789393229227000001"]',
        '[field="tn_text_1787924967872000001"]', require_spb=True),
    'b2b-community': BusinessAdapter('https://b2b-community.ru/konfa', '#konfa-page section.hero', 'h1',
        '.hero-facts > div:has(> dt:-soup-contains("Когда")) > dd', require_spb=True),
    'raketa-networking': BusinessAdapter('https://networking-raketa.ru/', 'h1.text-style-title',
        ':scope > span:first-of-type', ':scope > span + br + br + span span[style*="font-size"]'),
    'theatre-library': BusinessAdapter('https://sptl.spb.ru/afisha', '.t523__row',
        '.t523__persname', '.t523__time', category_hint=None, current_only=True),
    'myasnikov-mansion': BusinessAdapter('https://osobnyak-myasnikova.ru/afisha/',
        '.content__card[data-date]',
        '.content__card-title a', '.content__card-subtitle', '.content__card-title a',
        category_hint='theatre', current_only=True, slug='myasnikov-mansion'),
    'lets-dance': BusinessAdapter('https://letsdancestudios.ru/', '#rec4178265101',
        '[field="tn_text_1790241926448000004"]', '[field="tn_text_1790241926448000004"]',
        category_hint='workshop', current_only=True, slug='lets-dance'),
    'summertime-swing': BusinessAdapter('https://summertimeswing.com/parties',
        '[data-block="future"] a:has(.party-info)', '.party-info > strong',
        '.party-info > strong', category_hint='dance', current_only=True, slug='summertime-swing'),
    'eifman-academy': BusinessAdapter('https://theatre.eifmanacademy.ru/',
        '.col[data-frontendeditor="content"]:has(> h1:-soup-contains("АФИША"))',
        ':scope > p:has(> strong)', ':scope > p:first-of-type',
        time=':scope > p:-soup-contains("Начало концерта:")', category_hint='show', current_only=True, allow_missing_robots=True),
    'eifman-ballet': BusinessAdapter('https://eifmanballet.com/ru/tickets',
        'div[class^="styles_card__"]:has(> h4[class^="styles_card__title"])',
        'h4[class^="styles_card__title"]', 'time[class^="styles_cardTicketsPage__time"]',
        category_hint='theatre', current_only=True, slug='eifman-ballet',
        city_selector='p[class^="styles_card__city"]', allow_missing_robots=True),
    'jacobson-ballet': BusinessAdapter('https://www.yacobsonballet.ru/afisha',
        '.afisha-card', '.afisha-card__title', '.relative.inline-flex.justify-between > div:first-child',
        'a.afisha-card__overlay', time='.relative.inline-flex.justify-between > div:nth-child(2)',
        category_hint='theatre', current_only=True, slug='jacobson-ballet',
        city_selector='div:has(> .afisha-card__title) + div'),
}


def eifman_schedule(node) -> str:
    try:
        moment = datetime.fromisoformat(node.get('datetime', ''))
    except ValueError:
        return ''
    if moment.utcoffset() != ZoneInfo('Europe/Moscow').utcoffset(moment):
        return ''
    if moment.strftime('%H:%M') != clean(node.get_text(' ', strip=True)):
        return ''
    return moment.strftime('%d.%m.%Y %H:%M')
