"""Dated listings whose schedule is split across several HTML fields."""
import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from app.ingestion.additional_adapters import checked
from app.ingestion.images import event_image
from app.normalization.parsing import MONTH_PATTERN, MONTHS, clean


def dated_quotes(slug, scope, node):
    """Return the dates that can be tied to this exact listing node."""
    raw = clean(node.get_text(' ', strip=True))
    if slug == 'kolokol':
        section = scope.find_parent('section')
        heading = section.select_one('span[class~="textStyle-headline.h3"]') if section else None
        date = re.fullmatch(rf'(\d{{1,2}} {MONTH_PATTERN}), [а-яё]+', clean(heading.get_text(' ', strip=True)), re.I) if heading else None
        clock = re.fullmatch(r'(\d{1,2}:\d{2})[-–](\d{1,2}:\d{2})', raw)
        if date and clock:
            return [f'{date[1]} {clock[1]}']
    elif slug == 'stage-standup':
        event = stage_ticket(node)
        if event:
            return [event[1]]
    elif slug == 'lastochkino':
        day = re.fullmatch(rf'(\d{{1,2}} {MONTH_PATTERN}), (?:пн|вт|ср|чт|пт|сб|вс)', raw, re.I)
        next_node = node.find_next_sibling()
        clock = re.fullmatch(r'- (\d{1,2}:\d{2})', clean(next_node.get_text(' ', strip=True))) if next_node else None
        preceding_title = next((s for s in node.find_previous_siblings('strong') if s.select_one('em')), None)
        if day and clock and preceding_title and 'Каменная керамика' in preceding_title.get_text():
            return [f'{day[1]} {clock[1]}']
    elif slug == 'kozlov':
        dates = re.fullmatch(rf'(\d{{1,2}}(?:, \d{{1,2}})*) ({MONTH_PATTERN})', raw, re.I)
        if dates:
            return [f'{day} {dates[2]}' for day in dates[1].split(', ')]
    elif slug == 'zazerkal':
        if re.fullmatch(rf'\d{{1,2}} {MONTH_PATTERN} [а-яё]+ \d{{1,2}}:\d{{2}}', raw, re.I):
            return [raw]
    if slug == 'osobnjak':
        day = scope.select_one('[field="tn_text_1570668092210"]')
        if day and re.fullmatch(r'\d{2}\.\d{2}', day.get_text(strip=True)) and re.fullmatch(r'\d{1,2}:\d{2}', raw):
            return [f'{day.get_text(strip=True)} {raw}']
    elif slug == 'puppets':
        date = re.match(rf'^(\d{{1,2}})(?: и (\d{{1,2}}))? ({MONTH_PATTERN}) (?=\S)', raw, re.I)
        if date:
            return [f'{day} {date[3]}' for day in (date[1], date[2]) if day]
    elif slug == 'buff':
        date = re.fullmatch(r'(\d{2}\.\d{2}) \([а-яё]+\)', raw, re.I)
        if date:
            return [date[1]]
    elif slug == 'akimov':
        day = akimov_day(scope)
        if day and re.fullmatch(r'\d{1,2}:\d{2}', raw):
            return [f'{day} {raw}']
    elif slug == 'uhh':
        slot = workshop_slot(node)
        if slot:
            return [slot[0]]
    return []


def stage_ticket(node):
    href = node.get('href', '')
    if not href.startswith('https://widget.afisha.yandex.ru/w/sessions/'):
        return None
    match = re.fullmatch(r'\S+ (.{3,120}) (\d{2}\.\d{2}\.20\d{2} \d{1,2}:\d{2}) Stage StandUp Club: .+', href)
    return (match[1], match[2]) if match else None


def akimov_day(row):
    names = 'январь февраль март апрель май июнь июль август сентябрь октябрь ноябрь декабрь'.split()
    date_row = row
    offset = 0
    while date_row is not None:
        day = date_row.select_one(':scope > .td_date')
        if day:
            if not day.get('rowspan', '').isdigit() or int(day['rowspan']) <= offset:
                return None
            value = re.fullmatch(r'(\d{1,2}) ([а-яё]+) [а-яё]+', clean(day.get_text(' ', strip=True)), re.I)
            if value and value[2].lower() in names:
                return f'{value[1]} {list(MONTHS)[names.index(value[2].lower())]}'
            return None
        offset += 1
        date_row = date_row.find_previous_sibling('tr')
    return None


def workshop_slot(node):
    raw = clean(node.get_text(' ', strip=True))
    slot = re.fullmatch(r'(\d{1,2})\.(\d{2}) (.+?)\s*\([^()]*\d\s*[₽р][^()]*\)', raw)
    if not slot or re.search(r'\b(?:курс\w*|абонемент\w*|занятие \d+|мест нет)\b', raw, re.I):
        return None
    if not re.search(r'гончарный круг|ручная лепка|[её]лочные игрушки|роспись', slot[3], re.I):
        return None
    for previous in node.find_previous_siblings('p'):
        day = re.fullmatch(r'🪩\s*(\d{1,2})\.(\d{2})\s*(?:ПН|ВТ|СР|ЧТ|ПТ|СБ|ВС)', clean(previous.get_text(' ', strip=True)))
        if day:
            return f'{int(day[1]):02}.{day[2]} {slot[1]}:{slot[2]}', slot[3]
    return None


