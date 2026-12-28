"""Source-specific cards. Keep individual sessions and original quotes intact."""
import json
import re
from datetime import datetime
from urllib.parse import urljoin,urlsplit
from zoneinfo import ZoneInfo
from bs4 import BeautifulSoup
from app.ingestion.images import event_image


def observation(card,*,key,base,scope,title,schedule,detail,image=None):
    from app.ingestion.adapters import Observation,LayoutChanged
    t=card.select_one(title);s=card.select_one(schedule)
    if t is None or s is None or not t.get_text(strip=True) or not s.get_text(strip=True):
        raise LayoutChanged('Incomplete event title/schedule')
    return Observation(source_key=key,title_text=t.get_text(' ',strip=True),schedule_text=s.get_text(' ',strip=True),
        detail_url=detail,locators={'scope':scope,'title':scope+' '+title.removeprefix(':scope '),'schedule':scope+' '+schedule.removeprefix(':scope '),
                                   **event_image(image or card,base)})


def checked(items):
    from app.ingestion.adapters import LayoutChanged
    if not items:raise LayoutChanged('No supported event cards; not an empty calendar')
    if len({i.source_key for i in items})!=len(items):raise LayoutChanged('Duplicate event/session identity')
    return items


class AkhmatovaAdapter:
    url='https://www.akhmatova.spb.ru/afisha'
    version='akhmatova-tilda-v1-images'

    def extract(self,html):
        items=[]
        for card in BeautifulSoup(html,'html.parser').select('.t776__col[data-product-lid]'):
            key=card['data-product-lid'];scope='.t776__col[data-product-lid='+json.dumps(key)+']'
            link=card.select_one('a.js-product-link[href]')
            if link is None:continue
            detail=urljoin(self.url,link['href'])
            if urlsplit(detail).hostname not in {'akhmatova.spb.ru','www.akhmatova.spb.ru'}:continue
            items.append(observation(card,key=key,base=self.url,scope=scope,title='.t776__descr strong',
                schedule='.t776__title',detail=detail))
        return checked(items)


class AlexandrinskyAdapter:
    url='https://alexandrinsky.ru/afisha-i-bilety/'
    version='alexandrinsky-sessions-v1-images'

    def extract(self,html):
        items=[]
        for card in BeautifulSoup(html,'html.parser').select('.box-poster-tickets'):
            # The first list is a shortened mirror. Only the complete list counts.
            for link in card.select('.box-all-dates .repertoire-date-list__item > a[href]'):
                detail=urljoin(self.url,link['href'])
                if urlsplit(detail).hostname!='alexandrinsky.ru':continue
                selector='a[href='+json.dumps(link['href'])+']'
                scope='.box-poster-tickets:has('+selector+')'
                items.append(observation(card,key=detail,base=self.url,scope=scope,title='h4 > a',
                    schedule='.box-all-dates '+selector,detail=detail))
        return checked(items)


class VsmysleAdapter:
    url='https://vsmysle.spb.ru/'
    version='vsmysle-banners-v1-images'

    def extract(self,html):
        items=[]
        for card in BeautifulSoup(html,'html.parser').select('.banners-big__item'):
            link=card.select_one('a.banners-big__title-link[href]')
            if link is None:continue
            detail=urljoin(self.url,link['href'])
            if urlsplit(detail).hostname!='vsmysle.spb.ru' or not urlsplit(detail).path.startswith('/community/afisha/'):continue
            scope='.banners-big__item:has(a.banners-big__title-link[href='+json.dumps(link['href'])+'])'
            items.append(observation(card,key=detail,base=self.url,scope=scope,title='.banners-big__title',
                schedule='h3',detail=detail,image=card.select_one('.banners-big__adaptive-img')))
        return checked(items)


class SpdmAdapter:
    url='https://www.spdm.ru/cfk'
    version='spdm-spb-rows-v1'

    def extract(self,html):
        items=[]
        for row in BeautifulSoup(html,'html.parser').select('table.views-table tbody > tr'):
            city=row.select_one('.kwcity')
            if city is None or city.get_text(' ',strip=True)!='Санкт-Петербург':continue
            link=row.select_one('.views-field-title > a[href]')
            if link is None:continue
            detail=urljoin(self.url,link['href'])
            if urlsplit(detail).hostname!='www.spdm.ru':continue
            scope='table.views-table tr:has(a[href='+json.dumps(link['href'])+'])'
            items.append(observation(row,key=detail,base=self.url,scope=scope,title='.views-field-field-project-of-concert',
                schedule='.kvalldata',detail=detail))
        return checked(items)


