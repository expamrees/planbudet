from urllib.parse import urljoin
import re
import json
from bs4 import BeautifulSoup
from pydantic import Field
from app.schemas import StrictModel
from app.ingestion.images import event_image


class Observation(StrictModel):
    source_key: str = Field(min_length=1)
    title_text: str = Field(min_length=1)
    schedule_text: str | None = None
    detail_url: str | None = None
    locators: dict[str, str]


class LayoutChanged(ValueError):
    pass


class PosterOnlySchedule(LayoutChanged):
    pass


class LevashovskyAdapter:
    version = "levashovsky-popup-v2-images"
    url = "https://levashovsky.ru/afisha"

    def extract(self, html: str) -> list[Observation]:
        soup = BeautifulSoup(html, "html.parser")
        result = []
        seen = set()
        for popup in soup.select('.t-popup[data-tooltip-hook^="#popup:"]'):
            key = popup["data-tooltip-hook"]
            title = popup.select_one(".t390__title")
            schedule = popup.select_one(".t390__uptitle")
            if title is None or schedule is None or not title.get_text(strip=True):
                raise LayoutChanged("Expected popup title and schedule")
            if key in seen:
                raise LayoutChanged("Duplicate popup identity; manual review required")
            seen.add(key)
            selector = f'[data-tooltip-hook="{key}"]'
            result.append(Observation(source_key=key, title_text=title.get_text(" ", strip=True),
                                      schedule_text=schedule.get_text(" ", strip=True) or None,
                                      detail_url=self.url + key,
                                      locators={"title":selector+" .t390__title", "schedule":selector+" .t390__uptitle", **event_image(popup,self.url)}))
        if not result:
            raise LayoutChanged("No supported popup cards; do not interpret as an empty calendar")
        return result


class ThirdPlaceAdapter:
    version = "third-place-events-v2-images"
    url = "https://third.place/"

    def extract(self, html: str) -> list[Observation]:
        soup = BeautifulSoup(html, "html.parser")
        # Current markup: only cards inside the explicit events section are eligible.
        section = soup.select_one('section#vb-q3r')
        if section is None:
            anchor = soup.select_one('[name="events"]')
            section = anchor.find_parent("div", class_="r") if anchor else None
        if section is None:
            raise LayoutChanged("Events section not found; do not collect bar/foundation marketing cards")
        result = []
        seen = set()
        for content in section.select(".vb-q3r__content"):
            title = content.select_one("h3.vb-q3r__title")
            link = content.select_one("a.vb-q3r__btn[href]")
            descriptions = content.select(".vb-q3r__desc")
            if title is None or link is None or not descriptions:
                raise LayoutChanged("Incomplete event card")
            schedule=descriptions[-1].get_text(" ",strip=True)
            if not re.search(r"\b\d{1,2}\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)\b",schedule,re.I):
                continue  # The same carousel also contains foundation/bar promotions.
            url = urljoin(self.url, link["href"])
            if url in seen:
                raise LayoutChanged("Ambiguous duplicate event link")
            seen.add(url)
            selector='#vb-q3r .vb-q3r__content:has(a[href='+json.dumps(link['href'])+'])'
            result.append(Observation(source_key=url, title_text=title.get_text(" ",strip=True),
                                      schedule_text=schedule,
                                      detail_url=url,
                                      locators={"title":selector+" .vb-q3r__title", "schedule":selector+" .vb-q3r__desc:last-of-type", **event_image(content.find_parent('article') or content,self.url)}))
        if not result:
            raise LayoutChanged("No events in supported section")
        return result