class ExtraStageAdapter:
    def __init__(self, slug, url, cards, title, schedule, link, poster=None, *, missing_robots=False):
        self.slug, self.url, self.cards = slug, url, cards
        self.title, self.schedule, self.link, self.poster = title, schedule, link, poster
        self.allow_missing_robots = missing_robots
        self.version = slug+'-verified-public-listing-v1'
        if slug == 'kolokol':
            self.version = 'kolokol-verified-public-listing-v2-images'
        if slug == 'stage-standup':
            self.additional_allowed_urls = ['https://ticketscloud.com/v1/services/widget']

    def extract(self, html):
        from app.ingestion.adapters import Observation
        from app.normalization.engine import relative_selector

        soup = BeautifulSoup(html, 'html.parser')
        items = []
        for card in soup.select(self.cards):
            if re.search(r'\b(?:отмена|отмен[её]н|отменена|отменено|гастроли)\b', card.get_text(' ', strip=True), re.I):
                continue
            title = card.select_one(self.title)
            link = card.select_one(self.link) if self.link else None
            if not title or (self.link and not link):
                continue
            if self.slug=='kolokol' and re.search(
                r'(?<![а-яё])курс(?:[а-яё]*)\b|абонемент|индивидуальн|свидание',
                title.get_text(' ', strip=True), re.I,
            ):
                continue
            detail = urljoin(self.url, link['href']) if link else self.url
            if urlsplit(detail).netloc != urlsplit(self.url).netloc or not detail.startswith('https://'):
                continue
            image = card if self.slug=='zazerkal' else card.select_one(self.poster) if self.poster else None
            for node in card.select(self.schedule):
                for index, schedule in enumerate(dated_quotes(self.slug, card, node)):
                    title_node = node if self.slug in {'uhh','stage-standup'} else title
                    title_text = stage_ticket(node)[0] if self.slug=='stage-standup' else clean(title_node.get_text(' ', strip=True))
                    items.append(Observation(
                        source_key=f'{detail}|{title_text}|{schedule}', title_text=title_text,
                        schedule_text=schedule, detail_url=detail, locators={
                            'scope':relative_selector(soup,card), 'title':relative_selector(soup,title_node),
                            'schedule':relative_selector(soup,node), 'schedule_index':str(index),
                            'category_hint':{'uhh':'workshop','lastochkino':'workshop','kolokol':'workshop','stage-standup':'humor'}.get(self.slug,'theatre'),
                            **(event_image(image,self.url) if image else {}),
                        },
                    ))
        if self.slug=='stage-standup' and not items and soup.select_one(
            '.t829__grid-item:has(img):has(a[href^="#ticketscloud:event="])'
        ):
            from app.ingestion.adapters import PosterOnlySchedule
            raise PosterOnlySchedule('Stage StandUp schedule is in posters or ticket widgets')
        return checked(items)


EXTRA_STAGE_ADAPTERS = {
    'kolokol': ExtraStageAdapter('kolokol','https://spb.kolokol.school/schedule','main section ul > li',
        'span[class~="textStyle-paragraph.small.bold"]','span[class~="textStyle-comment"]',
        'a[href^="/schedule/"]','img'),
    'stage-standup': ExtraStageAdapter('stage-standup','https://stagestandup.ru/','.t829__grid-item',
        'a[href]','a[href]',None,'img'),
    'lastochkino': ExtraStageAdapter('lastochkino','https://lastochkinoceramics.ru/','#rec4121033501 .t521__rightcol .t521__text',
        'strong:has(em):-soup-contains("Каменная керамика")','strong',None),
    'kozlov': ExtraStageAdapter('kozlov','https://www.vteatrekozlov.net/','.t734__textwrapper',
        '.t734__title','.t734__button .t-btnflex__text','a.t734__button[href]'),
    'zazerkal': ExtraStageAdapter('zazerkal','https://zazerkal.spb.ru/events?page=1','.event',
        '.brief-box .desc','.date-source .date','a[href*="/repertoire/"]'),
    'osobnjak': ExtraStageAdapter('osobnjak','https://osobnjak.ru/afisha','.t396__artboard',
        'a.tn-atom[href]:not([href*="vidzhet"]):not([href="/repertuar"])',
        '[field="tn_text_1559522861841"]',
        'a.tn-atom[href]:not([href*="vidzhet"]):not([href="/repertuar"])'),
    'puppets': ExtraStageAdapter('puppets','https://puppets.ru/tickets_bileter','.t774__col',
        '.t-card__title a[href]','.t-card__title a[href]','.t-card__title a[href]', '.t774__img'),
    'buff': ExtraStageAdapter('buff','https://buffspb.ru/afisha/','.objectsinn > .item',
        '.descr','.dates2 span','.img a[href]', '.img img', missing_robots=True),
    'akimov': ExtraStageAdapter('akimov','https://akimovkomedia.ru/schedule/','.afishi_table tr',
        'a.schedule_link h2','.td_time','a.schedule_link[href]', missing_robots=True),
    'uhh': ExtraStageAdapter('uhh','https://uhh-ceramics.com/raspisanie','#w_87567057 .text-box',
        'p','p',None),
}
