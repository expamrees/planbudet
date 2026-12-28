"""Official single-event and promoter pages. No ticket widgets are fetched."""
import json
import re
from urllib.parse import urljoin,urlsplit
from bs4 import BeautifulSoup
from app.ingestion.additional_adapters import observation,checked


class RaversconAdapter:
    url='https://raverscon.ru/spb'
    version='raverscon-spb-night-v1'

    def extract(self,html):
        from app.ingestion.adapters import LayoutChanged
        soup=BeautifulSoup(html,'html.parser');root=soup.select_one('#allrecords')
        if root is None:raise LayoutChanged('Event landing missing')
        hero=root.select_one('#rec4883634301');title=root.select_one('#rec4883634301 h1')
        dates=root.select('.t1119__text[field="li_descr__4378037820480"]')
        if hero is None or title is None or len(dates)!=1:raise LayoutChanged('Event title or FAQ schedule changed')
        if 'Санкт-Петербург' not in dates[0].get_text():raise LayoutChanged('SPB venue not confirmed')
        item=observation(root,key=self.url,base=self.url,scope='#allrecords',title='#rec4883634301 h1',
            schedule='.t1119__text[field="li_descr__4378037820480"]',detail=self.url,image=hero)
        item.locators['category_hint']='music'
        return [item]


class LomrAdapter:
    url='https://lomr.ru/'
    version='lomr-spb-cards-v1'

    def extract(self,html):
        from app.ingestion.adapters import LayoutChanged
        soup=BeautifulSoup(html,'html.parser');cards=soup.select('#events .lr-single-event-card')
        if not cards:raise LayoutChanged('Promoter event cards missing')
        items=[]
        for card in cards:
            location=card.select_one('.badge-loc')
            if location is None:raise LayoutChanged('Missing event city')
            city=location.get_text(' ',strip=True).split('•',1)[0].strip()
            # Do not assume the promoter's home city applies to all its events.
            if city not in {'СПБ','Санкт-Петербург'}:continue
            meta=card.select_one('.lr-event-meta')
            if meta is None or not re.match(r'^Где:\s*Санкт-Петербург\s*,',meta.get_text(' ',strip=True)):
                raise LayoutChanged('Conflicting or missing SPB address')
            link=card.select_one('a.lr-single-vk-btn[href]')
            if link is None or urlsplit(link['href']).hostname not in {'vk.ru','vk.com'}:raise LayoutChanged('Event identity missing')
            key=link['href'];scope='#events .lr-single-event-card:has(a.lr-single-vk-btn[href='+json.dumps(key)+'])'
            item=observation(card,key=key,base=self.url,scope=scope,title='.lr-single-event-title',
                schedule='.lr-event-badges',detail=self.url+'#events')
            item.locators['category_hint']='music';items.append(item)
        return checked(items) if items else []


MUSIC_ADAPTERS={'raverscon':RaversconAdapter(),'lomr':LomrAdapter()}
