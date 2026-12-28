"""Public calendars for in-person sports events in Saint Petersburg."""
import json
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.ingestion.additional_adapters import checked, observation
from app.ingestion.extra_stage_adapters import EXTRA_STAGE_ADAPTERS
from app.normalization.parsing import MONTH_PATTERN, clean


class SkaArenaAdapter:
    url='https://skaarena.ru/afisha/'
    version='ska-arena-matches-v1'

    def extract(self,html):
        soup=BeautifulSoup(html,'html.parser')
        items=[]
        for card in soup.select('.ix-list-item[id]:has(.afisha-content-item)'):
            kind=card.select_one('.type-name')
            if kind is None or clean(kind.get_text(' ',strip=True))!='Спорт':
                continue
            link=card.select_one('.img a[href^="/afisha/"]')
            schedule=card.select_one('.date-line .date')
            if not link or not schedule or not schedule.select_one('.time'):
                continue
            scope='.ix-list-item[id='+json.dumps(card['id'])+']'
            detail=urljoin(self.url,link['href'])
            item=observation(card,key=detail,base=self.url,scope=scope,title='.title-desc',
                schedule='.date-line .date',detail=detail)
            item.locators['category_hint']='sport'
            items.append(item)
        return checked(items)


class SportDriveAdapter:
    url='https://sportdrivecompany.ru/zabegi'
    version='sportdrive-running-calendar-v1'

    def extract(self,html):
        soup=BeautifulSoup(html,'html.parser')
        items=[]
        for card in soup.select('a[href^="/zabeg-"]:has(h3), a[href^="/zabeg-"]:has(h2)'):
            title=card.select_one('h3,h2')
            dates=[node for node in card.select('span') if re.fullmatch(
                rf'\d{{1,2}} {MONTH_PATTERN} 20\d{{2}}',clean(node.get_text(' ',strip=True)),re.I)]
            if len(dates)!=1:
                continue
            from app.normalization.engine import relative_selector
            scope='a[href='+json.dumps(card['href'])+']'
            detail=urljoin(self.url,card['href'])
            item=observation(card,key=detail,base=self.url,scope=scope,
                title=':scope > '+relative_selector(card,title),
                schedule=':scope > '+relative_selector(card,dates[0]),detail=detail)
            item.locators['category_hint']='sport'
            items.append(item)
        return checked(items)


class YubileynyAdapter:
    url='https://www.yubi.ru/afisha/'
    version='yubileyny-dated-sports-and-shows-v1'

    def extract(self,html):
        from app.ingestion.adapters import Observation
        from app.ingestion.images import event_image
        from app.normalization.engine import relative_selector

        soup=BeautifulSoup(html,'html.parser')
        items=[]
        for group in soup.select('.item-afisha'):
            day=group.select_one('.item-afisha__aside .aside-afisha__inner')
            if not day:continue
            for card in group.select('.item-afisha__item'):
                badge=card.select_one('.card-afisha__badge[title]')
                link=card.select_one('.card-afisha__link[href^="/afisha/"]')
                title=card.select_one('.card-afisha__title')
                time=card.select_one('.card-afisha__time span')
                if not all((link,title,time)):continue
                kind=badge.get('title') if badge else None
                category='show' if kind=='Шоу' else 'sport' if kind=='Спорт' or '/sport/' in link['href'] else None
                if category is None:continue
                schedule=clean(day.get_text(' ',strip=True))+' '+clean(time.get_text(' ',strip=True))
                detail=urljoin(self.url,link['href'])
                items.append(Observation(source_key=detail+'|'+schedule,title_text=title.get_text(' ',strip=True),
                    schedule_text=schedule,detail_url=detail,locators={
                        'scope':relative_selector(soup,card),'title':relative_selector(soup,title),
                        'schedule':relative_selector(soup,time),'schedule_day':relative_selector(soup,day),
                        'category_hint':category,**event_image(card,self.url),
                    }))
        return checked(items)


