"""A2 archive is sorted from older to newer events."""
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.ingestion.adapters import LayoutChanged, Observation
from app.ingestion.images import event_image
from app.normalization.parsing import ParseBlocked, clean, parse_schedule


class A2Adapter:
    url = 'https://a2.fm/arhiv-meropriyatiy'
    archive_query = url + '?page='
    event_prefix = 'https://a2.fm/events/'
    additional_allowed_urls = (archive_query, event_prefix)
    version = 'a2-archive-v1'
    scope = '.event-header'
    title = '.event-header__title'
    date = '.event-date__date span'
    clock = '.event-date__time span'

    def archive_number(self, url):
        match = re.fullmatch(re.escape(self.archive_query) + r'([1-9][0-9]{0,5})', url)
        return int(match[1]) if match else None

    def planned_pages(self, html, fetch, today):
        soup = BeautifulSoup(html, 'html.parser')
        last_link = next((a for a in soup.select('nav.pagination a[href]') if a.get_text(strip=True) == '>>'), None)
        page = urljoin(self.url, last_link['href']) if last_link else self.url
        if last_link and not self.archive_number(page):
            raise LayoutChanged('Invalid A2 last-page link')
        seen = set()
        previous_first = None
        for _ in range(30):
            if page != self.url:
                soup = BeautifulSoup(fetch(page), 'html.parser')
            cards = []
            for card in soup.select('a.search-card[href^="/events/"]'):
                date = card.select_one('.search-card__date')
                url = urljoin(self.url, card['href'])
                if not date or not re.fullmatch(re.escape(self.event_prefix) + r'[a-zA-Z0-9_-]+/?', url):
                    raise LayoutChanged('Invalid A2 event card')
                try:
                    day = parse_schedule(clean(date.get_text(' ', strip=True)))['starts_on']
                except ParseBlocked as error:
                    raise LayoutChanged('Invalid A2 archive date') from error
                cards.append((day, url))
            dates = [day for day, _ in cards]
            if not dates or dates != sorted(dates) or (previous_first and dates[-1] > previous_first):
                raise LayoutChanged('Unexpected A2 archive ordering')
            for day, url in cards:
                if day >= today and url not in seen:
                    seen.add(url)
                    yield url
            if dates[-1] < today or page == self.url:
                return
            links = {urljoin(self.url, a['href']) for a in soup.select('nav.pagination a[rel=prev][href]')}
            expected = self.archive_number(page) - 1
            predecessor = self.url if expected == 1 else f'{self.archive_query}{expected}'
            if links != {predecessor}:
                raise LayoutChanged('Invalid A2 previous-page link')
            previous_first = dates[0]
            page = predecessor
        raise LayoutChanged('A2 pagination limit reached')

    @classmethod
    def schedule(cls, scope):
        dates, clocks = scope.select(cls.date), scope.select(cls.clock)
        if len(dates) != 1 or len(clocks) > 1:
            return None
        day = clean(dates[0].get_text(' ', strip=True))
        if not clocks:
            return day
        clock = re.fullmatch(r'((?:[01]?\d|2[0-3]):[0-5]\d)(?: (?:Пн|Вт|Ср|Чт|Пт|Сб|Вс))?',
                             clean(clocks[0].get_text(' ', strip=True)), re.I)
        return f'{day} {clock[1]}' if clock else None

    def extract_page(self, html, url):
        if url == self.url:
            return []
        soup = BeautifulSoup(html, 'html.parser')
        scopes = soup.select(self.scope)
        titles = scopes[0].select(self.title) if len(scopes) == 1 else []
        schedule = self.schedule(scopes[0]) if len(scopes) == 1 else None
        if len(titles) != 1 or not schedule:
            raise LayoutChanged('A2 event schedule missing')
        title = clean(titles[0].get_text(' ', strip=True))
        if re.search(r'\b(?:отмена|отмен[её]н[ао]?)\b', title, re.I):
            return []
        try:
            parse_schedule(schedule)
        except ParseBlocked as error:
            raise LayoutChanged('Invalid A2 event date') from error
        poster = soup.select_one('.event__poster img')
        age = scopes[0].select_one('.event-date__age')
        return [Observation(source_key=url.rstrip('/'), title_text=title, schedule_text=schedule, detail_url=url,
            locators={'scope':self.scope,'title':f'{self.scope} {self.title}',
                      'schedule':f'{self.scope} {self.date}', 'category_hint':'music',
                      **({'age_rating': '18+'} if age and clean(age.get_text(strip=True)) == '18+' else {}),
                      **(event_image(poster, self.url) if poster else {})})]

    def extract(self, html):
        # The archive itself is discovery evidence. Event facts live on detail pages.
        if not BeautifulSoup(html, 'html.parser').select_one('a.search-card[href^="/events/"]'):
            raise LayoutChanged('A2 archive cards missing')
        return []
