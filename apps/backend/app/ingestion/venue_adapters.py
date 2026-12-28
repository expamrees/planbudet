"""Reviewed official venues added November 2026; no guessed dates or sessions."""
import json
import re
from urllib.parse import urljoin,urlsplit
from bs4 import BeautifulSoup
from app.ingestion.additional_adapters import observation,checked


def selector_for(root,node):
    parts=[]
    while node is not root:
        siblings=[n for n in node.parent.children if getattr(n,'name',None)==node.name]
        parts.append(f'{node.name}:nth-of-type({siblings.index(node)+1})');node=node.parent
    return ':scope > '+' > '.join(reversed(parts))


class DomRadioAdapter:
    url='https://dom.radio/'
    version='dom-radio-public-events-v1'
    allow_missing_robots=True

    def extract(self,html):
        items=[]
        for card in BeautifulSoup(html,'html.parser').select('#events .event-list > .event-item[id]'):
            key=card['id'];scope='#events .event-item[id='+json.dumps(key)+']'
            # Link to the actual organizer block, never an unrelated booking service.
            item=observation(card,key=key.rsplit('_',1)[-1],base=self.url,scope=scope,
                title='.event-item-name',schedule='.event-item-date',detail=self.url+'#'+key,
                image=card.select_one('.event-img > div'))
            items.append(item)
        return checked(items)


class BotsadAdapter:
    url='https://botsad-spb.com/ru/meropriyatiya/'
    version='botsad-dated-detail-v1-limit10'
    detail_prefix='https://botsad-spb.com/ru/meropriyatiya/tekushhie/'
    additional_allowed_urls=[detail_prefix]

    def extra_urls(self,html):
        from app.ingestion.adapters import LayoutChanged
        soup=BeautifulSoup(html,'html.parser')
        heading=soup.find('h2',string='Текущие мероприятия')
        archive=heading.find_next_sibling('div',class_='archive') if heading else None
        if archive is None:raise LayoutChanged('Current event archive missing')
        urls=[]
        for a in archive.select('.event > a[href]')[:10]:
            # The page explicitly declares <base href="https://botsad-spb.com/">.
            url=urljoin('https://botsad-spb.com/',a['href'])
            if not url.startswith(self.detail_prefix) or urlsplit(url).query or urlsplit(url).fragment:
                raise LayoutChanged('Unexpected detail URL')
            if url not in urls:urls.append(url)
        return urls

    def extract(self,html):
        self.extra_urls(html)
        return []  # The index contains images, not dated announcements.

    def extract_page(self,html,url):
        if url==self.url:return self.extract(html)
        from app.ingestion.adapters import LayoutChanged
        soup=BeautifulSoup(html,'html.parser');scope=soup.select_one('#content')
        if scope is None or scope.select_one('h1.page-header') is None:raise LayoutChanged('Missing article')
        candidates=[]
        for node in scope.select(':scope > p,:scope > h3'):
            text=node.get_text(' ',strip=True)
            if (re.match(r'^С\s+\d{1,2}\s+по\s+\d{1,2}\s+[а-я]+\s+20\d{2}\s+года\b',text,re.I)
                or re.search(r'\(\d{2}\.\d{2}[–—-]\d{2}\.\d{2}\.20\d{2}\)',text)):
                candidates.append(node)
        # Unknown date syntax remains uncollected, never reuses publication time.
        if not candidates:return []
        if len(candidates)!=1:raise LayoutChanged('Ambiguous article schedule')
        return [observation(scope,key=url,base='https://botsad-spb.com/',scope='#content',title='h1.page-header',
            schedule=selector_for(scope,candidates[0]),detail=url)]


class SpbMuseumAdapter:
    url='https://spbmuseum.ru/exhibits_and_exhibitions/temporary_exhibitions/'
    version='spbmuseum-spb-venues-v1'
    additional_allowed_urls=['https://spbmuseum.ru/events/events/']
    # Official branch labels in the catalog. Oreshek and external/unknown places excluded.
    spb_venues={'Петропавловская крепость','Особняк Румянцева','Музей-квартира А.А. Блока',
        'Музей С.М. Кирова','Музей петербургского авангарда','Музей печати',
        'Монумент героическим защитникам Ленинграда','Музей космонавтики и ракетной техники им. В.П. Глушко','Музей археологии'}

    def extra_urls(self,html):return self.additional_allowed_urls

    def extract(self,html):
        from app.ingestion.adapters import LayoutChanged
        soup=BeautifulSoup(html,'html.parser');cards=soup.select('.item[id]:has(a.name.dark_link)')
        if not cards:raise LayoutChanged('Museum cards missing')
        items=[]
        for card in cards:
            venue=card.select_one('.icon-location a');date=card.select_one('.date')
            if venue is None or venue.get_text(' ',strip=True) not in self.spb_venues:continue
            if date is None or not date.get_text(strip=True):continue
            link=card.select_one('a.name.dark_link[href]');detail=urljoin(self.url,link['href'])
            if urlsplit(detail).hostname!='spbmuseum.ru':raise LayoutChanged('Unexpected museum origin')
            scope='.item[id='+json.dumps(card['id'])+']'
            item=observation(card,key=detail,base=self.url,scope=scope,title='a.name.dark_link',schedule='.date',detail=detail)
            if '/temporary_exhibitions/' in urlsplit(detail).path:item.locators['category_hint']='exhibition'
            items.append(item)
        return items


class KunstkameraAdapter:
    url='https://www.kunstkamera.ru/events-calendar/'
    version='kunstkamera-empty-calendar-monitor-v1'

    def extract(self,html):
        from app.ingestion.adapters import LayoutChanged
        soup=BeautifulSoup(html,'html.parser');days=soup.select('td.calendar a')
        if len(days)<28 or not all('empty' in node.get('class',[]) for node in days):
            # No event markup has yet been observed. Stop for review on appearance,
            # rather than silently dropping new entries or treating news dates as events.
            raise LayoutChanged('Calendar now contains entries; review event markup')
        return []


VENUE_ADAPTERS={'dom-radio':DomRadioAdapter(),'botsad':BotsadAdapter(),
    'spbmuseum-external':SpbMuseumAdapter(),'kunstkamera':KunstkameraAdapter()}