class IcePalaceAdapter:
    url='https://newarena.spb.ru/afisha/'
    version='ice-palace-public-calendar-v1'

    def extract(self,html):
        soup=BeautifulSoup(html,'html.parser')
        items=[]
        for card in soup.select('a.cards-wrap__item[id][onclick]'):
            link=re.search(r"window\.location\.href\s*=\s*'(/afisha/[\w%/-]+/)'",card['onclick'])
            if not link or not card.select_one('.cards-wrap-item-time__time'):continue
            schedule=clean(card.select_one('.cards-wrap-item__time').get_text(' ',strip=True))
            detail=urljoin(self.url,link[1])
            scope='a.cards-wrap__item[id='+json.dumps(card['id'])+']'
            items.append(observation(card,key=detail+'|'+schedule,base=self.url,scope=scope,title='.cards-wrap-item__title',
                schedule='.cards-wrap-item__time',detail=detail,image=card.select_one('.cards-wrap-item__img')))
        return checked(items)


class PushkinMarathonAdapter:
    url = 'https://pushkin-run.ru/pushkin-spb-2027'
    version = 'pushkin-marathon-official-date-v1'

    def extract(self, html):
        soup = BeautifulSoup(html, 'html.parser')
        scope = soup.select_one('#allrecords')
        if scope is None:
            return checked([])
        title = '#rec4145644001 h1'
        schedule = '#rec4145645601 [data-elem-id="1722293038761"] strong'
        dates = scope.select(schedule)
        if len(dates) != 1 or not re.fullmatch(
            rf'утро воскресенья \d{{1,2}} {MONTH_PATTERN} 20\d{{2}} года\.',
            clean(dates[0].get_text(' ', strip=True)), re.I,
        ) or not scope.select_one(title):
            return checked([])
        item = observation(scope, key=self.url, base=self.url, scope='#allrecords',
            title=title, schedule=schedule, detail=self.url)
        item.locators.pop('image', None)
        item.locators.pop('image_url', None)
        item.locators['category_hint'] = 'sport'
        return checked([item])


class ZenitVolleyballAdapter:
    url = 'https://vczenit.ru/club-news/02-11-2026-bilety-na-domashnie-matchi-dekabrya-uzhe-v-prodazhe/'
    version = 'vc-zenit-home-december-v1'
    scope = 'article#post-73409 .entry-content'
    fixture_patterns = {
        'belogore': ('Белогорье', r'против белгородской команды, встреча начнется'),
        'kuzbass': ('Кузбасс', r'Матч против «Кузбасса» пройдет в Академии Платонова'),
    }

    @classmethod
    def fixture(cls, paragraph, opponent):
        name, lead = cls.fixture_patterns[opponent]
        if not re.search(r'«Зенит» сыграет против ВК «Белогорье» и ВК «Кузбасс»', paragraph):
            return None
        matches = re.findall(lead + r' (\d{1,2} декабря в \d{1,2}\.\d{2})(?!\d)', paragraph)
        if len(matches) == 1:
            return f'«Зенит» — «{name}»', matches[0]
        return None

    def extract(self, html):
        from app.ingestion.adapters import Observation
        from app.ingestion.images import event_image
        from app.normalization.engine import relative_selector

        soup = BeautifulSoup(html, 'html.parser')
        heading = soup.select_one('.post_header_single h1')
        scope = soup.select_one(self.scope)
        if not heading or 'ДОМАШНИЕ МАТЧИ ДЕКАБРЯ' not in heading.get_text(' ', strip=True).upper() or not scope:
            return checked([])
        poster = soup.select_one('.post_header_wrap .post_featured img')
        items = []
        for paragraph in scope.select('.wpb_text_column p'):
            for opponent in self.fixture_patterns:
                fixture = self.fixture(clean(paragraph.get_text(' ', strip=True)), opponent)
                if fixture is None:
                    continue
                title, schedule = fixture
                locator = relative_selector(soup, paragraph)
                items.append(Observation(
                    source_key=f'{self.url}|{opponent}', title_text=title,
                    schedule_text=schedule, detail_url=self.url,
                    locators={'scope': self.scope, 'title': locator, 'schedule': locator,
                              'opponent': opponent, 'category_hint': 'sport',
                              **(event_image(poster, self.url) if poster else {})},
                ))
        return checked(items)