class PlanetariumAdapter:
    url='https://planetarium.one/'
    version='planetarium-events-v1-images'

    def extract(self,html):
        items=[]
        for card in BeautifulSoup(html,'html.parser').select('.t853__col'):
            title=card.select_one('.t-card__title[field]');schedule=card.select_one('.t-card__descr')
            if title is None or schedule is None:continue
            link=title.select_one('a[href]')
            if link is None:continue
            key=title['field'];scope='.t853__col:has([field='+json.dumps(key)+'])'
            # Ticket links are retained, never fetched by this adapter.
            detail=urljoin(self.url,link['href'])
            if urlsplit(detail).scheme!='https':continue
            item=observation(card,key=key,base=self.url,scope=scope,title='.t-card__title',
                schedule='.t-card__descr',detail=self.url+('#'+link['id'] if link.get('id') else ''))
            item.locators['ticket_url']=detail
            items.append(item)
        return checked(items)


class NewHollandAdapter:
    url='https://www.newhollandsp.ru/events/all-events/'
    version='new-holland-cards-v2-detail-time'
    additional_allowed_urls=('https://www.newhollandsp.ru/events/',)
    optional_detail_pages=True
    detail_scope='#content'
    detail_date='article .event .date'
    detail_time='article .event .prop.TIME'

    @staticmethod
    def detail_schedule(day, clock):
        if re.fullmatch(r'\d{2}\.\d{2}\.20\d{2}', day) and re.fullmatch(r'(?:[01]?\d|2[0-3]):[0-5]\d', clock):
            return f'{day} {clock}'
        return None

    def extra_urls(self, html):
        from app.normalization.parsing import ParseBlocked, parse_schedule

        today = datetime.now(ZoneInfo('Europe/Moscow')).date()
        upcoming = []
        for item in self.extract(html):
            try:
                slot = parse_schedule(item.schedule_text, default_year=2026)
            except ParseBlocked:
                continue
            if slot['starts_on'] >= today and slot['ends_on'] is None and slot['starts_at'] is None:
                upcoming.append((slot['starts_on'], item.detail_url))
        return [url for _, url in sorted(upcoming)[:10]]

    def extract_page(self, html, url):
        if url == self.url:
            return self.extract(html)
        soup = BeautifulSoup(html, 'html.parser')
        scopes = soup.select(self.detail_scope)
        if len(scopes) != 1:
            return []
        scope = scopes[0]
        titles, dates, times = (scope.select(css) for css in ('h1', self.detail_date, self.detail_time))
        if not (len(titles) == len(dates) == len(times) == 1):
            return []
        schedule = self.detail_schedule(dates[0].get_text(strip=True), times[0].get_text(strip=True))
        if not schedule:
            return []
        item = observation(scope, key=url, base=self.url, scope=self.detail_scope, title='h1',
                           schedule=self.detail_date, detail=url, image=scope.select_one('article .event'))
        item.schedule_text = schedule
        item.locators['schedule_time'] = self.detail_scope + ' ' + self.detail_time
        return [item]

    def extract(self,html):
        items=[]
        for card in BeautifulSoup(html,'html.parser').select('a.event[href]'):
            detail=urljoin(self.url,card['href'])
            if urlsplit(detail).hostname!='www.newhollandsp.ru' or not urlsplit(detail).path.startswith('/events/'):continue
            scope='a.event[href='+json.dumps(card['href'])+']'
            items.append(observation(card,key=detail,base=self.url,scope=scope,title='.event-name',
                schedule='.event-date',detail=detail))
        return checked(items)


class RosphotoAdapter:
    url='https://rosphoto.org/posetitelyam/events/7/'
    version='rosphoto-cards-v1-images'

    def extract(self,html):
        items=[]
        for card in BeautifulSoup(html,'html.parser').select('.archive-events-image'):
            link=card.select_one('.archive-events-caption > a[rel="bookmark"]')
            if link is None:continue
            detail=urljoin(self.url,link['href'])
            if urlsplit(detail).hostname!='rosphoto.org':continue
            scope='.archive-events-image:has(a[href='+json.dumps(link['href'])+'])'
            item=observation(card,key=detail,base=self.url,scope=scope,title='.archive-events-caption > a[rel="bookmark"]',
                schedule='.archive-events-dates',detail=detail)
            label=card.select_one('.archive-events-type')
            if label:
                value=label.get_text(' ',strip=True).lower()
                for word,category in [('выставка','exhibition'),('экскурсия','tour'),('лекция','lecture'),('мастер-класс','workshop')]:
                    if word in value:item.locators['category_hint']=category;break
            items.append(item)
        return checked(items)


