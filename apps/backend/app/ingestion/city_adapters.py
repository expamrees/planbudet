"""Reviewed public city calendars."""
import json
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.ingestion.additional_adapters import checked, observation
from app.ingestion.images import event_image
from app.normalization.parsing import clean


class VisitPetersburgAdapter:
    url = 'https://visit-petersburg.ru/event/'
    version = 'visit-petersburg-listing-v1'
    discovery_only = True

    def extract(self, html):
        items = []
        for card in BeautifulSoup(html, 'html.parser').select('a.sight_block[id][href^="/event/"]'):
            title = card.select_one('.item__title')
            schedule = card.select_one('.item__date > span')
            if not title or not schedule or not clean(title.get_text(' ', strip=True)):
                continue
            if not re.fullmatch(r'\d{2}\.\d{2}\.20\d{2}(?:\s*[–—-]\s*\d{2}\.\d{2}\.20\d{2})?',
                                clean(schedule.get_text(' ', strip=True))):
                continue
            detail = urljoin(self.url, card['href'])
            items.append(observation(card, key=detail, base=self.url,
                scope='a.sight_block[id='+json.dumps(card['id'])+']',
                title='.item__title', schedule='.item__date > span', detail=detail))
        return checked(items)


def discovery_link(card, title_selector, base):
    from app.ingestion.adapters import Observation

    title = card.select_one(title_selector)
    if not title or not clean(title.get_text(' ', strip=True)):
        return None
    detail = urljoin(base, card['href'])
    return Observation(source_key=detail, title_text=clean(title.get_text(' ', strip=True)),
        detail_url=detail, locators={
            'title': 'a[href='+json.dumps(card['href'])+'] '+title_selector,
            **event_image(card,base),
        })


class CultureCalendarAdapter:
    url = 'https://spbcult.ru/events/kalendar-sobytiy/'
    version = 'spbcult-discovery-v1'
    discovery_only = True

    def extract(self, html):
        # The card date is the article date. Keep the title as printed.
        cards = BeautifulSoup(html,'html.parser').select('a.card.card--md[id][href^="/events/kalendar-sobytiy/"]')
        return checked([item for card in cards if (item:=discovery_link(card,'.card__title',self.url))])


class CityAnnouncementsAdapter:
    url = 'https://www.gov.spb.ru/press/governor/'
    version = 'city-program-watch-v1'
    discovery_only = True
    city_topics = re.compile(r'новогодн|рождествен|зажж[её]тся|салют|фейерверк|субботник|светов\w+ проекц|д[её]нь города',re.I)

    def extract(self, html):
        from app.ingestion.adapters import LayoutChanged

        cards = BeautifulSoup(html,'html.parser').select('a.news_object-list__title[href^="/press/governor/"]')
        if not cards:
            raise LayoutChanged('No city press listings')
        return [item for card in cards
                if re.fullmatch(r'/press/governor/\d+/',card['href'])
                and (item:=discovery_link(card,'.object-list__title',self.url))
                and self.city_topics.search(item.title_text)]


class RoerichSitarAdapter:
    url = 'https://roerich.spb.ru/event/xix_mezhdunarodnyy_festival_sitar_v_peterburge_2026'
    version = 'roerich-sitar-festival-v1'
    max_crawl_delay = 75

    def extract(self, html):
        from app.ingestion.adapters import LayoutChanged

        cards = BeautifulSoup(html,'html.parser').select('.news-main:has(h1.news-title):has(.news-date)')
        if len(cards)!=1:
            raise LayoutChanged('Expected one organizer festival announcement')
        card=cards[0]
        title=clean(card.select_one('h1.news-title').get_text(' ',strip=True))
        dates=clean(card.select_one('.news-date').get_text(' ',strip=True))
        if 'Ситар в Петербурге' not in title or not re.fullmatch(r'\d{2}\.\d{2}\.2026\s*[–—-]\s*\d{2}\.\d{2}\.2026',dates):
            raise LayoutChanged('Unexpected festival title or range')
        item=observation(card,key=self.url,base=self.url,scope='.news-main',title='h1.news-title',
                         schedule='.news-date',detail=self.url)
        item.locators['category_hint']='festival'
        return [item]


CITY_ADAPTERS = {
    'visit-petersburg': VisitPetersburgAdapter(),
    'spbcult': CultureCalendarAdapter(),
    'city-new-year': CityAnnouncementsAdapter(),
    'roerich-sitar': RoerichSitarAdapter(),
}