class RubankovAdapter:
    url = 'https://rubankov.ru/workshop/stolyarnaya-shkola-sankt-peterburg/raspisanie-master-klassov-sankt-peterburg/'
    version = 'rubankov-single-workshops-v1'

    def extract(self, html):
        from app.normalization.engine import relative_selector

        soup = BeautifulSoup(html, 'html.parser')
        items = []
        for card in soup.select('.rub-school-master-class-schedule .rub-school-master-class-schedule-item'):
            title = card.select_one('li a[href]')
            schedule = card.select_one('li')
            if not title or not schedule or not re.fullmatch(r'Дата: \d{2}/\d{2}/20\d{2}', clean(schedule.get_text(' ', strip=True))):
                continue
            if not re.match(r'мастер-класс\b', clean(title.get_text(' ', strip=True)), re.I):
                continue
            detail = urljoin(self.url, title['href'])
            if not detail.startswith('https://rubankov.ru/'):
                continue
            item = observation(card, key=detail+'|'+schedule.get_text(strip=True), base=self.url,
                scope=relative_selector(soup, card), title=relative_selector(card, title),
                schedule=relative_selector(card, schedule), detail=detail)
            item.locators['category_hint'] = 'workshop'
            items.append(item)
        return checked(items)


class BdtAdapter:
    url = 'https://bdt.spb.ru/afisha/'
    version = 'bdt-current-month-v1'

    def extract(self, html):
        from app.ingestion.adapters import Observation
        from app.ingestion.bdt_photos import bdt_photo, bdt_photo_source
        from app.ingestion.images import event_image
        from app.normalization.engine import relative_selector

        soup = BeautifulSoup(html, 'html.parser')
        items = []
        for group in soup.select('.afisha-list > .afisha-row'):
            day = group.select_one('.cell-date .day')
            if not day or not re.fullmatch(r'\d{2}/\d{2}', day.get_text(strip=True)):
                continue
            for card in group.select('.cell-data > div'):
                title = card.select_one('.cell-name > a.h5[href]')
                times = [node for node in card.select('.cell-name em') if re.fullmatch(
                    r'Начало в \d{1,2}:\d{2}', clean(node.get_text(' ', strip=True)))]
                if not title or len(times) != 1 or re.search(r'спектакль отмен[её]н|отмена спектакля', card.get_text(' ', strip=True), re.I):
                    continue
                detail = urljoin(self.url, title['href'])
                if not detail.startswith('https://bdt.spb.ru/'):
                    continue
                time = times[0]
                photo = event_image(card,self.url)
                if not photo and (repertory_photo := bdt_photo(detail)):
                    photo = {'image_url': repertory_photo, 'image': bdt_photo_source(detail)}
                schedule = f"{day.get_text(strip=True)} {clean(time.get_text(' ', strip=True))}"
                items.append(Observation(source_key=detail+'|'+schedule, title_text=title.get_text(' ', strip=True),
                    schedule_text=schedule, detail_url=detail, locators={
                        'scope':relative_selector(soup,card), 'title':relative_selector(soup,title),
                        'schedule':relative_selector(soup,time), 'schedule_day':relative_selector(soup,day),
                        'category_hint':'theatre', **photo,
                    }))
        return checked(items)


