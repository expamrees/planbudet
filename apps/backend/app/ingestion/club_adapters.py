"""Reviewed public club calendars; artist lists are not separate events."""
import json
import re
from datetime import datetime
from urllib.parse import quote
from bs4 import BeautifulSoup
from app.ingestion.additional_adapters import observation,checked
from app.normalization.parsing import ParseBlocked, clean, parse_schedule


class VnvncAdapter:
    url = 'https://vnvnc.ru/events'
    version = 'vnvnc-public-event-list-v1'

    def extract(self, html):
        from app.ingestion.adapters import LayoutChanged

        soup = BeautifulSoup(html, 'html.parser')
        items = []
        for card in soup.select('#event-html-fallback > ul > li'):
            links = card.select(':scope > a[href]')
            times = card.select(':scope > time[datetime]')
            if len(links) != 1 or len(times) != 1:
                raise LayoutChanged('VNVNC event identity or time is ambiguous')
            link, time = links[0], times[0]
            detail = link['href']
            if not re.fullmatch(r'https://vnvnc\.ru/events/[0-9a-f]{24}', detail):
                raise LayoutChanged('VNVNC event URL changed')
            try:
                printed = parse_schedule(time.get_text(' ', strip=True))['starts_at']
                machine = datetime.fromisoformat(time['datetime'])
            except (ParseBlocked, ValueError) as error:
                raise LayoutChanged('VNVNC event time is invalid') from error
            if printed is None or printed != machine:
                raise LayoutChanged('VNVNC displayed and machine-readable times disagree')
            scope = '#event-html-fallback > ul > li:has(> a[href='+json.dumps(detail)+'])'
            item = observation(card,key=detail,base=self.url,scope=scope,title=':scope > a',
                               schedule=':scope > time',detail=detail)
            item.locators['category_hint'] = 'music'
            items.append(item)
        return checked(items)


class K30Adapter:
    url='https://k-30.com/'
    version='k30-linked-zero-popups-v1'

    def extract(self,html):
        from app.ingestion.adapters import LayoutChanged
        soup=BeautifulSoup(html,'html.parser');items=[]
        # Only popups linked by the live index; unpublished/stale popup templates stay out.
        links={a['href']:a for a in soup.select('a[href^="#zeropopup_"]')}
        if not links:raise LayoutChanged('K30 event index missing')
        for hook,link in links.items():
            popups=soup.select('.t-popup[data-tooltip-hook='+json.dumps(hook)+']')
            if len(popups)!=1:raise LayoutChanged('Popup identity not unique')
            record=popups[0].get('data-popup-rec-ids','')
            if not re.fullmatch(r'rec\d+',record):raise LayoutChanged('Popup must reference one event record')
            cards=soup.select('#'+record)
            if len(cards)!=1:raise LayoutChanged('Popup record missing or duplicated')
            item=observation(cards[0],key=hook,base=self.url,scope='#'+record,
                title='[field="tn_text_1782421505340000001"]',
                schedule='[field="tn_text_1771330475640000004"]',detail=self.url+hook)
            if clean(item.schedule_text).casefold() not in clean(link.get_text(' ',strip=True)).casefold():
                raise LayoutChanged('Index and popup schedule conflict')
            item.locators['category_hint']='music';items.append(item)
        return checked(items)


class LastochkaAdapter:
    url='https://lastochka.live/'
    version='lastochka-elementor-events-v1'

    def extract(self,html):
        from app.ingestion.adapters import LayoutChanged
        soup=BeautifulSoup(html,'html.parser')
        cards=soup.select('section.elementor-inner-section[data-id]:has(.elementor-widget-image):has(a.elementor-button-link)')
        if not cards:raise LayoutChanged('Lastochka event rows missing')
        items=[]
        for card in cards:
            texts=card.select('.elementor-widget-text-editor')
            if len(texts)!=2 or any(len(n.select('p'))!=1 for n in texts):
                raise LayoutChanged('Event title/date columns changed')
            identifiers=[n.get('data-id','') for n in texts]
            if any(not re.fullmatch(r'[a-zA-Z0-9]+',x) for x in identifiers):raise LayoutChanged('Text identity missing')
            scope='section.elementor-inner-section[data-id='+json.dumps(card['data-id'])+']'
            title='[data-id='+json.dumps(identifiers[0])+'] p'
            schedule='[data-id='+json.dumps(identifiers[1])+'] p'
            name=texts[0].get_text(' ',strip=True)
            item=observation(card,key=card['data-id'],base=self.url,scope=scope,title=title,schedule=schedule,
                detail=self.url+'#:~:text='+quote(name,safe=''))
            item.locators['category_hint']='music';items.append(item)
        return checked(items)


class StandupSpbAdapter:
    version='standupspb-concert-cards-v1'

    def __init__(self,path,venue):
        self.url='https://standupspb.ru/'+path
        self.venue=venue

    def extract(self,html):
        from app.ingestion.adapters import LayoutChanged
        from app.normalization.engine import relative_selector

        soup=BeautifulSoup(html,'html.parser')
        items=[]
        for link in soup.select('a.btn-meta[href^="/concert-"]'):
            if not re.fullmatch(r'/concert-\d+',link['href']):
                continue
            card=link.find_parent('div',class_='cont')
            while card and not any(clean(node.get_text(' ',strip=True))==self.venue for node in card.select('p.textable')):
                card=card.find_parent('div',class_='cont')
            if card is None:raise LayoutChanged('Concert venue missing')
            fields=card.select('p.textable')
            if len(fields)!=4 or clean(fields[2].get_text(' ',strip=True))!=self.venue:
                raise LayoutChanged('Concert card fields changed')
            if len(card.select('a.btn-meta[href^="/concert-"]'))!=1:
                raise LayoutChanged('Concert card scope is ambiguous')
            detail='https://standupspb.ru'+link['href']
            poster=card.select_one('img[src^="https://img1.creatium.ru/"]')
            item=observation(card,key=detail,base=self.url,scope=relative_selector(soup,card),
                title=':scope > '+relative_selector(card,fields[0]),
                schedule=':scope > '+relative_selector(card,fields[1]),
                detail=detail,image=poster)
            item.locators['category_hint']='humor'
            items.append(item)
        return checked(items)


CLUB_ADAPTERS={
    'vnvnc':VnvncAdapter(),
    'k30':K30Adapter(),
    'lastochka':LastochkaAdapter(),
    'standup-griboedova':StandupSpbAdapter('stendap-klub-na-griboedova','Стендап-клуб на Грибоедова'),
    'standup-belinskogo':StandupSpbAdapter('stendap-klub-na-belinskogo','Стендап клуб на Белинского'),
}
