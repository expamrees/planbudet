"""Extract only an image attached to the already identified event container."""
import re
from urllib.parse import urljoin,urlsplit

ALLOWED_HOSTS={'nevcbs.spb.ru','lensov.tmweb.ru','lensov-theatre.spb.ru','akimovkomedia.ru','a2.fm','mikhailovsky.ru','petroconcert.spb.ru','zazerkal.spb.ru','buffspb.ru','tyuz-spb.ru','pkteatr.ru','mtfontanka.ru','teatrvo.ru','muzcomedy.ru','upsalacircus.ru','mdt-dodin.ru','www.teatrvfk.ru','aurora.fm','www.spbopera.ru','spbopera.ru','bdt.spb.ru','vczenit.ru','newarena.spb.ru','www.yubi.ru','skaarena.ru','verstka-sites.s3.cloud.ru','img1.creatium.ru','lastochka.live','k-30.com','dom.radio','botsad-spb.com','spbmuseum.ru','www.kunstkamera.ru','artmuza.spb.ru','tboil.spb.ru','pl.spb.ru','static.tildacdn.com','thb.tildacdn.com','third.place','levashovsky.ru','vokzal1853.ru','theatremuseum.ru',
               'www.akhmatova.spb.ru','akhmatova.spb.ru','alexandrinsky.ru','vsmysle.spb.ru','planetarium.one','www.newhollandsp.ru',
               'rosphoto.org','static1.rosfoto.org','static2.rosfoto.org','static3.rosfoto.org','rusmuseum.ru','www.erarta.com',
               'culinaryon.spb.ru','cookforia.ru','maison-rouge.ru','dachashalyapina.ru'}
ALLOWED_HOSTS.add('cdn-static.kolokol.school')


def event_image(container,base_url):
    candidates=[(container.get('data-src'),'event-container[data-src]')]
    for node in [container,*container.select('[data-original],[data-background],[data-bg]')]:
        candidates.extend((node.get(key),f'event-image[{key}]') for key in ('data-original','data-background','data-bg'))
    image=container if container.name=='img' else container.select_one('img')
    if image:
        candidates.append((image.get('data-original'),'img[data-original]'))
        responsive=[]
        for key in ('data-srcset','srcset'):
            for value in image.get(key,'').split(','):
                match=re.fullmatch(r'\s*(\S+)\s+(\d+(?:\.\d+)?)[wx]\s*',value)
                if match:responsive.append((float(match[2]),match[1],f'img[{key}]'))
        candidates.extend((value,locator) for _,value,locator in sorted(responsive,reverse=True))
        candidates.extend((image.get(key),f'img[{key}]') for key in ('data-src','src'))
    match=re.search(r'background(?:-image)?\s*:\s*url\([\s\'"]*([^\)\'"\s]+)',container.get('style',''),re.I)
    if match:candidates.append((match[1],'event-container[style]'))
    for value,locator in candidates:
        if not value:continue
        url=urljoin(base_url,value);parts=urlsplit(url)
        if parts.scheme!='https' or parts.hostname not in ALLOWED_HOSTS or parts.username or parts.password:continue
        if '/empty/' in parts.path or any(word in parts.path.lower() for word in ('placeholder','spacer','logo')):continue
        return {'image_url':url,'image':locator}
    return {}