class SpbOperaAdapter:
    url = 'https://www.spbopera.ru/afisha/'
    version = 'spbopera-performances-v1'

    def extract(self, html):
        from app.normalization.engine import relative_selector

        soup = BeautifulSoup(html, 'html.parser')
        items = []
        for card in soup.select('.new-affiche__item'):
            title = card.select_one('.new-affiche-item__name[href^="/repertuar/"]')
            date_node = card.select_one('.new-affiche-item__date')
            if not title or not date_node or re.search(r'спектакль отмен[её]н|отмена спектакля', card.get_text(' ', strip=True), re.I):
                continue
            schedule = clean(date_node.get_text(' ', strip=True))
            if not re.fullmatch(rf'(?:ПН|ВТ|СР|ЧТ|ПТ|СБ|ВС) \d{{1,2}} {MONTH_PATTERN} 20\d{{2}} \d{{1,2}}:\d{{2}}', schedule, re.I):
                continue
            detail = urljoin(self.url, title['href'])
            item = observation(card, key=detail+'|'+schedule, base=self.url,
                scope=relative_selector(soup, card), title='.new-affiche-item__name',
                schedule='.new-affiche-item__date', detail=detail,
                image=card.select_one('img.new-affiche-item__img'))
            item.locators['category_hint'] = 'music' if '/kontsertnye-programmy/' in detail else 'theatre'
            items.append(item)
        return checked(items)


class AuroraAdapter:
    url = 'https://aurora.fm/'
    version = 'aurora-public-concerts-v1'

    def extract(self, html):
        from app.ingestion.adapters import Observation
        from app.ingestion.images import event_image
        from app.normalization.engine import relative_selector

        soup = BeautifulSoup(html, 'html.parser')
        items = []
        for card in soup.select('section.events article.event'):
            title = card.select_one('.event__content h2')
            link = card.select_one('a.event__page-link[href^="/"]')
            day = card.select_one('.event__date')
            time = card.select_one('.event__time')
            if not all((title, link, day, time)):
                continue
            schedule = clean(day.get_text(' ', strip=True))+' '+clean(time.get_text(' ', strip=True))
            if not re.fullmatch(rf'\d{{1,2}} {MONTH_PATTERN} (?:ПН|ВТ|СР|ЧТ|ПТ|СБ|ВС) \d{{1,2}}:\d{{2}}', schedule, re.I):
                continue
            detail = urljoin(self.url, link['href'])
            if not detail.startswith(self.url):
                continue
            items.append(Observation(source_key=detail+'|'+schedule, title_text=title.get_text(' ', strip=True),
                schedule_text=schedule, detail_url=detail, locators={
                    'scope':relative_selector(soup,card), 'title':relative_selector(soup,title),
                    'schedule':relative_selector(soup,time), 'schedule_day':relative_selector(soup,day),
                    'category_hint':'music', **event_image(card,self.url),
                }))
        return checked(items)


class DramaCalendarAdapter:
    def __init__(self, url, version, card, title, link, schedule, *, day=None, poster=None):
        self.url, self.version = url, version
        self.card, self.title, self.link, self.schedule = card, title, link, schedule
        self.day, self.poster = day, poster

    def extract(self, html):
        from app.normalization.engine import relative_selector

        soup = BeautifulSoup(html, 'html.parser')
        items = []
        for card in soup.select(self.card):
            link = card.select_one(self.link)
            date_node = card.select_one(self.schedule)
            if not link or not date_node or not card.select_one(self.title):
                continue
            if re.search(r'\b(?:отмена|отмен[её]н|отменена|гастроли)\b', card.get_text(' ', strip=True), re.I):
                continue
            detail = urljoin(self.url, link['href'])
            if urljoin(detail, '/') != urljoin(self.url, '/'):
                continue
            schedule = clean(date_node.get_text(' ', strip=True))
            day_node = card.select_one(self.day) if self.day else None
            if self.day and not day_node:
                continue
            if day_node:
                schedule = clean(day_node.get_text(' ', strip=True))+' '+schedule
            item = observation(card, key=detail+'|'+schedule, base=self.url,
                scope=relative_selector(soup, card), title=self.title, schedule=self.schedule, detail=detail,
                image=card.select_one(self.poster) if self.poster else None)
            if day_node:
                item.schedule_text = schedule
                item.locators['schedule_day'] = relative_selector(soup, day_node)
            item.locators['category_hint'] = 'theatre'
            items.append(item)
        return checked(items)


