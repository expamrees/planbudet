import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.ingestion.additional_adapters import checked, observation
from app.normalization.parsing import MONTH_PATTERN, clean


class PetroconcertAdapter:
    url = 'https://petroconcert.spb.ru/afisha'
    version = 'petroconcert-calendar-v1'
    title = '.text-data .title a[href]'
    date = '.main-params .date .num'
    clock = '.main-params .time .str'

    @classmethod
    def schedule(cls, card):
        dates, times = card.select(cls.date), card.select(cls.clock)
        if len(dates) != 1 or len(times) != 1:
            return None
        date = clean(dates[0].get_text(' ', strip=True))
        time = clean(times[0].get_text(' ', strip=True))
        day = re.fullmatch(rf'(\d{{1,2}} {MONTH_PATTERN}), (20\d{{2}})', date, re.I)
        if day and re.fullmatch(r'(?:[01]?\d|2[0-3]):[0-5]\d', time):
            return f'{day[1]} {day[2]} {time}'
        return None

    def extract(self, html):
        from app.normalization.engine import relative_selector

        soup = BeautifulSoup(html, 'html.parser')
        items = {}
        for card in soup.select('li.fw.actual'):
            titles = card.select(self.title)
            schedule = self.schedule(card)
            if len(titles) != 1 or not schedule:
                continue
            link = titles[0]['href']
            if not re.fullmatch(r'/afisha/[a-z0-9-]+/?', link):
                continue
            url = urljoin(self.url, link)
            item = observation(card, key=url, base=self.url, scope=relative_selector(soup, card),
                               title=self.title, schedule=self.date, detail=url)
            item.schedule_text = schedule
            items.setdefault(url, item)
        return checked(list(items.values()))
