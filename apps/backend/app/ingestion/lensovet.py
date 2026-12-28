import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Comment

from app.ingestion.additional_adapters import checked, observation
from app.normalization.parsing import clean, parse_schedule


class LensovetAdapter:
    url = 'https://lensov-theatre.spb.ru/afisha/'
    additional_allowed_urls = (url,)
    allow_mislabeled_robots = True
    version = 'lensovet-calendar-v2-images'
    title = '.js-feed-post-title > a[href]'
    date = '.js-feed-post-date'

    def extra_urls(self, html):
        # The current month's archive repeats some sessions. Stable keys merge them.
        soup = BeautifulSoup(html, 'html.parser')
        return sorted({urljoin(self.url,a['href']) for a in soup.select('nav.secondaryNav a[href]')
                       if re.fullmatch(r'/afisha/20\d{2}/(?:0[1-9]|1[0-2])/',a['href'])})

    @staticmethod
    def schedule(node):
        dates = [str(c).strip() for c in node.find_all(string=lambda v:isinstance(v, Comment))
                 if re.fullmatch(r'20\d{2}-\d{2}-\d{2}', str(c).strip())]
        clock = node.select_one('span')
        if len(dates) != 1 or not clock or not re.fullmatch(r'\d{1,2}:\d{2}',clean(clock.get_text())):
            return None
        year,month,day=dates[0].split('-')
        value=f'{day}.{month}.{year} {clean(clock.get_text())}'
        parse_schedule(value)
        return value

    def extract_page(self, html, url):
        from app.normalization.engine import relative_selector
        soup=BeautifulSoup(html,'html.parser')
        items={}
        for card in soup.select('.t-feed__textwrapper:has(.js-feed-post-date)'):
            title=card.select_one(self.title)
            if not title:
                continue
            link=urlsplit(urljoin(self.url,title['href']))
            if link.netloc!='lensov-theatre.spb.ru' or not link.path.startswith('/repertoire/'):
                continue
            schedule=self.schedule(card.select_one(self.date))
            if not schedule:
                continue
            detail='https://lensov-theatre.spb.ru'+link.path
            key=f'{detail}|{schedule}'
            item=observation(card,key=key,base=self.url,scope=relative_selector(soup,card),
                title=self.title,schedule=self.date,detail=detail)
            from app.ingestion.images import event_image
            # The legacy page has malformed wrapper tags. Associate a poster only
            # when this is the next event text after that exact poster.
            item.locators.pop('image_url', None)
            item.locators.pop('image', None)
            poster = card.find_previous(class_='js-feed-post-image')
            if poster is not None and poster.find_next(class_='t-feed__textwrapper') is card:
                item.locators.update(event_image(poster, self.url))
            item.schedule_text=schedule
            item.locators['category_hint']='theatre'
            items.setdefault(key,item)
        return checked(list(items.values()))

    def extract(self, html):
        return self.extract_page(html, self.url)