class UpsalaAdapter:
    url = 'https://upsalacircus.ru/spektakli/afisha/'
    version = 'upsala-dated-spb-performances-v1'

    @staticmethod
    def date_suffix(text):
        return re.search(r', (\d{1,2} (?:ноября|декабря)(?:, \d{1,2}:\d{2})?)$', text, re.I)

    def extract(self, html):
        soup = BeautifulSoup(html, 'html.parser')
        items = []
        origin = 'https://upsalacircus.ru/'
        for card in soup.select('.afisha-list__block a.afisha-list__item[href]'):
            title = card.select_one('.name')
            address = card.select_one('.address')
            href = card['href']
            if not title or not address or not re.match(r'^(?:спб|санкт-петербург)\s*,', clean(address.get_text(' ', strip=True)), re.I):
                continue
            if not re.fullmatch(r'/?spektakli/afisha/(?:noyabr|dekabr)-26/[\w-]+/', href):
                continue
            if not self.date_suffix(clean(title.get_text(' ', strip=True))):
                continue
            if re.search(r'\b(?:отмена|отмен[её]н|отменена)\b', card.get_text(' ', strip=True), re.I):
                continue
            detail = urljoin(origin, href)
            item = observation(card, key=detail, base=origin,
                scope='.afisha-list__block a.afisha-list__item[href='+json.dumps(href)+']',
                title='.name', schedule='.name', detail=detail, image=card.select_one('img.preview'))
            item.locators['category_hint'] = 'show'
            items.append(item)
        return checked(items)


class FontankaAdapter:
    url = 'https://mtfontanka.ru/afisha'
    version = 'fontanka-visible-verified-calendar-v1'

    @staticmethod
    def schedule(card):
        date_node = card.select_one('.col_1')
        time = card.select_one('.col_3_time')
        metadata = card.select_one('[data-goal-event]')
        if not all((date_node, time, metadata)):
            return None
        try:
            data = json.loads(metadata['data-goal-event'])
        except ValueError:
            return None
        if not isinstance(data, dict):
            return None
        day = date_node.select_one('.col_1_dt')
        month = date_node.select_one('.col_1_mn')
        printed_date = data.get('performance_date')
        printed_time = time.get_text(strip=True)
        if not day or not month or not isinstance(printed_date, str):
            return None
        if not re.fullmatch(r'\d{2}\.\d{2}\.20\d{2}', printed_date) or printed_date[:5] != day.get_text(strip=True).zfill(2)+month.get_text(strip=True):
            return None
        if printed_time != data.get('performance_time') or not re.fullmatch(r'\d{1,2}:\d{2}', printed_time):
            return None
        return f'{printed_date} {printed_time}'

    def extract(self, html):
        from app.ingestion.adapters import Observation
        from app.ingestion.images import event_image
        from app.normalization.engine import relative_selector

        soup = BeautifulSoup(html, 'html.parser')
        items = []
        for card in soup.select('.afisha-raw'):
            title = card.select_one('.col_3_name')
            link = card.select_one('.col_3 a[href]')
            schedule = self.schedule(card)
            if not title or not link or not schedule or re.search(r'\b(?:отмена|отмен[её]н|отменена)\b', card.get_text(' ', strip=True), re.I):
                continue
            detail = urljoin(self.url, link['href'])
            if not detail.startswith('https://mtfontanka.ru/perfomance/'):
                continue
            items.append(Observation(source_key=detail+'|'+schedule, title_text=title.get_text(' ', strip=True),
                schedule_text=schedule, detail_url=detail, locators={
                    'scope':relative_selector(soup,card), 'title':relative_selector(soup,title),
                    'schedule':relative_selector(soup,card.select_one('.col_3_time')),
                    'category_hint':'theatre', **event_image(card.select_one('.col_2') or card,self.url),
                }))
        return checked(items)


