import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from app.ingestion.additional_adapters import checked, observation
from app.normalization.parsing import MONTH_PATTERN, clean


class NevLibrariesAdapter:
    url = 'https://nevcbs.spb.ru/afisha/'
    version = 'nev-libraries-calendar-v2-images'
    title = 'a[href^="https://nevcbs.spb.ru/afisha/"]'
    day = '[data-id="2b013a7"] .jet-listing-dynamic-field__content'
    time = '[data-id="01a42f7"] .jet-listing-dynamic-field__content'

    def schedule(self, scope):
        days, times = scope.select(self.day), scope.select(self.time)
        if len(days) != 1 or len(times) != 1:
            return None
        day = clean(days[0].get_text(' ', strip=True))
        clock = clean(times[0].get_text(' ', strip=True))
        if re.fullmatch(rf'\d{{1,2}} {MONTH_PATTERN}(?: 20\d{{2}})?',day,re.I) and re.fullmatch(
            r'(?:[01]?\d|2[0-3]):[0-5]\d',clock
        ):
            return f'{day} {clock}'
        return None

    def extract(self, html):
        from app.normalization.engine import relative_selector

        soup = BeautifulSoup(html, 'html.parser')
        items = {}
        for scope in soup.select('.jet-listing-grid__item[data-post-id]'):
            titles = scope.select(self.title)
            schedule = self.schedule(scope)
            if len(titles) != 1 or not schedule:
                continue
            detail = titles[0]['href']
            if urlsplit(detail).path == '/afisha/' or not titles[0].get_text(strip=True):
                continue
            key = detail
            item = observation(scope,key=key,base=self.url,scope=relative_selector(soup,scope),
                               title=self.title,schedule=self.day,detail=detail)
            item.schedule_text = schedule
            items.setdefault(key,item)
        return checked(list(items.values()))