class RusmuseumAdapter:
    url='https://rusmuseum.ru/exhibitions/'
    version='rusmuseum-current-spb-v1-images'

    def extract(self,html):
        items=[]
        for card in BeautifulSoup(html,'html.parser').select('.tile.card'):
            heading=card.find_previous('h2')
            # Regional and archive exhibitions are separate sections on this page.
            if heading is None or heading.get_text(' ',strip=True)!='Текущие выставки':continue
            link=card.select_one('a.building[href]')
            if link is None:continue
            detail=urljoin(self.url,link['href'])
            if urlsplit(detail).hostname!='rusmuseum.ru':continue
            scope='.tile.card:has(a.building[href='+json.dumps(link['href'])+'])'
            item=observation(card,key=detail,base=self.url,scope=scope,title='h3.event-title-name',schedule='.event-date',detail=detail)
            item.locators['category_hint']='exhibition';items.append(item)
        return checked(items)


class ErartaAdapter:
    url='https://www.erarta.com/ru/calendar/'
    version='erarta-calendar-v1-images'

    def extract(self,html):
        items=[]
        for card in BeautifulSoup(html,'html.parser').select('li.events__item'):
            link=card.select_one('a.events__item-name[href]')
            promoted=link is None
            if promoted:link=card.select_one('a.events__item-link[href]')
            if link is None:continue
            detail=urljoin(self.url,link['href'])
            if urlsplit(detail).hostname!='www.erarta.com':continue
            scope='li.events__item:has(a[href='+json.dumps(link['href'])+'])'
            item=observation(card,key=detail,base=self.url,scope=scope,title='.events__item-name',
                schedule='.events__item-desc' if promoted else '.events__item-date',detail=detail)
            if not promoted:item.locators['category_hint']='exhibition'
            items.append(item)
        return checked(items)


class ArtmuzaAdapter:
    url='https://artmuza.spb.ru/events/segodnya/'
    version='artmuza-current-v1-images'

    def extract(self,html):
        items=[]
        for card in BeautifulSoup(html,'html.parser').select('.item_box'):
            link=card.select_one('strong a[href]')
            if link is None:continue
            detail=urljoin(self.url,link['href'])
            if urlsplit(detail).hostname!='artmuza.spb.ru':continue
            scope='.item_box:has(a[href='+json.dumps(link['href'])+'])'
            item=observation(card,key=detail,base=self.url,scope=scope,title='strong a',
                schedule='p:has(time)',detail=detail)
            item.locators['category_hint']='exhibition';items.append(item)
        return checked(items)


class TboilAdapter:
    url='https://tboil.spb.ru/events/actual/'
    version='tboil-current-v1-images'
    public_cards_selector='.event_cart .calendar'

    def extract(self,html):
        items=[]
        for card in BeautifulSoup(html,'html.parser').select('.event_cart'):
            link=card.select_one('a.read-more[href]')
            if link is None:continue
            detail=urljoin(self.url,link['href'])
            if urlsplit(detail).hostname!='tboil.spb.ru':continue
            scope='.event_cart:has(a.read-more[href='+json.dumps(link['href'])+'])'
            item=observation(card,key=detail,base=self.url,scope=scope,title='.event-annotation',schedule='.calendar',detail=detail)
            label=card.select_one('.event-type')
            if label:
                for word,category in [('Мастер-класс','workshop'),('Лекция','lecture'),('Встреча','meeting')]:
                    if word in label.get_text():item.locators['category_hint']=category;break
            items.append(item)
        return checked(items)


class PlSpbAdapter:
    url='https://pl.spb.ru/events/'
    version='mayakovsky-events-v2-limit20'

    def extract(self,html):
        items=[]
        for card in BeautifulSoup(html,'html.parser').select('a.events__item[href]')[:20]:
            detail=urljoin(self.url,card['href'])
            if urlsplit(detail).hostname!='pl.spb.ru':continue
            scope='a.events__item[href='+json.dumps(card['href'])+']'
            item=observation(card,key=detail,base=self.url,scope=scope,title='.events__name',schedule='.events__date',detail=detail)
            items.append(item)
        return checked(items)


EXTRA_ADAPTERS={'artmuza':ArtmuzaAdapter(),'tboil':TboilAdapter(),'pl-spb':PlSpbAdapter(),'akhmatova':AkhmatovaAdapter(),'alexandrinsky':AlexandrinskyAdapter(),
    'vsmysle':VsmysleAdapter(),'spdm':SpdmAdapter(),'planetarium-one':PlanetariumAdapter(),
    'new-holland':NewHollandAdapter(),'rosphoto':RosphotoAdapter(),'rusmuseum':RusmuseumAdapter(),'erarta':ErartaAdapter()}