class TyuzAdapter:
    url = 'https://tyuz-spb.ru/tickets.html'
    version = 'tyuz-individual-sessions-v1'

    def extract(self, html):
        from app.ingestion.adapters import Observation
        from app.ingestion.images import event_image
        from app.normalization.engine import relative_selector

        soup = BeautifulSoup(html, 'html.parser')
        items = []
        for row in soup.select('.afishaline'):
            title = row.select_one('a > .perf_name')
            day = row.select_one('.perf_date')
            if not title or not day or re.search(r'\b(?:отмена|отмен[её]н|отменена)\b', row.get_text(' ', strip=True), re.I):
                continue
            detail = urljoin(self.url, title.parent.get('href', ''))
            if not detail.startswith('https://tyuz-spb.ru/spektakli/'):
                continue
            for time in row.select('.buytickettime:not(.finish) > span'):
                schedule = clean(day.get_text(' ', strip=True))+' '+clean(time.get_text(' ', strip=True))
                if not re.fullmatch(rf'\d{{1,2}} {MONTH_PATTERN} \d{{1,2}}:\d{{2}}', schedule, re.I):
                    continue
                session_id = time.parent.get('data-performance_id')
                key = detail+'|'+schedule
                if session_id and any(item.source_key == key and item.locators.get('session_id') == session_id for item in items):
                    continue
                items.append(Observation(source_key=key, title_text=title.get_text(' ', strip=True),
                    schedule_text=schedule, detail_url=detail, locators={
                        'scope':relative_selector(soup,row), 'title':relative_selector(soup,title),
                        'schedule':relative_selector(soup,time), 'schedule_day':relative_selector(soup,day),
                        'session_id':session_id or '', 'category_hint':'theatre',
                        **event_image(row.select_one('img.afishaimg') or row,self.url),
                    }))
        return checked(items)


LEISURE_ADAPTERS={
    **EXTRA_STAGE_ADAPTERS,
    'ska-arena':SkaArenaAdapter(),'sportdrive':SportDriveAdapter(),'yubileyny':YubileynyAdapter(),
    'ice-palace':IcePalaceAdapter(),'pushkin-run':PushkinMarathonAdapter(),'vc-zenit':ZenitVolleyballAdapter(),
    'rubankov':RubankovAdapter(),'bdt':BdtAdapter(),'spbopera':SpbOperaAdapter(),'aurora':AuroraAdapter(),
    'upsala':UpsalaAdapter(),
    'tyuz':TyuzAdapter(),
    'pkteatr':DramaCalendarAdapter('https://pkteatr.ru/schedule', 'pkteatr-public-sessions-v1',
        '.thumb.thumb-corporate', '.thumb__title a', '.thumb__title a[href^="/theatr/performances/"]',
        '.thumb__date', poster='.img-thumbnail-variant-3 img'),
    'nebdt':DramaCalendarAdapter('https://nebdt.ru/afisha/', 'nebdt-public-sessions-v1',
        '.card-afisha', '.afisha_body .title a', '.afisha_body .title a[href]',
        '.afisha_time.afisha-pc', day='.afisha______mobile'),
    'mtfontanka':FontankaAdapter(),
    'vasilievsky':DramaCalendarAdapter('https://teatrvo.ru/affiche/', 'vasilievsky-public-calendar-v1',
        '.playbill-list--day', '.playbill-list--day--text h2 a',
        '.playbill-list--day--text h2 a[href^="/affiche/"]', '.playbill-list--day--data'),
    'muzcomedy':DramaCalendarAdapter('https://muzcomedy.ru/playbill/playbill/', 'muzcomedy-public-calendar-v1',
        '.playbill .spec_block', '.title a', '.title a[href^="/playbill/playbill/"]', '.d-md-none .spec_day'),
    'mdt':DramaCalendarAdapter('https://mdt-dodin.ru/plays/afisha/', 'mdt-public-theatre-v1',
        '.performance-afisha .ui-list > li > .pack-list', '.performance-afisha__body .size-46 a',
        '.performance-afisha__body .size-46 a[href^="/plays/"]', '.performance-afisha__date'),
    'komissarzhevskaya':DramaCalendarAdapter('https://www.teatrvfk.ru/afisha/', 'teatrvfk-public-theatre-v1',
        '.card[data-afisha-card][data-month^="2026-"]', '.card_title', 'a.card_link[href^="/afisha/"]', '.card_date'),
}