class VokzalAdapter:
    version = 'vokzal-cards-v2-detail-time'
    optional_detail_pages = True
    url = 'https://vokzal1853.ru/events/events/'
    additional_allowed_urls = ('https://vokzal1853.ru/events/',)
    detail_scope = '.event-page_event'
    detail_title = 'h1.layout__title'
    detail_date = '.event-page__right .event-page__title'
    detail_time = '.event-page__right .event-page__info-item_time'
    tournament_time = '.event-page__text'

    @staticmethod
    def detail_schedule(date: str, clock: str) -> str | None:
        match = re.fullmatch(r'(\d{2}\.\d{2}\.20\d{2})(?:,\s*[А-Яа-яЁё]+)?', date)
        if match and re.fullmatch(r'(?:[01]?\d|2[0-3]):[0-5]\d', clock):
            return f'{match[1]} {clock}'
        return None

    @classmethod
    def detail_clock(cls, scope):
        from app.normalization.parsing import clean

        times = scope.select(cls.detail_time)
        if len(times) == 1:
            quote = clean(times[0].get_text(' ', strip=True))
            return cls.detail_time, quote, quote
        descriptions = scope.select(cls.tournament_time)
        if not times and len(descriptions) == 1:
            value = clean(descriptions[0].get_text(' ', strip=True))
            matches = list(re.finditer(r'\bтурнирную часть \((\d{1,2}:\d{2})\s*[-–—]\s*\d{1,2}:\d{2}\)', value, re.I))
            if len(matches) == 1:
                return cls.tournament_time, matches[0][1], matches[0][0]
        return None

    def extra_urls(self, html: str) -> list[str]:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from app.normalization.parsing import clean

        today = datetime.now(ZoneInfo('Europe/Moscow')).date()
        upcoming = []
        for item in self.extract(html):
            schedule = clean(item.schedule_text or '')
            if not re.fullmatch(r'\d{2}\.\d{2}\.20\d{2}', schedule):
                continue
            try:
                day = datetime.strptime(schedule, '%d.%m.%Y').date()
            except ValueError:
                continue
            if day >= today:
                upcoming.append((day, item.detail_url))
        return [url for _, url in sorted(upcoming)[:10]]

    def extract_page(self, html: str, url: str) -> list[Observation]:
        if url == self.url:
            return self.extract(html)
        soup = BeautifulSoup(html, 'html.parser')
        scope, title = soup.select_one(self.detail_scope), soup.select_one(self.detail_title)
        if scope is None or title is None:
            return []
        dates = scope.select(self.detail_date)
        clock = self.detail_clock(scope)
        if len(dates) != 1 or not clock:
            return []
        from app.normalization.parsing import clean
        time_locator, start, _ = clock
        schedule = self.detail_schedule(clean(dates[0].get_text(' ', strip=True)), start)
        if not schedule or not clean(title.get_text(' ', strip=True)):
            return []
        return [Observation(source_key=url, title_text=title.get_text(' ', strip=True),
            schedule_text=schedule, detail_url=url, locators={'title':self.detail_title, 'schedule':self.detail_date,
                'schedule_time':time_locator, **event_image(scope,self.url)})]

    def extract(self, html: str) -> list[Observation]:
        result=[];seen=set()
        for card in BeautifulSoup(html,'html.parser').select('.event-block'):
            title=card.select_one('a.event-block__title[href]')
            schedule=card.select_one('.event-block__info-row_date')
            if title is None or schedule is None or not title.get_text(strip=True) or not schedule.get_text(strip=True):
                raise LayoutChanged('Incomplete Vokzal event card')
            url=urljoin(self.url,title['href'])
            if not url.startswith('https://vokzal1853.ru/events/') or url in seen:
                raise LayoutChanged('Unexpected or duplicate Vokzal event identity')
            seen.add(url)
            selector='.event-block:has(a.event-block__title[href='+json.dumps(title['href'])+'])'
            result.append(Observation(source_key=url,title_text=title.get_text(' ',strip=True),
                schedule_text=schedule.get_text(' ',strip=True),detail_url=url,
                locators={'title':selector+' .event-block__title','schedule':selector+' .event-block__info-row_date',
                          **event_image(card,self.url)}))
        if not result:raise LayoutChanged('No supported Vokzal event cards')
        return result


class TheatreMuseumAdapter:
    version='theatremuseum-cards-v1-images'
    url='https://theatremuseum.ru/event'

    def extract(self,html: str) -> list[Observation]:
        result=[];seen=set()
        for card in BeautifulSoup(html,'html.parser').select('.event_item'):
            title=card.select_one('.e_info > a[href]')
            schedule=card.select_one('.event_period')
            if title is None or schedule is None or not title.get_text(strip=True) or not schedule.get_text(strip=True):
                raise LayoutChanged('Incomplete theatre museum event')
            url=urljoin(self.url,title['href'])
            if not url.startswith('https://theatremuseum.ru/event/') or url in seen:
                raise LayoutChanged('Unexpected or duplicate theatre museum event')
            seen.add(url)
            selector='.event_item:has(a[href='+json.dumps(title['href'])+'])'
            result.append(Observation(source_key=url,title_text=title.get_text(' ',strip=True),
                schedule_text=schedule.get_text(' ',strip=True),detail_url=url,
                locators={'title':selector+' .e_info > a:first-child','schedule':selector+' .event_period',
                          **event_image(card,self.url)}))
        if not result:raise LayoutChanged('No supported theatre museum event cards')
        return result


ADAPTERS = {"levashovsky": LevashovskyAdapter(), "third-place": ThirdPlaceAdapter(),
            'vokzal1853':VokzalAdapter(),'theatremuseum':TheatreMuseumAdapter()}
from app.ingestion.additional_adapters import EXTRA_ADAPTERS
ADAPTERS.update(EXTRA_ADAPTERS)
from app.ingestion.venue_adapters import VENUE_ADAPTERS
ADAPTERS.update(VENUE_ADAPTERS)
from app.ingestion.music_adapters import MUSIC_ADAPTERS
ADAPTERS.update(MUSIC_ADAPTERS)
from app.ingestion.club_adapters import CLUB_ADAPTERS
ADAPTERS.update(CLUB_ADAPTERS)
from app.ingestion.leisure_adapters import LEISURE_ADAPTERS
ADAPTERS.update(LEISURE_ADAPTERS)
from app.ingestion.city_adapters import CITY_ADAPTERS
ADAPTERS.update(CITY_ADAPTERS)
from app.ingestion.gastronomy_adapters import GASTRONOMY_ADAPTERS
ADAPTERS.update(GASTRONOMY_ADAPTERS)
from app.ingestion.gelmino import GelminoAdapter
ADAPTERS["jelmino"] = GelminoAdapter()
from app.ingestion.business_adapters import BUSINESS_ADAPTERS
ADAPTERS.update(BUSINESS_ADAPTERS)
from app.ingestion.a2 import A2Adapter
ADAPTERS["a2"] = A2Adapter()
from app.ingestion.mikhailovsky import MikhailovskyAdapter
ADAPTERS["mikhailovsky"] = MikhailovskyAdapter()
from app.ingestion.lensovet import LensovetAdapter
ADAPTERS["lensovet"] = LensovetAdapter()
from app.ingestion.nev_libraries import NevLibrariesAdapter
ADAPTERS["nev-libraries"] = NevLibrariesAdapter()
from app.ingestion.petroconcert import PetroconcertAdapter
ADAPTERS["petroconcert"] = PetroconcertAdapter()
